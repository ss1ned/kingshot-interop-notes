"""Local chapter goals and one-time inventory rewards."""
from . import wire

GOALS = {1001: dict(zip(range(1340001, 1340010), (1, 1, 1, 1, 1, 1, 2, 1, 2))),
         1002: dict(zip(range(1340101, 1340107), (2, 2, 2, 4, 2, 3)))}
# Keys follow the level groups of build 205. Requirements are local game rules.
# Each metric corresponds to a concrete action supported by this server.
CAMPAIGN = {
    1003: ((1,4,5,2,3,6,7), "301 305 307 303 residents workers trained", (4,2,2,2,2,2,10)),
    1004: ((1,2,3,4,5,6,7,8), "301 321 322 323 heroes trained wins healed", (5,2,2,2,1,20,1,1)),
    1005: ((1,2,3,4,5,6,7), "301 329 science gathered heroes hero_level best", (6,2,1,100,2,10,2)),
    1006: ((1,2,3,4,5,6,7,8,9,10), "301 302 303 304 305 324 327 wins healed gathered",
           (7,4,4,4,4,2,3,3,5,200)),
    1007: ((4,1,2,3,5,6), "301 318 heroes stars trained best", (8,3,3,3,60,4)),
    1008: ((1,2,3,8,9,10,11,12,13,14), "301 321 322 323 329 science wins best gathered healed",
           (9,4,4,4,4,5,5,5,300,10)),
    1009: ((1,10,11,12,13,2,3,4,5,6,7,14), "301 302 303 304 305 324 327 heroes hero_level trained best science",
           (10,6,6,6,6,5,5,4,30,100,7,8)),
    1010: ((1,9,3,4,5,6,7,8,2), "301 329 science heroes stars wins best gathered healed",
           (12,6,12,6,5,10,10,500,30)),
}
RULES = {}
for chapter, (suffixes, metrics, targets) in CAMPAIGN.items():
    base = 1340000 + (chapter-1001)*100
    GOALS[chapter] = {base+s: t for s, t in zip(suffixes, targets)}
    RULES.update({base+s: m for s, m in zip(suffixes, metrics.split())})
TOKEN = 600002
REQUESTS = {3901, 3902}


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY, progress INTEGER, claimed INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS chapters(id INTEGER PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS inventory(item INTEGER PRIMARY KEY, amount INTEGER)")
    db.executemany("INSERT OR IGNORE INTO goals VALUES(?,0,0)",
                   [(key,) for chapter in GOALS.values() for key in chapter])
    update(db)


def update(db):
    buildings = dict(db.execute("SELECT bid,level FROM buildings"))
    tools = {(bid, config): level for bid, config, level in db.execute("SELECT * FROM furniture")}
    workers = {station for station, in db.execute("SELECT station FROM jobs")}
    values = {
        1340001: buildings[301], 1340002: buildings[306], 1340003: buildings[302],
        1340004: tools.get((302, 401), 0), 1340005: int(302000401 in workers),
        1340006: buildings[305], 1340007: tools.get((305, 301), 0),
        1340008: int(305000301 in workers), 1340009: buildings[301],
        1340101: tools[308, 101], 1340102: tools.get((308, 103), 0),
        1340103: buildings[308], 1340104: tools[308, 101],
        1340105: buildings[302], 1340106: buildings[301],
    }
    stats = {str(k): level for k,level in buildings.items()}
    stats.update(zip(("wins","best","gathered","healed"), db.execute(
        "SELECT wins,best,gathered,healed FROM campaign").fetchone()))
    stats.update(zip(("heroes","hero_level","stars"), db.execute(
        "SELECT count(*),coalesce(max(level),0),coalesce(max(star),0) FROM heroes").fetchone()))
    stats.update(workers=len(workers), residents=db.execute("SELECT count(*) FROM residents").fetchone()[0],
                 science=db.execute("SELECT coalesce(sum(level),0) FROM science").fetchone()[0],
                 trained=db.execute("SELECT sum(trained) FROM troops").fetchone()[0])
    values.update({key:stats[metric] for key, metric in RULES.items()})
    db.executemany("UPDATE goals SET progress=? WHERE id=? AND progress<?",
                   [(min(values[q], target), q, min(values[q], target))
                    for goals in GOALS.values() for q, target in goals.items()])


def current(db):
    done = {n for n, in db.execute("SELECT id FROM chapters")}
    return next((c for c in GOALS if c not in done), max(GOALS)), done


def snapshot(db):
    chapter, done = current(db)
    rows = list(db.execute("SELECT id,progress,claimed FROM goals ORDER BY id"))
    lookup = {q: (q, value, claimed) for q, value, claimed in rows}
    active = [lookup[q] for q in GOALS[chapter]]
    return {0: wire.objects({0: q, 1: value} for q, value, _ in active), 1: chapter,
            2: wire.objects({0: c, 1: True} for c in sorted(done)),
            5: wire.objects({0: q, 1: bool(claimed)} for q, value, claimed in active
                            if value >= GOALS[chapter][q])}


def backpack(db):
    return {0: wire.objects({0: key, 1: count} for key, count in
                            db.execute("SELECT item,amount FROM inventory ORDER BY item"))}


def apply(db, method, args, now):
    key = args[0]
    chapter, done = current(db)
    goals = GOALS[chapter]
    if method == 3902:
        if key not in goals or not db.execute(
                "UPDATE goals SET claimed=1 WHERE id=? AND claimed=0 AND progress>=?",
                (key, goals[key])).rowcount:
            return {0: 1}, []
        count = 1
    else:
        claimed = {q for q, in db.execute("SELECT id FROM goals WHERE claimed=1")}
        if key != chapter or key in done or not goals.keys() <= claimed:
            return {0: 1}, []
        db.execute("INSERT INTO chapters VALUES(?)", (chapter,))
        count = 5
    db.execute("""INSERT INTO inventory VALUES(?,?) ON CONFLICT(item)
                  DO UPDATE SET amount=amount+excluded.amount""", (TOKEN, count))
    return {0: 0}, [(1102, {0: b"add", 1: wire.objects([{0: TOKEN, 1: count}])}),
                    (3951, snapshot(db))]
