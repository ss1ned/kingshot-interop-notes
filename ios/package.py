"""Package two static ARM64 builds and the shared pure Python guest code."""
import argparse
from hashlib import sha256
from pathlib import Path
import plistlib
import struct
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]


def validate_archive(data, platform):
    if not data.startswith(b"!<arch>\n"):
        raise ValueError("Expected a static archive")
    pos = 8
    found = 0
    while pos < len(data):
        header = data[pos:pos + 60]
        if len(header) != 60 or header[-2:] != b"\x60\n":
            raise ValueError("Bad archive member")
        size = int(header[48:58])
        body = data[pos + 60:pos + 60 + size]
        if len(body) != size:
            raise ValueError("Truncated archive")
        pos += 60 + size + size % 2
        if header.startswith(b"#1/"):
            body = body[int(header[3:16]):]
        if not body.startswith(b"\xcf\xfa\xed\xfe"):
            continue
        cpu, _, kind, commands = struct.unpack_from("<4I", body, 4)
        if cpu != 0x0100000c or kind != 1:
            raise ValueError("Expected ARM64 object")
        off = 32
        platforms = []
        for _ in range(commands):
            cmd, width = struct.unpack_from("<II", body, off)
            if cmd == 0x32:
                platforms.append(struct.unpack_from("<I", body, off + 8)[0])
            off += width
        if platforms != [platform]:
            raise ValueError("Device and simulator archives must match target platforms")
        for method in ("Open", "Snapshot", "Upgrade", "Exchange", "Close"):
            if ("_LocalGuest" + method).encode() + b"\0" not in body:
                raise ValueError("Missing API " + method)
        found += 1
    if found != 1:
        raise ValueError("Expected precisely one guest object per archive")


def build(device, simulator, output):
    bundle = "GuestWorld.xcframework"
    libs = []
    files = {}
    for target, path, platform in (
        ("ios-arm64", device, 2), ("ios-arm64-simulator", simulator, 7)
    ):
        data = path.read_bytes()
        validate_archive(data, platform)
        base = f"{bundle}/{target}"
        files[base + "/libGuestWorld.a"] = data
        files[base + "/Headers/GuestWorld.h"] = (ROOT / "ios/GuestWorld.h").read_bytes()
        files[base + "/Headers/module.modulemap"] = (
            b'module GuestWorld { header "GuestWorld.h" export * }\n'
        )
        item = dict(LibraryIdentifier=target, LibraryPath="libGuestWorld.a",
                    HeadersPath="Headers", SupportedPlatform="ios", SupportedArchitectures=["arm64"])
        if platform == 7:
            item["SupportedPlatformVariant"] = "simulator"
        libs.append(item)
    files[bundle + "/Info.plist"] = plistlib.dumps(dict(
        AvailableLibraries=libs, CFBundlePackageType="XFWK", XCFrameworkFormatVersion="1.0"))
    for module in ("__init__", "mobile", "wire", "guest", "world", "city", "economy", "quests", "roster", "expedition",
                   "hospital", "mapwire", "community", "goals", "entry", "recruitment", "server"):
        files[f"python/offline/{module}.py"] = (
            ROOT / "offline" / (module + ".py")).read_bytes()
    files["README.md"] = (ROOT / "ios/README.md").read_bytes()
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode("utf-8")
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr("GuestWorld/" + name, data)
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError("Archive verification failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("device", "simulator", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    build(args.device, args.simulator, args.output)
