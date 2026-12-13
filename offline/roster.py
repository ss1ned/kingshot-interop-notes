"""Local roster, hero progression, and three independent training queues."""
from . import wire, goals

HEROES = range(50000, 50006)
TROOPS = {10100: 321, 20100: 322, 30100: 323}
REQUESTS = {1811, 1812, 1813, 1816, 1817, 2251, 2252, 2255, 4052}


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS heroes(
        id INTEGER PRIMARY KEY, level INTEGER, star INTEGER, recruited INTEGER, hint INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS skills(
        hero INTEGER REFERENCES heroes(id), skill INTEGER, level INTEGER,
        PRIMARY KEY(hero,skill))""")
    db.execute("""CREATE TABLE IF NOT EXISTS troops(
        unit INTEGER PRIMARY KEY, count INTEGER NOT NULL CHECK(count>=0),
        trained INTEGER NOT NULL)""")
    db.executemany("INSERT OR IGNORE INTO troops VALUES(?,0,0)", [(u,) for u in TROOPS])
    db.execute("""CREATE TABLE IF NOT EXISTS training(
        bid INTEGER PRIMARY KEY, unit INTEGER REFERENCES troops(unit), amount INTEGER,
        finish INTEGER, duration INTEGER, ready INTEGER DEFAULT 0)""")


def hero(db, row):
    hid, level, star, recruited, hint = row
    skills = db.execute("SELECT skill,level FROM skills WHERE hero=? ORDER BY skill", (hid,))
    return {0: hid, 1: level, 3: star, 4: wire.objects({0: k, 1: v} for k, v in skills),
            5: recruited, 6: bool(hint), 7: 0, 8: 0}


def heroes(db):
    return {0: wire.objects(hero(db, row) for row in db.execute("SELECT * FROM heroes ORDER BY id"))}


def hero_action(db, method, args, now):
    hid, value = args[0], args.get(1)
    row = db.execute("SELECT * FROM heroes WHERE id=?", (hid,)).fetchone()
    if method == 1813:
        if row or hid not in HEROES:
            return {0: 1}, []
        db.execute("INSERT INTO heroes VALUES(?,1,1,?,0)", (hid, now))
        slots = (1, 2, 4, 5) if hid < 50004 else (1, 2, 3, 4, 5)
        db.executemany("INSERT INTO skills VALUES(?,?,1)", [(hid, hid*10+s) for s in slots])
    elif not row:
        return {0: 1}, []
    elif method == 1811 and row[1] < value <= 80:
        db.execute("UPDATE heroes SET level=? WHERE id=?", (value, hid))
    elif method == 1812 and row[2] < 5:
        db.execute("UPDATE heroes SET star=star+1 WHERE id=?", (hid,))
    elif method == 1816:
        if not db.execute("UPDATE skills SET level=level+1 WHERE hero=? AND skill=? AND level<5",
                          (hid, value)).rowcount:
            return {0: 1}, []
    elif method == 1817 and value in (0, 1):
        db.execute("UPDATE heroes SET hint=? WHERE id=?", (value, hid))
    else:
        return {0: 1}, []
    current = db.execute("SELECT * FROM heroes WHERE id=?", (hid,)).fetchone()
    result = wire.message(hero(db, current))
    return ({0: 0} if method == 1817 else {0: 0, 1: result}), [(1802, {0: result, 1: 0})]


def barrack(row):
    bid, unit, amount, finish, duration = row
    return {0: bid, 1: unit, 2: amount, 3: finish, 4: duration, 5: 0, 6: 0}


def camps(db):
    rows = db.execute("SELECT bid,unit,amount,finish,duration FROM training ORDER BY bid")
    trained = db.execute("SELECT trained FROM troops WHERE unit=10100").fetchone()[0]
    return {0: wire.objects(barrack(row) for row in rows), 1: bool(trained)}


def soldiers(db):
    rows = db.execute("SELECT unit,count FROM troops WHERE count>0 ORDER BY unit")
    return {0: b"", 1: wire.objects({0: unit, 1: n} for unit, n in rows),
            2: b"", 3: wire.message({0: b"", 1: b""})}


def advance(db, now):
    completed = list(db.execute("SELECT bid FROM training WHERE ready=0 AND finish<=? ORDER BY bid",
                                (now,)))
    db.executemany("UPDATE training SET ready=1 WHERE bid=?", completed)
    return [(2203, {0: bid, 1: False}) for bid, in completed]


def change(unit, amount, remove=False):
    return 4002, {0: b"del" if remove else b"add", 1: wire.objects([{0: unit, 1: amount}])}


def apply(db, method, args, now):
    if method < 2000:
        return hero_action(db, method, args, now)
    if method == 2251:
        unit, amount, immediate = args[0], args[1], args.get(2, 0)
        bid = TROOPS.get(unit)
        if not bid or not 1 <= amount <= 10000 or immediate not in (0, 1):
            return {0: 1}, []
        if db.execute("SELECT 1 FROM training WHERE bid=?", (bid,)).fetchone():
            return {0: 1}, []
        level, = db.execute("SELECT level FROM buildings WHERE bid=?", (bid,)).fetchone()
        duration = 0 if immediate else (amount * 12 + level - 1) // level
        job = (bid, unit, amount, now + duration, duration)
        db.execute("INSERT INTO training VALUES(?,?,?,?,?,?)", (*job, immediate))
        events = [(2203, {0: bid, 1: False})] if immediate else []
        return {0: 0, 1: wire.message(barrack(job))}, events
    if method == 2252:
        bids = args[0]
        if not bids or len(set(bids)) != len(bids) or not set(bids) <= set(TROOPS.values()):
            return {0: 1}, []
        results, events = [], []
        for bid in bids:
            row = db.execute("SELECT unit,amount FROM training WHERE bid=? AND ready=1",
                             (bid,)).fetchone()
            if not row:
                results.append({0: 1, 1: bid, 2: 0, 3: 0})
                continue
            unit, amount = row
            db.execute("UPDATE troops SET count=count+?,trained=trained+? WHERE unit=?",
                       (amount, amount, unit))
            db.execute("DELETE FROM training WHERE bid=?", (bid,))
            results.append({0: 0, 1: bid, 2: unit, 3: amount})
            goals.add(db, "train", amount)
            events.append(change(unit, amount))
        return {0: 0, 1: wire.objects(results)}, events
    if method == 2255:
        deleted = db.execute("DELETE FROM training WHERE bid=? AND ready=0", (args[0],)).rowcount
        return {0: int(not deleted), 1: b""}, []
    unit, amount = args[0], args[1]
    if not amount or not db.execute("UPDATE troops SET count=count-? WHERE unit=? AND count>=?",
                                    (amount, unit, amount)).rowcount:
        return {0: 1}, []
    return {0: 0}, [change(unit, amount, True)]
