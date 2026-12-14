#!/bin/bash
# Build device and simulator archives with the matched Apple SDKs.
set -euo pipefail
test "$(uname -m)" = arm64
xcodebuild -version
root="$PWD"
build="$root/build"
support="$root/Python.xcframework"
mkdir -p "$build"
for sdk in iphoneos iphonesimulator; do
    slice="$support/ios-arm64"
    target=arm64-apple-ios13.0
    if [ "$sdk" = iphonesimulator ]; then
        slice="$support/ios-arm64_x86_64-simulator"
        target=arm64-apple-ios14.0-simulator
    fi
    folder="$build/$sdk"
    mkdir -p "$folder"
    compiler=(xcrun --sdk "$sdk" clang -target "$target"
        -isysroot "$(xcrun --sdk "$sdk" --show-sdk-path)"
        -O2 -I "$slice/Python.framework/Headers" -I "$slice/include/python3.13")
    "${compiler[@]}" -Wall -Werror -c ios/GuestWorld.c -o "$folder/GuestWorld.o"
    xcrun libtool -static -o "$folder/libGuestWorld.a" "$folder/GuestWorld.o"
    xcrun vtool -show-build "$folder/GuestWorld.o"
    "${compiler[@]}" ios/SimulatorCheck.c "$folder/libGuestWorld.a" \
        -F "$slice" -framework Python -framework Foundation \
        -Wl,-rpath,"$slice" -o "$folder/Check"
    xcrun otool -L "$folder/Check"
done

python3 ios/package.py "$build/iphoneos/libGuestWorld.a" \
    "$build/iphonesimulator/libGuestWorld.a" "$build/GuestWorld-iOS-ARM64.zip"
unzip -q "$build/GuestWorld-iOS-ARM64.zip" -d "$build"
(cd "$build/GuestWorld" && shasum -a 256 -c SHA256SUMS)
plutil -lint "$build/GuestWorld/GuestWorld.xcframework/Info.plist"

xcrun simctl list devices available -j > "$build/devices.json"
device=$(python3 - "$build/devices.json" <<'PY'
import json,sys
with open(sys.argv[1]) as source:
    devices=json.load(source)["devices"]
choices=[]
for runtime, items in devices.items():
    if ".iOS-" not in runtime:
        continue
    version=tuple(map(int, runtime.split(".iOS-")[-1].split("-")))
    for dev in items:
        if dev["name"].startswith("iPhone") and dev.get("isAvailable",True):
            choices.append((version, dev["name"], dev["udid"]))
if not choices:
    raise SystemExit("No iPhone simulator runtime is available")
v, model, udid = max(choices)
print("Simulator:", model, v, file=sys.stderr)
print(udid)
PY
)
trap 'xcrun simctl shutdown "$device" >/dev/null 2>&1 || true' EXIT
if xcrun simctl bootstatus "$device" -b; then
    echo "Simulator boot complete"
else
    rc=$?
    # A fresh simulator can report a migration error while already booted.
    # Only continue on this specific status and verify the device state.
    if [ "$rc" -ne 3 ]; then exit "$rc"; fi
    echo "Checking simulator after initial data migration failed"
    xcrun simctl list devices booted | grep -F "($device) (Booted)"
fi
sim="$support/ios-arm64_x86_64-simulator/lib-arm64/python3.13"
test -d "$sim/lib-dynload"
test -d "$support/lib/python3.13/encodings"
echo "Running GuestWorld simulator executable"
xcrun simctl spawn "$device" "$build/iphonesimulator/Check" "$support" \
    "$support/lib/python3.13" "$sim" "$sim/lib-dynload" "$build/GuestWorld/python" \
    "$build/test-save" "$build/guest-test.bin"

python3 tests/entry_run.py "$build/entry-commands.bin"
xcrun simctl spawn "$device" "$build/iphonesimulator/Check" "$support" \
    "$support/lib/python3.13" "$sim" "$sim/lib-dynload" "$build/GuestWorld/python" \
    "$build/entry-save" "$build/entry.bin" "$build/entry-commands.bin" entry
