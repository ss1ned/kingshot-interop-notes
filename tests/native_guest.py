"""Run the guest API using a native library built for the Python test host."""
import ctypes as c
from pathlib import Path
from unittest.mock import patch
import sqlite3


def run(library, folder, commands=None, reopen_at=None):
    api = c.CDLL(str(Path(library).resolve()))
    handle, data, length = c.c_void_p, c.c_void_p, c.c_size_t
    out = [c.POINTER(data), c.POINTER(length)]
    api.LocalGuestOpen.argtypes = [c.c_char_p, c.c_char_p]
    api.LocalGuestOpen.restype = handle
    api.LocalGuestSnapshot.argtypes = [handle, *out]
    api.LocalGuestUpgrade.argtypes = [handle, c.c_int, c.c_int, *out]
    api.LocalGuestExchange.argtypes = [handle, c.c_char_p, length, *out]
    api.LocalGuestClose.argtypes = [handle]
    api.LocalGuestClose.restype = None

    def call(function, *args):
        buf, count = data(), length()
        status = function(*args, c.byref(buf), c.byref(count))
        if status != 0 or not buf or not count.value:
            raise RuntimeError("guest operation failed")
        return c.string_at(buf, count.value)

    save = Path(folder) / ("progress-native" if commands else "guest-native")
    dirname = str(save).encode("utf-8")
    with patch("socket.socket", side_effect=AssertionError("network")), \
         patch("socket.getaddrinfo", side_effect=AssertionError("DNS")):
        if api.LocalGuestOpen(dirname, b""):
            raise AssertionError("blank nickname accepted")
        world = api.LocalGuestOpen(dirname, b"Offline")
        if not world:
            raise RuntimeError("guest open failed")
        try:
            if commands:
                data_out = bytearray()
                for index, packet in enumerate(commands):
                    if index == (len(commands)-1 if reopen_at is None else reopen_at):
                        api.LocalGuestClose(world)
                        world = api.LocalGuestOpen(dirname, b"Other")
                    framed = len(packet).to_bytes(2, "big") + packet
                    data_out += call(api.LocalGuestExchange, world, framed, len(framed))
                return data_out
            initial = call(api.LocalGuestSnapshot, world)
            for building, operation in [(999, 1), (301, 0)]:
                p, n = data(), length()
                status = api.LocalGuestUpgrade(world, building, operation, c.byref(p), c.byref(n))
                if status != -1 or p or n.value:
                    raise AssertionError("invalid input accepted")
            change = call(api.LocalGuestUpgrade, world, 301, 12)
            if change != call(api.LocalGuestUpgrade, world, 301, 12):
                raise AssertionError("duplicate last upgrade changed state")
        finally:
            api.LocalGuestClose(world)
        world = api.LocalGuestOpen(dirname, b"Other")
        if not world:
            raise RuntimeError("guest resume failed")
        try:
            restored = call(api.LocalGuestSnapshot, world)
        finally:
            api.LocalGuestClose(world)

    db = sqlite3.connect(save / "world.sqlite3")
    try:
        if db.execute("SELECT level FROM buildings WHERE bid=301").fetchone() != (2,):
            raise AssertionError("unexpected building level")
        if db.execute("SELECT nickname FROM guest").fetchall() != [("Offline",)]:
            raise AssertionError("profile mismatch")
    finally:
        db.close()
    return initial + change + restored
