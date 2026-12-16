"""Local guest identity and single-member alliance, scoped to one SQLite world."""
from . import wire

# Each entry specifies required tags, optional tags and string tags.
FORMATS = {
    1003: ((0,), (1,), (0,)), 1004: ((0,), (), (0,)), 1005: ((), (0,), ()),
    1025: ((), (), ()), 1021: ((0,), (), ()), 1022: ((0,1), (), (0,)), 1031: ((0,), (), ()),
    5101: ((0,), (1,2,3,4,5), (0,3)), 5102: ((0,), (), (0,)),
    5103: ((0,), (), (0,)), 5104: ((0,), (1,2,3), (0,)),
    5105: ((0,), (), (0,)), 5106: ((0,), (), (0,)), 5108: ((0,), (), (0,)),
    5112: ((), (), ()), 5123: ((0,1), (), ()), 5128: ((0,), (), ()),
    5136: ((), (), ()), 5138: ((0,1), (), ()), 5140: ((), (), ()), 5142: ((), (), ()),
    5251: ((), (), ()), 5404: ((), (), ()),
}
READ = {1004, 1021, 1022, 1025, 5102, 5103, 5123, 5128, 5136, 5138, 5140, 5142, 5404}


def decode(method, data):
    required, optional, strings = FORMATS[method]
    if not required and not optional:
        return {}, data
    args, tail = wire.read_fields(data, set(required + optional), blobs=strings)
    if not set(required) <= args.keys():
        raise ValueError("missing guest field")
    for key, value in args.items():
        if key in strings:
            text = value.decode("utf-8")
            if not text.isprintable() or len(text) > 160:
                raise ValueError("invalid guest text")
            args[key] = text.strip()
        elif not 0 <= value <= 2147483647:
            raise ValueError("invalid guest number")
    return args, tail


