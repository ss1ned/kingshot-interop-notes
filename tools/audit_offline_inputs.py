"""Read-only checks for a specific iOS IPA and optional Android XAPK. No app execution."""
import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import plistlib
import re
import struct
from zipfile import ZipFile

import lz4.block

APP = "Payload/kingshot.app/"
ANDROID_INDEX = "assets/bin/Data/2df6f43727b2e40f1bbd664ab1031bac"
# AssetVersion is serialized differently in other versions. Require known inputs.
INDEX = {
    "iOS": "4dbdd0124e4d7d3bba8ff38f9fbfeaf77a24e3bc6599a296ffa6952f1730001b",
    "Android": "6077eaff3ace2ee6de4e38ed9efd1071fe24efbfc0241e42b9649c731fe04cb5",
}
LUA = {
    "iOS": "216a654af687132211b1a0040be8cb0ee62f27ec635666eaaf51b00f6ba2ae9b",
    "Android": "29300b15d8b8622c29cc0630dafdce8c402f608624d54b0473595ee6ce1b0565",
}


def known_file(archive, name, digest, limit):
    if archive.getinfo(name).file_size > limit:
        raise ValueError("Input larger than expected")
    data = archive.read(name)
    if sha256(data).hexdigest() != digest:
        raise ValueError("Unsupported input for " + name)
    return data


def entries(data):
    position = data.index(b"\x07\0\0\0version\0") + 12

    def number():
        nonlocal position
        value, = struct.unpack_from("<I", data, position)
        position += 4
        return value

    def string():
        nonlocal position
        length = number()
        result = data[position:position + length].decode("utf-8")
        position = (position + length + 3) & ~3
        return result

    for _ in range(number()):
        group = string()
        for _ in range(number()):
            name, suffix, signature = string(), string(), string()
            size, flag, _, n = number(), number(), number(), number()
            position = (position + n * 2 + 3) & ~3
            yield group, name, f"{name}_{signature}{suffix}", size, flag


def inventory(index, files):
    by_name = {Path(i.filename).name: i.file_size for i in files.infolist()}
    stats = Counter()
    missing = set()
    scenes = {}
    for group, name, filename, size, flag in entries(index):
        present = by_name.get(filename) == size
        stats["listed"] += 1
        if not present:
            missing.add((group, name))
            stats["missing"] += 1
            stats["missing_bytes"] += size
        if flag != int(not present):
            stats["flag_mismatch"] += 1
        if name.startswith("scenes_"):
            scenes[name] = present
        for prefix in ("ui_panel_login_", "ui_panel_city_", "ui_panel_main_", "scene_city_"):
            if name.startswith(prefix):
                stats[prefix + "total"] += 1
                stats[prefix + "present"] += int(present)
    return {**stats, "scenes": scenes}, missing


def fingerprints(archive, platform):
    name, = [n for n in archive.namelist() if "/luapackage_64_" in n]
    raw = known_file(archive, name, LUA[platform], 41_000_000)
    packed, original = struct.unpack_from(">II", raw, 38)
    index = lz4.block.decompress(raw[64:64 + packed], uncompressed_size=original)
    count, = struct.unpack_from(">I", index, 16)
    pos = (64 + packed + 15) & ~15
    data = bytearray()
    for block in range(count):
        size, width, flags = struct.unpack_from(">IIH", index, 20 + 10 * block)
        chunk = raw[pos:pos + width]
        pos += width
        if block == 0:
            continue  # unreadable first block, never infer a match here
        if flags & 63:
            chunk = lz4.block.decompress(chunk, uncompressed_size=size)
        if len(chunk) != size:
            raise ValueError("Unexpected block length")
        data.extend(chunk)
    result = {}
    for match in re.finditer(rb"\x1bLJ\x02\x0a", data):
        start = match.start()
        label = re.search(rb"([\w.]+)\0{0,3}$", data[max(0, start - 256):start - 4])
        if label is None:
            continue
        identifier = label[1].decode("ascii")
        size, = struct.unpack_from("<I", data, start - 4)
        if identifier in result or start + size > len(data) or size < 6:
            raise ValueError("Unexpected module structure")
        result[identifier] = sha256(memoryview(data)[start:start + size]).digest()
    return result


def audit(ipa, xapk=None):
    with ZipFile(ipa) as ios:
        info = plistlib.loads(ios.read(APP + "Info.plist"))
        if (info["CFBundleIdentifier"], info["CFBundleShortVersionString"],
                info["CFBundleVersion"]) != ("com.run.tower.defense", "1.14.28", "205"):
            raise ValueError("Expected Kingshot 1.14.28 (205)")
        index = known_file(ios, APP + "Data/resources.assets", INDEX["iOS"], 3_000_000)
        facts, absent = inventory(index, ios)
        ios_hashes = fingerprints(ios, "iOS")
    results = {"iOS": dict(facts, modules=len(ios_hashes))}
    if xapk is None:
        return results
    with ExitStack() as stack:
        outer = stack.enter_context(ZipFile(xapk))
        meta = json.loads(outer.read("manifest.json"))
        if (meta["package_name"], meta["version_name"], str(meta["version_code"])) != (
                "com.run.tower.defense", "1.14.27", "204"):
            raise ValueError("Expected Kingshot Android 1.14.27 (204)")
        main = "com.run.tower.defense.apk"
        if outer.getinfo(main).file_size > 30_000_000:
            raise ValueError("Unexpected APK size")
        base = stack.enter_context(ZipFile(BytesIO(outer.read(main))))
        assets = stack.enter_context(ZipFile(stack.enter_context(outer.open("game_asset.apk"))))
        index = known_file(base, ANDROID_INDEX, INDEX["Android"], 3_000_000)
        facts, missing = inventory(index, assets)
        hashes = fingerprints(assets, "Android")
        results["Android"] = dict(facts, modules=len(hashes))
        results["same_modules"] = sum(hashes.get(k) == v for k, v in ios_hashes.items())
        results["missing_on_both"] = len(absent & missing)
        results["missing_only_on_ios"] = len(absent - missing)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("xapk", type=Path, nargs="?")
    args = parser.parse_args()
    print(json.dumps(audit(args.ipa, args.xapk), indent=2))
