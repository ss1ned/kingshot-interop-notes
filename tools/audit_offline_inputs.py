"""Read-only checks for a specific iOS IPA and optional Android APKS or XAPK. No app execution."""
import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import md5, sha256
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


def fingerprints(archive, platform, schema_data=None, visit=None):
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
        module = memoryview(data)[start:start + size]
        result[identifier] = sha256(module).digest()
        if visit is not None:
            visit(identifier, bytes(module))
        if schema_data is not None and identifier in ("game_proto_game_proto_c2s", "game_proto_game_proto_s2c"):
            schema_data[identifier[-3:]] = bytes(module)
    return result


# Split hashes are independent of compression and outer container filenames.
SPLITS = (
    ("base.apk", "com.run.tower.defense.apk", 20555796,
     "62534029709fa14e5fb8db274417e087d82b70ecd7cb968f25347aee9f7c5832"),
    ("split_config.arm64_v8a.apk", "config.arm64_v8a.apk", 38078251,
     "0ae8c3a9cd81ab8d542a6012da6f003e8a32ca569d450e9ee0e4bc73dc84434e"),
    ("split_game_asset.apk", "game_asset.apk", 839919374,
     "f243d4ca33c9012a716eaf9fa642f6545ccbb37d3adb8463dae7f0e38d4507aa"),
)


def verify_splits(archive):
    names = [n for n in archive.namelist() if n.lower().endswith(".apk")]
    column = 0 if "base.apk" in names else 1
    expected = [row[column] for row in SPLITS]
    if sorted(names) != sorted(expected):
        raise ValueError("Expected the three known APKs from Android 204")
    for name, (_, _, size, digest) in zip(expected, SPLITS):
        if archive.getinfo(name).file_size != size:
            raise ValueError("Unexpected split size")
        h = sha256()
        with archive.open(name) as fp:
            for block in iter(lambda: fp.read(1024 * 1024), b""):
                h.update(block)
        if h.hexdigest() != digest:
            raise ValueError("Different split: " + name)
    return expected


def unity_metadata(archive, prefix):
    names = ("ScriptingAssemblies.json", "RuntimeInitializeOnLoads.json", "boot.config")
    if any(archive.getinfo(prefix+n).file_size > 1000000 for n in names):
        raise ValueError("Unexpected metadata size")
    listed, init, boot = (archive.read(prefix+n) for n in names)
    scripts = json.loads(listed)
    return (set(zip(scripts["names"], scripts["types"])), init,
            {line.split("=")[0] for line in boot.decode().splitlines() if "=" in line})


def verify_ipa_content(index, ios):
    """Check file bytes against the local AssetVersion catalog, without unpacking to disk."""
    files = {}
    for info in ios.infolist():
        files.setdefault(Path(info.filename).name, []).append(info)
    stats = Counter()
    groups = {}
    prefixes = ("ui_panel_login_", "ui_panel_city_", "ui_panel_main_", "scene_city_", "scene_world_")
    scenes = {"scenes_login", "scenes_city", "scenes_world", "scenes_world_first"}
    states = {}
    for _, name, filename, size, flag in entries(index):
        matches = files.get(filename, ())
        if len(matches) > 1:
            raise ValueError("Ambiguous asset filename")
        status = "absent"
        if matches:
            status = "mismatch"
            if matches[0].file_size == size:
                # The game's file naming convention uses MD5. This is not a signature check.
                digest = md5(usedforsecurity=False)
                with ios.open(matches[0]) as source:
                    for block in iter(lambda: source.read(1 << 20), b""):
                        digest.update(block)
                if digest.hexdigest() == filename[len(name)+1:len(name)+33]:
                    status = "matched"
        if flag != int(not matches):
            stats["unexpected_presence"] += 1
        stats[status] += 1
        if name in scenes:
            states[name] = status
        for prefix in prefixes:
            if name.startswith(prefix):
                groups.setdefault(prefix, Counter())[status] += 1
        if status == "absent" and name.startswith("ui_panel_login_bg_"):
            stats["absent_login_backgrounds"] += 1
    return {"files": dict(stats), "scenes": states, "groups": groups}


def audit(ipa, xapk=None, check_content=False):
    with ZipFile(ipa) as ios:
        info = plistlib.loads(ios.read(APP + "Info.plist"))
        if (info["CFBundleIdentifier"], info["CFBundleShortVersionString"],
                info["CFBundleVersion"]) != ("com.run.tower.defense", "1.14.28", "205"):
            raise ValueError("Expected Kingshot 1.14.28 (205)")
        index = known_file(ios, APP + "Data/resources.assets", INDEX["iOS"], 3_000_000)
        facts, absent = inventory(index, ios)
        ios_catalog = {(g,n): flag for g,n,_,_,flag in entries(index)}
        assemblies, init, boot = unity_metadata(ios, APP+"Data/")
        ios_hashes = fingerprints(ios, "iOS")
        if check_content:
            facts["content"] = verify_ipa_content(index, ios)
    results = {"iOS": dict(facts, modules=len(ios_hashes))}
    if xapk is None:
        return results
    with ExitStack() as stack:
        outer = stack.enter_context(ZipFile(xapk))
        main, _, content = verify_splits(outer)
        results["verified_android_splits"] = 3
        if outer.getinfo(main).file_size > 30_000_000:
            raise ValueError("Unexpected APK size")
        base = stack.enter_context(ZipFile(BytesIO(outer.read(main))))
        assets = stack.enter_context(ZipFile(stack.enter_context(outer.open(content))))
        index = known_file(base, ANDROID_INDEX, INDEX["Android"], 3_000_000)
        facts, missing = inventory(index, assets)
        android_catalog = {(g,n): flag for g,n,_,_,flag in entries(index)}
        common = ios_catalog.keys() & android_catalog.keys()
        android_asm, android_init, android_boot = unity_metadata(base, "assets/bin/Data/")
        results["comparison"] = {
            "common_asset_keys": len(common),
            "different_flags": sum(ios_catalog[k]!=android_catalog[k] for k in common),
            "only_ios_keys": sorted(ios_catalog.keys()-common),
            "only_android_keys": sorted(android_catalog.keys()-common),
            "common_assemblies_by_name_type": len(assemblies & android_asm),
            "only_android_assemblies": sorted(android_asm-assemblies),
            "only_ios_assemblies": sorted(assemblies-android_asm),
            "same_runtime_initializers": android_init == init,
            "initializer_count": len(json.loads(init)["root"]),
            "android_extra_boot_keys": sorted(android_boot-boot),
        }
        hashes = fingerprints(assets, "Android")
        results["Android"] = dict(facts, modules=len(hashes))
        results["same_schemas"] = all(
            hashes.get(k) == ios_hashes[k] for k in ("game_proto_game_proto_c2s", "game_proto_game_proto_s2c"))
        results["same_modules"] = sum(hashes.get(k) == v for k, v in ios_hashes.items())
        results["missing_on_both"] = len(absent & missing)
        results["missing_only_on_ios"] = len(absent - missing)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("xapk", type=Path, nargs="?")
    parser.add_argument("--check-content", action="store_true",
                        help="Read iOS assets and compare sizes and checksums with AssetVersion")
    args = parser.parse_args()
    print(json.dumps(audit(args.ipa, args.xapk, args.check_content), indent=2))