xcrun simctl spawn "$device" "$build/iphonesimulator/Check" "$support" \
    "$support/lib/python3.13" "$sim" "$sim/lib-dynload" "$build/GuestWorld/python" \
    "$build/loopback-save" "$build/loopback.bin" "$root/tests/loopback_run.py" loopback
python3 tests/scenario.py "$build/commands.bin"
xcrun simctl spawn "$device" "$build/iphonesimulator/Check" "$support" \
    "$support/lib/python3.13" "$sim" "$sim/lib-dynload" "$build/GuestWorld/python" \
    "$build/progress-save" "$build/progress.bin" "$build/commands.bin"
xcrun simctl spawn "$device" "$build/iphonesimulator/Check" "$support" \
    "$support/lib/python3.13" "$sim" "$sim/lib-dynload" "$build/GuestWorld/python" \
    "$build/region-save" "$build/region.bin" "$root/tests/region.py" region
xcrun simctl spawn "$device" "$build/iphonesimulator/Check" "$support" \
    "$support/lib/python3.13" "$sim" "$sim/lib-dynload" "$build/GuestWorld/python" \
    "$build/community-save" "$build/community.bin" "$root/tests/community_run.py" community

python3 - "$build" <<'PY'
import sqlite3, sys
from pathlib import Path
folder = Path(sys.argv[1])
with sqlite3.connect((folder / "test-save/world.sqlite3").as_uri()+"?mode=ro", uri=True) as db:
    assert db.execute("SELECT level FROM buildings WHERE bid=301").fetchall()==[(2,)]
    assert db.execute("SELECT nickname FROM guest").fetchall()==[("Offline",)]
data = (folder / "guest-test.bin").read_bytes()
frames=[]
while data:
    n=int.from_bytes(data[:2],"big")
    assert 0 < n <= len(data)-2
    frames.append(data[2:n+2])
    data=data[n+2:]
assert len(frames)==76 and frames[5]==frames[44] and frames[36]!=frames[75]
print("PASS: SQLite profile and level persisted, resource notification unchanged")
with sqlite3.connect((folder/"progress-save/world.sqlite3").as_uri()+"?mode=ro", uri=True) as db:
    assert db.execute("SELECT id,level,star FROM heroes").fetchall()==[(50000,11,2)]
    assert db.execute("SELECT count FROM troops WHERE unit=10100").fetchone()==(10,)
    assert db.execute("SELECT * FROM science").fetchall()==[(1001,1)]
    assert db.execute("SELECT amount FROM inventory WHERE item=600002").fetchone()==(14,)
    assert db.execute("SELECT count(*) FROM jobs").fetchone()==(2,)
    assert db.execute("SELECT id FROM chapters").fetchall()==[(1001,)]
    assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
data=(folder/"progress.bin").read_bytes()
count=0
while data:
    n=int.from_bytes(data[:2],"big")
    assert 0 < n <= len(data)-2
    count+=1
    data=data[n+2:]
assert count==151
print("PASS: 151 frames, two workers, heroes, army, research and chapter persisted")
data=(folder/"region.bin").read_bytes()
count=0
while data:
    n=int.from_bytes(data[:2],"big")
    assert 0 < n <= len(data)-2
    count+=1
    data=data[n+2:]
assert count==128
print("PASS: 128 region messages from simulator")
data=(folder/"community.bin").read_bytes()
count=0
while data:
    n=int.from_bytes(data[:2],"big")
    assert 0 < n <= len(data)-2
    count+=1
    data=data[n+2:]
assert count==131
print("PASS: 131 community messages from simulator")
for label in ("entry", "loopback"):
    data=(folder/f"{label}.bin").read_bytes()
    count=0
    while data:
        n=int.from_bytes(data[:2],"big")
        assert 0 < n <= len(data)-2
        count+=1
        data=data[n+2:]
    assert count==90
    with sqlite3.connect((folder/f"{label}-save/world.sqlite3").as_uri()+"?mode=ro", uri=True) as db:
        assert db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()==(2,)
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
        if label=="loopback":
            assert db.execute("SELECT resource,count FROM output ORDER BY resource").fetchall()==[
                (102,45),(103,45),(104,45),(105,45)]
            print("PASS: production in 45 simulated seconds across a loopback restart")
    print(f"PASS: 90 {label} messages, city reopened with upgraded building")
PY
