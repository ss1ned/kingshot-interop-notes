"""Single-player city state. IDs refer to build 205. Rules are local choices."""
import struct

from . import economy, community, expedition, goals, hospital, quests, roster, wire

BUILDINGS = tuple(range(301, 310)) + (318, 321, 322, 323, 324, 327, 329)
FURNITURE = {(bid, config): kind for bid, (_, config, kind) in economy.SITES.items()}
FURNITURE.update({(308, 101): 1, (309, 101): 1, (308, 103): 2, (309, 103): 2})
BEDS = (308, 309)
# Start of each interval in UTC seconds for local schedule group 1.
SHIFTS = (0, 14400, 16200, 43200, 52200, 75600, 84600)


def initialize(db, now):
    db.execute("""CREATE TABLE IF NOT EXISTS city(
        id INTEGER PRIMARY KEY CHECK(id=1), heat INTEGER NOT NULL DEFAULT 0,
        boost INTEGER NOT NULL DEFAULT 0, flag INTEGER NOT NULL DEFAULT 0,
        auto_send INTEGER NOT NULL DEFAULT 0, save_ts INTEGER NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO city(id,save_ts) VALUES(1,?)", (now,))
    db.execute("""CREATE TABLE IF NOT EXISTS guide(
        id INTEGER PRIMARY KEY, step INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS furniture(
        bid INTEGER NOT NULL, config INTEGER NOT NULL, level INTEGER NOT NULL,
        PRIMARY KEY(bid,config), FOREIGN KEY(bid) REFERENCES buildings(bid))""")
    db.executemany("INSERT OR IGNORE INTO furniture VALUES(?,101,1)", [(b,) for b in BEDS])
    db.execute("""CREATE TABLE IF NOT EXISTS residents(
        sid INTEGER PRIMARY KEY, home INTEGER UNIQUE NOT NULL,
        FOREIGN KEY(home) REFERENCES buildings(bid))""")
    db.execute("""CREATE TABLE IF NOT EXISTS welfare(
        sid INTEGER PRIMARY KEY REFERENCES residents(sid),
        sleep REAL, comfort REAL, mood REAL, satiety REAL, health REAL)""")
    db.execute("CREATE TABLE IF NOT EXISTS law(id INTEGER PRIMARY KEY CHECK(id=1), points INTEGER)")
    db.execute("INSERT OR IGNORE INTO law VALUES(1,0)")
    db.execute("""CREATE TABLE IF NOT EXISTS work_cycles(
        kind INTEGER, target INTEGER, until_ts INTEGER NOT NULL,
        PRIMARY KEY(kind,target))""")


def fid(bid, config):
    # Local instance keys must be distinct even for beds of the same type.
    return economy.furniture_id(bid, config)


def resident(sid, home, job=0):
    bed = fid(home, 101)
    # The Lua client treats even a zero cure end time as active treatment.
    fields = {0: sid, 1: 2 if job else 1, 2: bed, 6: sid * 2, 7: sid, 9: False}
    if job:
        fields[3] = job
    return fields


def furniture(bid, config, level, occupant=None, output=0):
    seats = b"" if occupant is None else b"\x04" + occupant.to_bytes(4, "little")
    return {0: fid(bid, config), 1: wire.message({
        0: config, 1: FURNITURE[bid, config], 2: level}),
        3: 0, 4: 0, 5: seats, 6: output}


def schedule(now):
    today = now - now % 86400
    index = max(i for i, start in enumerate(SHIFTS) if today + start <= now)
    return {0: index + 1, 1: today + SHIFTS[index], 2: now}


def population(db, now, report=None):
    auto, saved = db.execute("SELECT auto_send,save_ts FROM city").fetchone()
    roster = list(db.execute("SELECT sid,home FROM residents ORDER BY sid"))
    points, = db.execute("SELECT points FROM law").fetchone()
    welfare = {sid: values for sid, *values in db.execute(
        "SELECT sid,sleep,comfort,mood,satiety,health FROM welfare")}
    stats = []
    for sid, _ in roster:
        values = welfare.get(sid, (100.0,) * 5)
        stats.append({0: sid, **{i: struct.pack("<d", v) for i, v in enumerate(values, 1)}})
    yield 3051, {0: wire.message({0: points, 1: wire.objects(stats)}), 1: saved}
    yield 3351, schedule(now)
    jobs = dict(db.execute("SELECT sid,station FROM jobs"))
    yield 2851, {0: wire.objects(resident(sid, home, jobs.get(sid, 0)) for sid, home in roster),
                 1: wire.message({0: 0, 1: 0}), 2: bool(roster),
                 3: b"", 4: b"", 5: auto}
    yield 2855, report if report is not None else {0: b"", 1: 0, 2: 0, 3: 0}


def shelter(db):
    heat, boost, flag = db.execute("SELECT heat,boost,flag FROM city").fetchone()
    items = {}
    output = economy.workplaces(db)
    jobs = dict(db.execute("SELECT station,sid FROM jobs"))
    for bid, config, level, sid in db.execute("""
        SELECT f.bid,f.config,f.level,r.sid FROM furniture f
        LEFT JOIN residents r ON r.home=f.bid AND f.config=101 ORDER BY f.bid,f.config"""):
        station = fid(bid, config)
        items.setdefault(bid, []).append(furniture(bid, config, level,
                                                   jobs.get(station, sid), output.get(station, 0)))
    buildings = []
    for bid, level in db.execute("SELECT bid,level FROM buildings ORDER BY bid"):
        base = {0: level, 1: 0, 2: wire.objects(items.get(bid, ())), 3: 1}
        row = {0: bid, 1: wire.message(base), 2: 0, 4: 0, 5: 0, 8: 0}
        if bid == 301:
            row.update({4: heat, 5: boost})
        if bid == 306:
            row.update({6: b"", 7: 0})
        buildings.append(row)
    return {0: wire.objects(buildings), 1: flag}


def snapshot(db, now, town_level, report=None):
    """Empty collections describe a new town. No purchases, online events or units."""
    yield 3603, {0: b"", 1: b"", 2: 0, 3: False, 4: False}
    yield 3607, {0: b""}
    yield 8001, {0: wire.objects({0: k, 1: v} for k, v in
                                 db.execute("SELECT id,step FROM guide ORDER BY id"))}
    for tag in (1401, 3701, 7226, 30642):
        yield tag, {0: b""}
    yield 1651, {0: wire.message({0: b"", 1: b"", 2: 0})}
    yield 4151, economy.research(db)
    yield 2201, roster.camps(db)
    yield 2301, hospital.snapshot(db)
    yield 4001, roster.soldiers(db)
    yield 4303, {0: b"", 1: b""}
    yield 4402, goals.snapshot(db,goals.DAILY)
    yield 4502, goals.snapshot(db,goals.GROWTH)
    yield 3951, quests.snapshot(db)
    yield from community.snapshot(db)
    yield from expedition.initial(db, now)
    yield from population(db, now, report)
    heat, boost = db.execute("SELECT heat,boost FROM city").fetchone()
    yield 2752, {0: heat, 1: boost}
    yield 2750, shelter(db)


def work_end(db, method, target, now, duration):
    # The client can ask again after a reconnect. Preserve a running interval.
    db.execute("""INSERT INTO work_cycles VALUES(?,?,?)
                  ON CONFLICT(kind,target) DO UPDATE SET until_ts=excluded.until_ts
                  WHERE until_ts<=?""", (method, target, now + duration, now))
    return db.execute("SELECT until_ts FROM work_cycles WHERE kind=? AND target=?",
                      (method, target)).fetchone()[0]


def apply(db, method, args, now):
    """Return response fields and subsequent events within the caller's transaction."""
    a, b = args[0], args.get(1, 0)
    events = []
    result = {0: 0}
    if method == 2707:
        if a not in (0, 1) or b not in (0, 1) or b > a:
            return {0: 1}, []
        db.execute("UPDATE city SET heat=?,boost=?", (a, b))
        events.append((2752, {0: a, 1: b}))
    elif method == 2711:
        if not a.keys() <= {fid(home, 101) for home in BEDS}:
            return {0: 1}, []
        result[1] = wire.objects({0: key, 1: work_end(db, method, key, now, 300)} for key in a)
    elif method == 2809:
        if not db.execute("SELECT 1 FROM jobs WHERE sid=?", (a,)).fetchone():
            return {0: 1}, []
        result[1] = work_end(db, method, a, now, 40)
    elif method == 2712:
        db.execute("UPDATE city SET flag=?", (a,))
        result[1] = a
    elif method == 8001:
        if not a:
            return {0: 1}, []
        # Bound the serialized guide map so it always fits in one frame.
        if not db.execute("SELECT 1 FROM guide WHERE id=?", (a,)).fetchone():
            if db.execute("SELECT count(*) FROM guide").fetchone()[0] >= 512:
                return {0: 1}, []
        db.execute("""INSERT INTO guide VALUES(?,?) ON CONFLICT(id)
                      DO UPDATE SET step=max(step,excluded.step)""", (a, b))
    elif method == 3001:
        if not b.keys() <= {row[0] for row in db.execute("SELECT sid FROM residents")}:
            return {0: 1}, []
        db.execute("UPDATE law SET points=?", (a,))
        db.executemany("INSERT OR REPLACE INTO welfare VALUES(?,?,?,?,?,?)",
                       [(sid, *values) for sid, values in b.items()])
    elif method == 2817:
        if a not in (0, 1):
            return {0: 1}, []
        db.execute("UPDATE city SET auto_send=?", (a,))
    elif method == 2811:
        # One local arrival per option, one permanent bed per person.
        if a not in (1, 2):
            return {0: 1}, []
        home = BEDS[a - 1]
        if db.execute("INSERT OR IGNORE INTO residents VALUES(?,?)", (a, home)).rowcount:
            events.append((2852, {0: wire.objects([resident(a, home)])}))
    elif method in (2703, 2704):
        if (a, b) not in FURNITURE:
            return {0: 1}, []
        if method == 2704:
            db.execute("INSERT OR IGNORE INTO furniture VALUES(?,?,1)", (a, b))
        else:
            add = args[2]
            if not 1 <= add <= 9 or not db.execute(
                    "UPDATE furniture SET level=level+? WHERE bid=? AND config=? AND level+?<=10",
                    (add, a, b, add)).rowcount:
                return {0: 1}, []
        level, = db.execute("SELECT level FROM furniture WHERE bid=? AND config=?", (a, b)).fetchone()
        if method == 2703:
            result[1] = level
        else:
            occupant = db.execute("SELECT sid FROM residents WHERE home=? AND ?=101", (a, b)).fetchone()
            result[1] = wire.message(furniture(a, b, level, occupant[0] if occupant else None))
    else:
        raise ValueError("unsupported city operation")
    db.execute("UPDATE city SET save_ts=?", (now,))
    return result, events
