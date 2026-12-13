"""Small deterministic single-player region. No remote accounts or other players."""
import json
import struct
from . import wire, community, goals, roster, economy, hospital
from .mapwire import READ

HOME = (16, 16)
CITY, RESOURCE, MONSTER = 1, 2, 3
ATTACK, GATHER = 3, 4
# point -> (kind, level, configuration id, resource)
REGION = {HOME: (CITY, 1, 0, 0)}
for i in range(1, 11):
    REGION[16+i, 16+i%2] = (MONSTER, i, 7100000+i, 0)
for i in range(1, 5):
    for lv in range(1, 9):
        REGION[16-lv, 14+i] = (RESOURCE, lv, 1250000+100*i+lv, 101+i)


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS campaign(
        id INTEGER PRIMARY KEY CHECK(id=1), wins INTEGER, losses INTEGER, best INTEGER,
        gathered INTEGER, healed INTEGER)""")
    db.execute("INSERT OR IGNORE INTO campaign VALUES(1,0,0,0,0,0)")
    db.execute("""CREATE TABLE IF NOT EXISTS marches(
        id INTEGER PRIMARY KEY AUTOINCREMENT, x INTEGER, y INTEGER, kind INTEGER,
        started INTEGER, arrival INTEGER, back INTEGER, army TEXT, heroes TEXT,
        outcome INTEGER, UNIQUE(x,y))""")
    db.execute("""CREATE TABLE IF NOT EXISTS cooldown(
        x INTEGER, y INTEGER, until_ts INTEGER, PRIMARY KEY(x,y))""")


def pt(p):
    return wire.message({0: p[0], 1: p[1]})


def precise(p):
    return wire.message({i: struct.pack("<d", v) for i, v in enumerate(p)})


def available(db):
    return REGION.keys() - set(db.execute("SELECT x,y FROM cooldown"))


def obj(db, p):
    kind, lv, config, item = REGION[p]
    row = {0: pt(p), 1: kind}
    if kind == CITY:
        name, = db.execute("SELECT nickname FROM guest").fetchone()
        level, = db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()
        guild = community.team(db)
        row[2] = wire.message({0: 1, 1: level, 2: name.encode(), 3: int(bool(guild)), 4: guild[1].encode() if guild else b"", 5: 0,
                               6: 0, 7: 0, 8: 0, 9: b"", 12: 1, 15: b"", 28: b"", 29: b""})
    elif kind == RESOURCE:
        job = db.execute("SELECT id FROM marches WHERE x=? AND y=?", p).fetchone()
        row[3] = wire.message({0: config, 1: int(bool(job)), 2: 0, 3: job[0] if job else 0, 4: 1})
    else:
        row[4] = wire.message({0: config, 1: pt(p), 2: False, 3: 0})
    return row


def unpack_map(data):
    return {int(k): v for k, v in json.loads(data).items()}


def march(row, now):
    mid, x, y, kind, start, arrival, back, army, heroes, outcome = row
    dest = (x, y)
    target, lv, config, _ = REGION[dest]
    returning = outcome != 0
    src, end = (dest, HOME) if returning else (HOME, dest)
    troops = wire.objects({0: unit, 1: n, 2: 0} for unit, n in unpack_map(army).items())
    squad = wire.message({0: mid, 1: troops, 2: hospital.pairs(unpack_map(heroes).items())})
    result = {0: mid, 1: 1, 2: pt(src), 3: pt(end), 4: precise(src), 5: precise(end),
              6: arrival if returning else start, 7: back if returning else arrival,
              8: b"", 9: 4 if returning else 2, 10: kind, 13: squad, 14: mid, 15: target,
              16: 0, 17: arrival if returning else 0, 26: outcome if outcome in (1, 2) else 0, 29: b""}
    if kind == ATTACK:
        result[38] = wire.message({0: config})
    else:
        result[30] = wire.message({0: config, 1: 0, 2: 0, 3: 0})
    return result


def initial(db, now):
    best, = db.execute("SELECT best FROM campaign").fetchone()
    troops = wire.objects(march(row, now) for row in db.execute("SELECT * FROM marches ORDER BY id"))
    yield 5651, {0: pt(HOME), 1: troops, 2: b"", 3: 1, 4: wire.message({0: 0}), 7: False, 13: b""}
    yield 6501, {0: best, 1: 0, 2: b"", 3: b"", 4: 0}
    yield 2401, {0: wire.message({0: True, 1: b"", 2: 32}), 1: b""}


def view(db, method, a, now):
    visible = available(db)
    if method == 5609:
        if a[0] != 1:
            return {0: 1}, []
        return {0: 0, 1: wire.objects([{0: 1, 1: pt(HOME)}])}, []
    if method == 5617:
        if a[0] != 1 or a[1] not in visible:
            return {0: 1}, []
        return {0: 0, 1: wire.message(obj(db, a[1]))}, []
    if method == 5607:
        p = a[0]
        if a[1] != 1 or p not in visible or REGION[p][0] != RESOURCE:
            return {0: 1}, []
        return {0: 0, 1: REGION[p][1]*100, 2: 0, 3: 10, 4: 0, 5: 0, 6: b"", 7: 0}, []
    if method == 5615:
        choices = []
        for p in visible - set(db.execute("SELECT x,y FROM marches")):
            kind, level, _, item = REGION[p]
            if kind != a[0] or not a.get(1, 0) <= level <= (a.get(2) or 10):
                continue
            if a.get(3) and a[3] != item:
                continue
            choices.append((level, p))
        if not choices:
            return {0: 1}, []
        return {0: 0, 1: pt(min(choices)[1]), 2: False}, []
    boxes = a[0]
    if not boxes or any(k != 1 or x > u or y > v for (x,y),(u,v),k in boxes):
        return {0: 1}, []
    points = [p for p in sorted(visible) if any(
        x <= p[0] <= u and y <= p[1] <= v for (x,y),(u,v),_ in boxes)]
    session = a[1]
    troops = wire.objects(march(row, now) for row in db.execute("SELECT * FROM marches ORDER BY id"))
    return {0: 0}, [
        (5652, {0: session, 1: wire.objects(obj(db, p) for p in points),
                2: True, 3: 1, 4: a.get(3, 0)}),
        (5751, {0: session, 1: troops, 2: True, 3: 1, 4: b""})]


def launch(db, args, now):
    kind, dest, (heroes, army), monster = (args[i] for i in range(4))
    if dest not in available(db) or not army:
        return {0: 1}, []
    target, _, config, _ = REGION[dest]
    if (kind, target) not in ((ATTACK, MONSTER), (GATHER, RESOURCE)):
        return {0: 1}, []
    if monster not in (None, 0, config):
        return {0: 1}, []
    jobs = list(db.execute("SELECT x,y,heroes FROM marches"))
    if len(jobs) >= 2 or any((x,y) == dest for x,y,_ in jobs):
        return {0: 1}, []
    used = {h for _,_,data in jobs for h in unpack_map(data).values()}
    owned = {h for h, in db.execute("SELECT id FROM heroes")}
    if len(set(heroes.values())) != len(heroes) or not set(heroes.values()) <= owned-used:
        return {0: 1}, []
    stock = dict(db.execute("SELECT unit,count FROM troops"))
    if any(not 0 < n <= stock.get(u, 0) for u,n in army.items()):
        return {0: 1}, []
    duration = max(1, abs(dest[0]-HOME[0])+abs(dest[1]-HOME[1]))
    db.executemany("UPDATE troops SET count=count-? WHERE unit=?", [(n,u) for u,n in army.items()])
    mid = db.execute("""INSERT INTO marches(x,y,kind,started,arrival,back,army,heroes,outcome)
        VALUES(?,?,?,?,?,?,?,?,0)""", (*dest, kind, now, now+duration, now+duration*2,
                                        json.dumps(army), json.dumps(heroes))).lastrowid
    data = wire.message(march(db.execute("SELECT * FROM marches WHERE id=?", (mid,)).fetchone(), now))
    events = [roster.change(u, n, True) for u,n in army.items()]
    return {0: 0, 1: data}, events + [(5752, {0: data, 1: 1})]


def returning(db, mid, now):
    row = db.execute("SELECT * FROM marches WHERE id=?", (mid,)).fetchone()
    return 5753, {0: mid, 1: 1, 2: row[3], 3: wire.message(march(row, now)), 4: 1}


def apply(db, method, a, now):
    if method in READ:
        return view(db, method, a, now)
    if method == 5701:
        return launch(db, a, now)
    row = db.execute("SELECT started FROM marches WHERE id=? AND outcome=0", (a[0],)).fetchone()
    if not row or a.get(1, 0):
        return {0: 1}, []
    db.execute("UPDATE marches SET outcome=3,arrival=?,back=? WHERE id=?",
               (now, now+max(1, now-row[0]), a[0]))
    return {0: 0}, [returning(db, a[0], now)]


def advance(db, now):
    events = []
    levels = {h: lv*star for h,lv,star in db.execute("SELECT id,level,star FROM heroes")}
    for row in list(db.execute("SELECT * FROM marches WHERE arrival<=? ORDER BY back,id", (now,))):
        mid,x,y,kind,start,arrival,back,army_data,heroes_data,outcome = row
        p = (x, y)
        target, lv, _, resource = REGION[p]
        army = unpack_map(army_data)
        if not outcome:
            power = sum(army.values()) + sum(levels[h] for h in unpack_map(heroes_data).values())
            outcome = 1 if kind == GATHER or power >= 5*lv else 2
            db.execute("UPDATE marches SET outcome=? WHERE id=?", (outcome, mid))
            if outcome == 1:
                db.execute("INSERT OR REPLACE INTO cooldown VALUES(?,?,?)", (x,y,back+60))
                events.append((5655, {0: pt(p), 1: 1, 2: target, 3: 0}))
            events.append(returning(db, mid, now))
        if back > now:
            continue
        if kind == ATTACK and outcome != 3:
            if outcome == 1:
                goals.add(db, "win", 1)
                db.execute("UPDATE campaign SET wins=wins+1,best=max(best,?)", (lv,))
                db.execute("""INSERT INTO inventory VALUES(600002,?) ON CONFLICT(item)
                              DO UPDATE SET amount=amount+excluded.amount""", (lv,))
                events.append((1102, {0: b"add", 1: wire.objects([{0: 600002, 1: lv}])}))
            else:
                db.execute("UPDATE campaign SET losses=losses+1")
            for unit, n in army.items():
                injured = (n+9)//10 if outcome == 1 else (n+1)//2
                db.execute("UPDATE patients SET wounds=wounds+? WHERE unit=?", (injured, unit))
                army[unit] -= injured
            events.append((2303, {0: hospital.wounded(db)}))
        elif kind == GATHER and outcome == 1:
            amount = min(lv*100, sum(army.values())*10)
            db.execute("UPDATE output SET count=min(?,count+?) WHERE resource=?",
                       (economy.LIMIT, amount, resource))
            db.execute("UPDATE campaign SET gathered=gathered+?", (amount,))
            events.append((1902, economy.production(db)))
        for unit, number in army.items():
            if number:
                db.execute("UPDATE troops SET count=count+? WHERE unit=?", (number,unit))
                events.append(roster.change(unit, number))
        db.execute("DELETE FROM marches WHERE id=?", (mid,))
        events.extend([(5754, {0: mid, 1: 1, 2: kind, 3: 1}), (5762, {0: outcome})])
    expired = list(db.execute("SELECT x,y FROM cooldown WHERE until_ts<=?", (now,)))
    db.execute("DELETE FROM cooldown WHERE until_ts<=?", (now,))
    for p in expired:
        events.append((5653, {0: wire.message(obj(db, p)), 1: 1, 2: 0}))
    return events
