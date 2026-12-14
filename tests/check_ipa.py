"""Run an isolated schema conformance test for Kingshot iOS 1.14.28 build 205."""
import argparse
import hashlib
import plistlib
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

import lz4.block

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_offline import SCENARIO, roundtrip, frames
from offline.guest import open_guest

BUNDLE = "Payload/kingshot.app/Data/Raw/data/luapackage_64_764ecf85f63db643a2ec8f0ab61a4028.unity3d"
BUNDLE_HASH = "216a654af687132211b1a0040be8cb0ee62f27ec635666eaaf51b00f6ba2ae9b"
SCHEMAS = {
    "c2s": (3670340, 797862, "7cdb1cbacf2a1323997f2b5b18d072e5ff308e6633200c3411e0628823901243"),
    "s2c": (74783828, 506690, "8d92712723264bf1be691fbc9eafed201a83c1da81b9ba58354f8d68e2c00f39"),
}


def read_schemas(path):
    with ZipFile(path) as ipa:
        info = plistlib.loads(ipa.read("Payload/kingshot.app/Info.plist"))
        version = tuple(info[k] for k in
                        ("CFBundleIdentifier", "CFBundleShortVersionString", "CFBundleVersion"))
        if version != ("com.run.tower.defense", "1.14.28", "205"):
            raise ValueError("Expected Kingshot iOS 1.14.28 (205)")
        if ipa.getinfo(BUNDLE).file_size != 40056907:
            raise ValueError("Unexpected bundle size")
        raw = ipa.read(BUNDLE)
    if hashlib.sha256(raw).hexdigest() != BUNDLE_HASH:
        raise ValueError("Unexpected Lua bundle")
    # All offsets below are specific to the hash above. The broken first
    # UnityFS data block is outside both ranges and is never passed to LZ4.
    packed, size = struct.unpack_from(">II", raw, 38)
    index = lz4.block.decompress(raw[64:64 + packed], uncompressed_size=size)
    count, = struct.unpack_from(">I", index, 16)
    blocks = list(struct.iter_unpack(">IIH", index[20:20 + count * 10]))
    for name, (start, size, digest) in SCHEMAS.items():
        # Stripped LuaJIT module returning a single literal. Never execute bytecode.
        start += 26
        offset, pos = (64 + packed + 15) & ~15, 0
        data = bytearray()
        for length, compressed, flags in blocks:
            if pos >= start + size:
                break
            if pos + length > start:
                chunk = raw[offset:offset + compressed]
                if flags & 63:
                    chunk = lz4.block.decompress(chunk, uncompressed_size=length)
                data.extend(chunk[max(0, start - pos):start + size - pos])
            pos += length
            offset += compressed
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Schema mismatch: {name}")
        yield name, data


