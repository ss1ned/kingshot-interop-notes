"""In-process single-player profile for the local prototype. No SDK or network."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from .server import LocalSession, initialize


@dataclass(frozen=True)
class GuestWorld:
    profile_id: str
    nickname: str
    session: LocalSession
    initial_messages: tuple[bytes, ...]


@contextmanager
def open_guest(save_dir, initial_name="Offline"):
    """Create a profile once, then resume it. The caller owns the save directory."""
    folder = Path(save_dir)
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "world.sqlite3")
    try:
        initialize(db, initial_name)
        profile_id, name = db.execute(
            "SELECT profile_id, nickname FROM guest WHERE world_id=1"
        ).fetchone()
        session = LocalSession(db)
        yield GuestWorld(profile_id, name, session, session.enter_world())
    finally:
        db.close()
