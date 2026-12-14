"""Evaluate one offline-report decision from the verified IPA, with no game runtime."""
import argparse
from io import BytesIO
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]
from audit_offline_inputs import fingerprints
from check_city_entry import IPA_DIGEST, file_digest
from check_ipa import read_schemas
from offline import world
from offline.guest import open_guest


def number(stream):
    value = 0
    for shift in range(0, 35, 7):
        b = stream.read(1)[0]
        value |= (b & 127) << shift
        if b < 128:
            return value
    raise ValueError("Oversized field")


def setting(data, name):
    marker = bytes([5+len(name)]) + name + b"\x03"
    if data.count(marker) != 1:
        raise ValueError("Unknown offline setting")
    return number(BytesIO(data.split(marker)[1]))


def read_rule(ipa):
    selected = {}
    keys = {"game_config_default_systemconfig_client", "game_config_default_systemconfig",
            "game_module_logic_module_city_CityCtrl"}

    def visit(name, data):
        if name in keys:
            selected[name] = data

    with ipa.open("rb") as source:
        if file_digest(source) != IPA_DIGEST:
            raise ValueError("Expected the original build 205 IPA")
        source.seek(0)
        with ZipFile(source) as archive:
            fingerprints(archive, "iOS", visit=visit)
    minimum = setting(selected["game_config_default_systemconfig_client"], b"min_offline_notify")
    limit = setting(selected["game_config_default_systemconfig"], b"offline_work_max_ti")
    source = BytesIO(selected["game_module_logic_module_city_CityCtrl"])
    if source.read(5) != b"\x1bLJ\x02\x0a":
        raise ValueError("Different module encoding")
    matches = []
    while length := number(source):
        block = source.read(length)
        if all(k in block for k in (b"offline_len", b"_offlineMinInterval", b"law_point", b"dead_count")):
            matches.append(block)
    block, = matches
    stream = BytesIO(block)
    if stream.read(4) != bytes((0, 1, 5, 0)):
        raise ValueError("Unexpected return condition")
    strings, numbers, size = number(stream), number(stream), number(stream)
    if numbers or size > 64:
        raise ValueError("Unknown condition shape")
    operations = list(struct.iter_unpack("BBBB", stream.read(size*4)))
    labels = []
    for _ in range(strings):
        width = number(stream)-5
        if not 0 < width < 64:
            raise ValueError("Expected field name")
        labels.append(stream.read(width).decode("ascii"))
    if stream.read():
        raise ValueError("Unexpected trailing data")
    return minimum, limit, operations, labels[::-1]


def eligible(rule, notice, tutorial):
    """Bounded data-only evaluation. Only two pure predicates are modeled."""
    minimum, _, operations, labels = rule
    state = {"_offlineMinInterval": minimum, "_offlineData": notice}
    values = [state, None, None, None, None]
    context = {"GModule": {"GuideBTreeModule": {"IsInWeakGuideOrGuide": "guide"}},
               "table": {"nums": "count"}}
    pc = 0
    for _ in range(len(operations)):
        op, dst, lo, hi = operations[pc]
        pc += 1
        arg = lo + hi * 256
        if op == 54:
            values[dst] = context[labels[arg]]
        elif op == 57:
            values[dst] = values[hi][labels[lo]]
        elif op == 18:
            values[dst] = values[arg]
        elif op == 66 and (lo, hi) == (2, 2):
            if values[dst] == "guide":
                values[dst] = tutorial
            elif values[dst] == "count":
                values[dst] = values[dst+2]
            else:
                raise ValueError("Unknown predicate")
        elif op in (14, 15):
            truth = values[arg] is not False and values[arg] is not None
            pc += int(truth != (op == 14))
        elif op in (1, 3):
            left, right = values[dst], values[arg]
            pc += int(not (left >= right if op == 1 else left > right))
        elif op == 88 and arg >= 32768:
            pc += arg-32768
        elif op == 41 and arg == 0:
            values[dst] = 0
        elif op == 43 and arg == 0:
            values[dst] = None
        elif op == 61 and values[hi] is state and labels[lo] == "_offlineData":
            state["_offlineData"] = values[dst]
        elif op == 75:
            return False
        elif op == 76:
            return values[dst] is notice
        else:
            raise ValueError("Unexpected operation in the offline summary decision")
    raise ValueError("No decision")


def check(ipa, lua):
    rule = read_rule(ipa)
    minimum, limit = rule[:2]
    print(f"Minimum {minimum}s, time display limit {limit}s")

    class Clock:
        now = 1800000000

        @classmethod
        def time(cls):
            return cls.now

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        paths = []
        for name, data in read_schemas(ipa):
            if name == "s2c":
                (path/"s2c").write_bytes(data)
        lengths = [0, 45, minimum-1, minimum, minimum+1, limit, limit+1]
        previous = world.time
        world.time = Clock
        try:
            for gap in lengths:
                folder = path/str(gap)
                with open_guest(folder):
                    pass
                Clock.now += gap
                with open_guest(folder) as resumed:
                    binary = folder/"snapshot.bin"
                    binary.write_bytes(b"".join(resumed.initial_messages))
                    paths.append(binary)
        finally:
            world.time = previous
        output = subprocess.check_output([lua, ROOT/"tests/verify_return.lua", path/"s2c", *paths],
                                         text=True).splitlines()
        for gap, row in zip(lengths, output, strict=True):
            seconds, items, deaths, points = map(int, row.split())
            notice = dict(offline_len=seconds, items=items, dead_count=deaths, law_point=points)
            if seconds != gap or items != (4 if gap else 0) or deaths or points:
                raise ValueError("Report mismatch")
            show = eligible(rule, notice, False)
            if show != (gap >= minimum) or eligible(rule, notice, True):
                raise ValueError("Unexpected guide or duration condition")
            if eligible(rule, dict(notice, items=0), False):
                raise ValueError("Empty report should be suppressed")
            for field in ("law_point", "dead_count"):
                alone = dict(notice, items=0, **{field: 1})
                if eligible(rule, alone, False) != (gap >= minimum):
                    raise ValueError(f"Unexpected condition for {field}")
            print(f"PASS {gap}s, eligible={show}, tutorial=False, expected_display_seconds={min(gap, limit)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--lua", default="lua")
    args = parser.parse_args()
    check(args.ipa, args.lua)
