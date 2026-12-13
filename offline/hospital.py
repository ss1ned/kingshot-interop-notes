"""Local wounded, healing and available troops are disjoint pools."""
from . import wire, roster


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS patients(
        unit INTEGER PRIMARY KEY REFERENCES troops(unit), wounds INTEGER NOT NULL CHECK(wounds>=0),
        treating INTEGER NOT NULL CHECK(treating>=0))""")
    db.executemany("INSERT OR IGNORE INTO patients VALUES(?,0,0)", [(u,) for u in roster.TROOPS])
    db.execute("CREATE TABLE IF NOT EXISTS clinic(id INTEGER PRIMARY KEY CHECK(id=1),finish INTEGER,duration INTEGER)")
    db.execute("INSERT OR IGNORE INTO clinic VALUES(1,0,0)")


def pairs(rows):
    return wire.objects({0: key, 1: value} for key, value in rows if value)


def wounded(db):
    return pairs(db.execute("SELECT unit,wounds FROM patients ORDER BY unit"))


def snapshot(db):
    finish, duration = db.execute("SELECT finish,duration FROM clinic").fetchone()
    treating = pairs(db.execute("SELECT unit,treating FROM patients ORDER BY unit"))
    return {0: wire.message({0: treating, 1: finish, 2: duration}), 1: wounded(db)}


def complete(db):
    rows = list(db.execute("SELECT unit,treating FROM patients WHERE treating>0 ORDER BY unit"))
    db.executemany("UPDATE troops SET count=count+? WHERE unit=?", [(n, u) for u, n in rows])
    db.execute("UPDATE campaign SET healed=healed+?", (sum(n for _, n in rows),))
    db.execute("UPDATE patients SET treating=0")
    db.execute("UPDATE clinic SET finish=0,duration=0")
    return [(2302, {0: pairs(rows)})] + [roster.change(u, n) for u, n in rows]


def advance(db, now):
    end, = db.execute("SELECT finish FROM clinic").fetchone()
    return complete(db) if 0 < end <= now else []


def apply(db, method, args, now):
    busy, = db.execute("SELECT finish FROM clinic").fetchone()
    events = []
    if method == 2351:
        group, immediate = args[0], args.get(1, 0)
        stock = dict(db.execute("SELECT unit,wounds FROM patients"))
        if busy or not group or immediate not in (0, 1) or any(
                not 0 < n <= stock.get(unit, 0) for unit, n in group.items()):
            return {0: 1}, []
        db.executemany("UPDATE patients SET wounds=wounds-?,treating=? WHERE unit=?",
                       [(n, n, unit) for unit, n in group.items()])
        level, = db.execute("SELECT level FROM buildings WHERE bid=324").fetchone()
        duration = (sum(group.values()) * 3 + level - 1) // level
        if immediate:
            events = complete(db)
        else:
            db.execute("UPDATE clinic SET finish=?,duration=?", (now+duration, duration))
        result = snapshot(db)
        return {0: 0, 1: result[0], 2: result[1]}, events
    if method == 2354:
        unit, n = args[0], args[1]
        if not n or not db.execute("UPDATE patients SET wounds=wounds-? WHERE unit=? AND wounds>=?",
                                   (n, unit, n)).rowcount:
            return {0: 1}, []
        return {0: 0, 1: wounded(db)}, []
    if not busy:
        return {0: 1}, []
    if method == 2352:
        if args[0] not in (0, 1) or args.get(1):
            return {0: 1}, []
        return {0: 0, 1: b""}, complete(db)
    db.execute("UPDATE patients SET wounds=wounds+treating,treating=0")
    db.execute("UPDATE clinic SET finish=0,duration=0")
    return {0: 0, 1: b"", 2: wounded(db)}, []