def android_schemas(path):
    from tools.audit_offline_inputs import verify_splits, fingerprints
    modules = {}
    with ZipFile(path) as outer:
        _, _, content = verify_splits(outer)
        with outer.open(content) as nested, ZipFile(nested) as assets:
            fingerprints(assets, "Android", modules)
    for name, (_, size, expected) in SCHEMAS.items():
        schema = modules[name][26:26+size]
        if hashlib.sha256(schema).hexdigest() != expected:
            raise ValueError(f"Different Android schema: {name}")
        yield name, schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path, help="iOS 205 IPA or Android 204 APKS/XAPK")
    parser.add_argument("--lua", default="lua")
    parser.add_argument("--native", type=Path, help="optional guest bridge compiled for this host")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        read = android_schemas if args.ipa.suffix.lower() in (".apks", ".xapk") else read_schemas
        for name, schema in read(args.ipa):
            (folder / f"{name}.sproto").write_bytes(schema)
            print(f"{name} verified: {len(schema)} bytes", flush=True)
        lua = [args.lua, ROOT / "tests/verify_schema.lua",
               folder / "c2s.sproto", folder / "s2c.sproto"]
        requests, replies = folder / "requests.bin", folder / "replies.bin"
        subprocess.run([*lua, "generate", requests], check=True)
        payload = requests.read_bytes()
        if payload != SCENARIO:
            raise ValueError("Reference client generated unexpected requests")
        replies.write_bytes(roundtrip(payload, ":memory:"))
        subprocess.run([*lua, replies], check=True)

        from entry_run import commands as entry_commands, REOPEN
        from offline.wire import request
        entry = [args.lua, ROOT / "tests/verify_entry.lua", *lua[2:]]
        subprocess.run([*entry, "generate", requests], check=True)
        packets = list(frames(requests.read_bytes()))
        if [request(p) for p in packets] != [request(p[2:]) for p in entry_commands()]:
            raise ValueError("City entry and reference requests disagree")
        cut = sum(len(p)+2 for p in packets[:REOPEN])
        path = folder / "entry.sqlite3"
        data = requests.read_bytes()
        replies.write_bytes(roundtrip(data[:cut], path) + roundtrip(data[cut:], path))
        subprocess.run([*entry, replies], check=True)
        from loopback_run import run as loopback
        replies.write_bytes(loopback(folder / "loopback", data))
        subprocess.run([*entry, replies, "return"], check=True)
        if args.native:
            from native_guest import run
            replies.write_bytes(run(args.native, folder / "entry", packets, reopen_at=REOPEN))
            subprocess.run([*entry, replies], check=True)

        # Send real schema-generated city requests, then reconnect to a reopened DB.
        subprocess.run([*lua, "generate", requests, "city"], check=True)
        city_packets = list(frames(requests.read_bytes()))
        assert len(city_packets) == 13
        reload_packet = len(city_packets[-1]).to_bytes(2, "big") + city_packets[-1]
        town_db = folder / "city.sqlite3"
        before = roundtrip(requests.read_bytes()[:-len(reload_packet)], town_db)
        after = roundtrip(reload_packet, town_db)
        replies.write_bytes(before + after)
        if len(list(frames(before + after))) != 94:
            raise ValueError("Unexpected city frame count")
        subprocess.run([*lua, replies, "tcp", "city"], check=True)

        progression = [args.lua, ROOT / "tests/verify_progress.lua", *lua[2:]]
        subprocess.run([*progression, "generate", requests], check=True)
        commands = requests.read_bytes()
        from scenario import commands as simulator_commands
        if [request(p) for p in frames(commands)] != [request(p[2:]) for p in simulator_commands()]:
            raise ValueError("Simulator and reference scenarios disagree")
        final = list(frames(commands))[-1]
        cut = len(commands) - len(final) - 2
        game_db = folder / "progress.sqlite3"
        # Restart between the last action and the second world snapshot.
        replies.write_bytes(roundtrip(commands[:cut], game_db) + roundtrip(commands[cut:], game_db))
        subprocess.run([*progression, replies], check=True)

        from region import scenario, run as run_region
        region = [args.lua, ROOT / "tests/verify_region.lua", *lua[2:]]
        subprocess.run([*region, "generate", requests], check=True)
        from offline.wire import frame
        expected = [request(frame({0: m, 1: i}, fields)[2:])
                    for i, (_, m, fields) in enumerate(scenario(), 1)]
        if [request(p) for p in frames(requests.read_bytes())] != expected:
            raise ValueError("Region request mismatch")
        replies.write_bytes(run_region(folder / "region"))
        subprocess.run([*region, replies], check=True)

        from community_run import commands as community_commands, run as run_community
        group = [args.lua, ROOT / "tests/verify_community.lua", *lua[2:]]
        subprocess.run([*group, "generate", requests], check=True)
        roster_packets = list(frames(requests.read_bytes()))
        if [request(p) for p in roster_packets] != [request(p[2:]) for p in community_commands()]:
            raise ValueError("Community request mismatch")
        replies.write_bytes(run_community(folder / "community"))
        subprocess.run([*group, replies], check=True)
        if args.native:
            from native_guest import run
            replies.write_bytes(run(args.native, folder / "group-host", roster_packets))
            subprocess.run([*group, replies], check=True)

        # The embedded test starts from a local save and never performs online login.
        _, _, upgrade, _ = frames(payload)
        with open_guest(folder) as first:
            inputs = b"".join(first.initial_messages)
            inputs += first.session.exchange(upgrade)
        with open_guest(folder) as resumed:
            if first.profile_id != resumed.profile_id:
                raise ValueError("Guest identity changed on restart")
            inputs += b"".join(resumed.initial_messages)
        replies.write_bytes(inputs)
        subprocess.run([*lua, replies, "guest"], check=True)
        if args.native:
            from native_guest import run
            replies.write_bytes(run(args.native, folder, list(frames(commands))))
            print("Checking native city progression", flush=True)
            subprocess.run([*progression, replies], check=True)
            replies.write_bytes(run(args.native, folder))
            print("Verifying output of the host C bridge", flush=True)
            subprocess.run([*lua, replies, "guest"], check=True)


if __name__ == "__main__":
    main()
