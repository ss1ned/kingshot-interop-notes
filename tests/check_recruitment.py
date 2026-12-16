"""Use the supplied client's schemas only on the owner's machine."""
import argparse
import subprocess
import tempfile
from pathlib import Path

from check_ipa import ROOT, android_schemas, read_schemas
from test_offline import frames, roundtrip
from offline.guest import open_guest
from offline.recruitment import enable


def check(package, lua):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        reader = read_schemas if package.suffix.lower()==".ipa" else android_schemas
        for name, data in reader(package):
            (folder / name).write_bytes(data)
        verify = [lua, ROOT / "tests/verify_recruitment.lua", folder / "c2s", folder / "s2c"]
        requests = folder / "requests.bin"
        subprocess.run([*verify, "generate", requests], check=True)
        data = requests.read_bytes()
        packets = list(frames(data))
        assert len(packets) == 19
        with open_guest(folder) as guest:
            with guest.session.db as db:
                enable(db)
                db.execute("INSERT INTO furniture VALUES(302,401,1)")
                db.execute("INSERT INTO inventory VALUES(600002, 5)")
        cut = len(data) - len(packets[-1]) - 2
        db_path = folder / "world.sqlite3"
        binary = roundtrip(data[:cut], db_path) + roundtrip(data[cut:], db_path)
        replies = folder / "replies.bin"
        replies.write_bytes(binary)
        subprocess.run([*verify, replies], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--lua", default="lua")
    opts = parser.parse_args()
    check(opts.package, opts.lua)
