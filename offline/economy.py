"""Local production, worker assignment, and laboratory. Clock is UTC seconds."""
from . import wire, goals

# building -> (resource, configuration ID, furniture type)
SITES = {302: (103, 401, 24), 303: (104, 501, 30),
         304: (105, 601, 36), 305: (102, 301, 18)}
TECH = {1001: 302, 1002: 303, 1003: 304, 1004: 305}


def furniture_id(bid, config):
    # CityHelper divides by a million to resolve the building from a furniture ID.
    return bid * 1_000_000 + config


STATIONS = {furniture_id(bid, conf): bid for bid, (_, conf, _) in SITES.items()}
LIMIT = 999_999_999
SECOND = 1
REQUESTS = {2801, 2807, 2808, 2818, 4101, 4102, 4103}


def initialize(db, now):
    db.execute("""CREATE TABLE IF NOT EXISTS output(
        resource INTEGER PRIMARY KEY, count INTEGER NOT NULL, stamp INTEGER NOT NULL)""")
    db.executemany("INSERT OR IGNORE INTO output VALUES(?,0,?)",
                   [(item, now) for item, _, _ in SITES.values()])
    db.execute("""CREATE TABLE IF NOT EXISTS jobs(
        sid INTEGER PRIMARY KEY REFERENCES residents(sid), station INTEGER UNIQUE NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS paused_workers(
        sid INTEGER PRIMARY KEY REFERENCES jobs(sid) ON DELETE CASCADE)""")
    db.executemany("UPDATE jobs SET station=? WHERE station=?",
                   [(furniture_id(bid, config), bid * 1000 + config)
                    for bid, (_, config, _) in SITES.items()])
    db.execute("CREATE TABLE IF NOT EXISTS science(tid INTEGER PRIMARY KEY, level INTEGER NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS lab(
        slot INTEGER PRIMARY KEY CHECK(slot=1), project INTEGER NOT NULL,
        qid INTEGER NOT NULL, end_ts INTEGER NOT NULL, duration INTEGER NOT NULL)""")


def rates(db):
    levels = dict(db.execute("SELECT bid,level FROM buildings"))
    tools = dict(db.execute("SELECT bid,level FROM furniture WHERE config<>101"))
    busy = {station for station, in db.execute(
        "SELECT station FROM jobs WHERE sid NOT IN (SELECT sid FROM paused_workers)")}
    bonus = {TECH[t]: level for t, level in db.execute("SELECT tid,level FROM science")}
    for station, bid in STATIONS.items():
        # The building works alone. A fitted workstation and a worker increase output.
        base = levels[bid] + bonus.get(bid, 0)
        extra = tools.get(bid, 0) * (2 if station in busy else 1)
        yield SITES[bid][0], base, station, extra


def accrue(db, now):
    db.executemany("""UPDATE output SET count=min(?,count+(?-stamp)*?),stamp=?
                      WHERE resource=? AND stamp<?""",
                   [(LIMIT, now, base + extra, now, item, now)
                    for item, base, _, extra in rates(db)])


def production_point(db):
    """Read the last accrual watermark and credited stock in one transaction."""
    rows = db.execute("SELECT resource, count, stamp FROM output").fetchall()
    return max(stamp for _, _, stamp in rows), {key: count for key, count, _ in rows}


def return_summary(db, before, now):
    # Only describe goods already credited by advance(). Never add them again.
    stamp, stock = before
    elapsed = max(0, now - stamp)
    items = []
    if elapsed:
        for key, count in db.execute("SELECT resource, count FROM output ORDER BY resource"):
            gain = count - stock[key]
            if gain > 0:
                items.append({0: key, 1: gain})
    return {0: wire.objects(items), 1: 0, 2: elapsed, 3: 0}


def production(db):
    # On the city HUD the last production packet also replaces spendable balances.
    from . import recruitment
    unlimited = recruitment.enabled(db)
    stock = dict(db.execute("SELECT resource,count FROM output"))
    rows = []
    for item, _, station, extra in rates(db):
        work = [{0: station, 1: SECOND, 2: 0, 3: extra}] if extra else []
        rows.append({0: item, 1: LIMIT if unlimited else stock[item], 2: wire.objects(work)})
    return {0: wire.objects(rows)}


def workplaces(db):
    return {station: extra for _, _, station, extra in rates(db) if extra}


def assign(db, sid, station, action):
    if not db.execute("SELECT 1 FROM residents WHERE sid=?", (sid,)).fetchone():
        return False
    if action == 2:
        removed = db.execute("DELETE FROM jobs WHERE sid=? AND station=?", (sid, station)).rowcount
        if removed:
            db.execute("DELETE FROM paused_workers WHERE sid=?", (sid,))
        return bool(removed)
    if action != 1 or station not in workplaces(db):
        return False
    if db.execute("SELECT 1 FROM jobs WHERE station=? AND sid<>?", (station, sid)).fetchone():
        return False
    db.execute("DELETE FROM paused_workers WHERE sid=?", (sid,))
    db.execute("INSERT INTO jobs VALUES(?,?) ON CONFLICT(sid) DO UPDATE SET station=excluded.station",
               (sid, station))
    return True


def auto_assign(db):
    if not db.execute("SELECT auto_send FROM city").fetchone()[0]:
        return
    free = sorted(workplaces(db).keys() - {s for s, in db.execute("SELECT station FROM jobs")})
    idle = [s for s, in db.execute("SELECT sid FROM residents EXCEPT SELECT sid FROM jobs ORDER BY sid")]
    db.executemany("INSERT INTO jobs VALUES(?,?)", zip(idle, free))


def project(db):
    return db.execute("SELECT project,qid,end_ts,duration FROM lab").fetchone()


def info(row):
    key, qid, end, duration = row
    return {0: key, 1: wire.message({0: end, 1: qid, 2: duration})}


def research(db):
    row = project(db)
    return {0: wire.objects({0: t, 1: lv} for t, lv in
                            db.execute("SELECT tid,level FROM science ORDER BY tid")),
            1: wire.objects([info(row)] if row else [])}


def finish(db, key):
    goals.add(db, "research", 1)
    db.execute("INSERT OR REPLACE INTO science VALUES(?,?)", divmod(key, 10))
    db.execute("DELETE FROM lab")
    return 4152, {0: key}


def advance(db, now):
    """Split elapsed time at a research boundary, including time spent closed."""
    events = []
    row = project(db)
    if row and row[2] <= now:
        accrue(db, row[2])
        events.append(finish(db, row[0]))
    accrue(db, now)
    return events


def apply(db, method, args, now):
    if method in (2807, 2808):
        workers = (args[0],) if method == 2807 else args[0]
        assigned = {sid for sid, in db.execute("SELECT sid FROM jobs")}
        if not set(workers) <= assigned:
            return {0: 1}, []
        if method == 2807:
            db.execute("DELETE FROM paused_workers WHERE sid=?", workers)
            return {0: 0, 1: now}, []
        db.executemany("INSERT OR IGNORE INTO paused_workers VALUES(?)", [(sid,) for sid in workers])
        return {0: 0}, []
    if method == 2818:
        from .community import integer_array
        failed = [sid for sid, station in args[0].items()
                  if not assign(db, sid, station, 1)]
        return {0: 0, 1: integer_array(failed)}, [(1902, production(db))]
    if method == 2801:
        if not assign(db, args[0], args[2], args[3]):
            return {0: 1}, []
        return {0: 0}, [(1902, production(db))]
    key = args[0]
    row = project(db)
    if method == 4101:
        tid, lv = divmod(key, 10)
        previous = dict(db.execute("SELECT tid,level FROM science")).get(tid, 0)
        if row or tid not in TECH or lv != previous + 1 or lv > 3 or args[1] != 1:
            return {0: 1}, []
        seconds = (2, 40, 120)[lv - 1]
        row = (key, args[1], now + seconds, seconds)
        db.execute("INSERT INTO lab VALUES(1,?,?,?,?)", row)
        return {0: 0, 1: info(row)[1]}, [(4153, info(row))]
    if not row or row[0] != key:
        return {0: 1}, []
    if method == 4102:
        return {0: 0}, [finish(db, key)]
    db.execute("DELETE FROM lab")
    return {0: 0}, [(4151, research(db))]