DEFAULT_IMAGE = 1001
FIGURES = frozenset(range(1001, 1006)) | frozenset(range(1009, 1053))


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS identity_state(
        id INTEGER PRIMARY KEY CHECK(id=1), image INTEGER, show_origin INTEGER)""")
    db.execute("INSERT OR IGNORE INTO identity_state VALUES(1,?,0)", (DEFAULT_IMAGE,))
    # Translate only legacy local indices. Never overwrite a selected build 205 ID.
    old, = db.execute("SELECT image FROM identity_state WHERE id=1").fetchone()
    if 1 <= old <= 100:
        image = old + 1000 if old + 1000 in FIGURES else DEFAULT_IMAGE
        db.execute("UPDATE identity_state SET image=? WHERE id=1", (image,))
    db.execute("""CREATE TABLE IF NOT EXISTS guild(
        id INTEGER PRIMARY KEY CHECK(id=1), name TEXT, tag TEXT, created INTEGER,
        flag INTEGER, background INTEGER, language INTEGER, open INTEGER,
        notice TEXT, manifesto TEXT, renamed INTEGER DEFAULT 0, retagged INTEGER DEFAULT 0)""")


def team(db):
    return db.execute("SELECT name,tag,created,flag,background,language,open,notice,manifesto FROM guild").fetchone()


def power(db):
    # Keep total power independent of troop location and hospital transfers.
    return db.execute("""SELECT
        (SELECT sum(level)*10 FROM buildings)
        + (SELECT coalesce(sum(level*star*5),0) FROM heroes)
        + (SELECT coalesce(sum(level),0)*20 FROM science)
        + (SELECT sum(count) FROM troops)
        + (SELECT sum(wounds+treating) FROM patients)""").fetchone()[0] + deployed(db)


def deployed(db):
    import json
    return sum(sum(json.loads(row[0]).values()) for row in db.execute("SELECT army FROM marches"))


def integer_array(values):
    return b"\x04" + b"".join(v.to_bytes(4, "little", signed=True) for v in values) if values else b""


def membership(row):
    return wire.message({0: int(bool(row)), 1: not row, 2: 5 if row else 0, 3: b"", 4: b"",
                         5: wire.message({0: 0, 1: 0, 3: 0}), 7: 0, 8: 0, 9: False,
                         10: row[2] if row else 0, 11: 0, 12: wire.message({0: 0, 1: 0}),
                         13: b"", 14: False})


def alliance(db, row):
    name, tag, ts, flag, bg, lang, public, notice, manifesto = row
    nickname, = db.execute("SELECT nickname FROM guest").fetchone()
    return {0: 1, 1: name.encode(), 2: tag.encode(), 3: integer_array([flag]), 4: integer_array([bg]),
            5: 1, 6: 0, 7: bool(public), 8: 1, 9: notice.encode(), 10: manifesto.encode(),
            11: wire.message({0: 1, 1: 0}), 12: lang, 13: 1,
            14: wire.objects({0:n, 1:f"R{n}".encode()} for n in range(1,6)),
            15: nickname.encode(), 16: power(db), 17: 1, 18: 1, 19: 0, 20: 1,
            21: b"", 22: b"", 23: wire.message({0: 0, 1: 0}), 24: ts, 25: ts, 26: 0,
            27: b"", 28: 0, 29: 0, 30: wire.message({0: 0, 1: 0}), 31: 0,
            33: False, 34: False, 35: False}


def guild_data(db, row):
    data = {0: membership(row)}
    if row:
        data[1] = wire.message(alliance(db, row))
    return data


def members(row):
    return wire.objects([{0: 1, 1: 5}]) if row else b""


def snapshot(db):
    row = team(db)
    yield 5171, guild_data(db, row)
    yield 5183, {0: members(row)}
    yield 5177, {0: wire.objects([{0: 1, 1: 16, 2: 16, 3: True, 4: 1}]) if row else b""}
    yield 5283, {0: wire.message({0: b"", 1: 0, 2: 0})}


def apply(db, method, args, now, profile):
    row = team(db)
    value = args.get(0)
    fail = {0: 1}, []
    if method in (1003, 1004, 5101, 5102, 5105) and not 1 <= len(value) <= 24:
        return fail
    if method in (5103, 5106) and not (1 <= len(value) <= 4 and value.isalnum()):
        return fail
    if method in (1004, 5102, 5103):
        return {0: 0}, []
    if method in (1003, 1005, 1031):
        if method == 1003:
            db.execute("UPDATE guest SET nickname=?", (value,))
        elif method == 1005 and (value is None or value in FIGURES):
            db.execute("UPDATE identity_state SET image=?", (value or DEFAULT_IMAGE,))
        elif method == 1031 and value in (0, 1):
            db.execute("UPDATE identity_state SET show_origin=?", (value,))
        else:
            return fail
        base = profile(db, now)
        result = {0: 0} if method == 1031 else {0: 0, 1: wire.message(base)}
        return result, [(1010, base)]
    if method == 1025:
        return {0: 0, 1: b""}, []
    if method in (1021, 1022):
        base = profile(db, now)
        if method == 1021 and value != 1 or method == 1022 and (value.encode() != base[0] or args[1] != 1):
            return fail
        detail = {0: base[0], 1: base[1], 2: 1, 3: base[4], 4: 1, 6: b"", 7: base[7],
                  8: 0, 9: base[9], 10: base[14], 12: b"", 13: b"", 14: False,
                  15: base[17], 16: 0, 17: 0, 18: 0, 19: base[32],
                  21: 1, 22: base[39], 23: b"", 24: b""}
        if row:
            detail[5] = wire.message({0: 1, 1: row[1].encode(), 2: row[0].encode()})
        return {0: 0, 1: wire.message(detail)}, []
    if method in (5101, 5136):
        if method == 5101:
            if row or args.get(5, 0) not in (0,1):
                return fail
            db.execute("""INSERT INTO guild(id,name,tag,created,flag,background,language,open,notice,manifesto)
                          VALUES(1,?,'LOC',?,?,?,?,?,'',?)""",
                       (value, now, args.get(1,1), args.get(2,1), args.get(4,0),
                        args.get(5,0), args.get(3,"")))
            row = team(db)
        result = {0:0, **{k+1:v for k,v in guild_data(db,row).items()}}
        return result, list(snapshot(db)) if method == 5101 else []
    if method == 5128:
        return {0: 0, 1: wire.objects([alliance(db,row)] if row else []), 2: b""}, []
    if not row:
        return fail
    if method == 5112:
        db.execute("DELETE FROM guild")
        return {0:0, 1:membership(None)}, list(snapshot(db))
    if method in (5123, 5138):
        if value != 1 or args[1] != 1:
            return fail
        return {0:0, 1: members(row) if method == 5123 else wire.message(alliance(db,row))}, []
    if method == 5140:
        return {0:0, 1:power(db)}, []
    if method == 5142:
        return {0:0, 1:1, 2:1}, []
    if method == 5404:
        return {0:0, 1:wire.objects([{0:1, 1:power(db), 2:1}])}, []
    if method == 5251:
        return {0:0, 1:0, 2:b"", 3:0}, []
    sql = {5104:"UPDATE guild SET notice=?", 5105:"UPDATE guild SET name=?,renamed=renamed+1",
           5106:"UPDATE guild SET tag=?,retagged=retagged+1", 5108:"UPDATE guild SET manifesto=?"}
    db.execute(sql[method], (value,))
    result = {0:0}
    if method in (5105,5106):
        name, tag = db.execute("SELECT renamed,retagged FROM guild").fetchone()
        result[1] = wire.message({0:tag, 1:name})
    return result, [(5172, {0:wire.message(alliance(db,team(db))),1:b""})]
