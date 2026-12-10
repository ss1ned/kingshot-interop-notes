import argparse
import json
import plistlib
from pathlib import Path
from zipfile import BadZipFile, ZipFile


PLIST_KEYS = (
    "CFBundleIdentifier",
    "CFBundleShortVersionString",
    "CFBundleVersion",
    "MinimumOSVersion",
    "CFBundleExecutable",
)


def inspect_ipa(path):
    with ZipFile(path) as archive:
        plists = [
            name for name in archive.namelist()
            if name.startswith("Payload/") and name.count("/") == 2
            and name.endswith(".app/Info.plist")
        ]
        if len(plists) != 1:
            raise ValueError(f"{path}: expected one main app Info.plist")
        plist = plists[0]
        bundle_root = plist.removesuffix("Info.plist")
        info = plistlib.loads(archive.read(plist))
        files = {
            item.filename.removeprefix(bundle_root): (item.file_size, item.CRC)
            for item in archive.infolist()
            if item.filename.startswith(bundle_root) and not item.is_dir()
        }

    frameworks = sorted({
        name.split("/")[1] for name in files if name.startswith("Frameworks/")
    })
    summary = {
        "file": path.name,
        "ipa_bytes": path.stat().st_size,
        "app_files": len(files),
        "app_info": {key: info.get(key) for key in PLIST_KEYS},
        "frameworks": frameworks,
        "has_settings_bundle": any(name.startswith("Settings.bundle/") for name in files),
    }
    return summary, files


def main():
    parser = argparse.ArgumentParser(description="Compare metadata in two iOS IPA files.")
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()

    try:
        first, first_files = inspect_ipa(args.first)
        second, second_files = inspect_ipa(args.second)
    except (BadZipFile, OSError, ValueError, plistlib.InvalidFileException) as error:
        parser.exit(1, f"{error}\n")

    shared_paths = first_files.keys() & second_files.keys()
    result = {
        "packages": [first, second],
        "shared_relative_paths": len(shared_paths),
        "shared_paths_with_matching_size_and_crc": sum(
            first_files[path] == second_files[path] for path in shared_paths
        ),
        "frameworks_only_in_first": sorted(set(first["frameworks"]) - set(second["frameworks"])),
        "frameworks_only_in_second": sorted(set(second["frameworks"]) - set(first["frameworks"])),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
