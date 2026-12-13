"""Local chapter goals and one-time inventory rewards."""
from . import wire

GOALS = {1001: dict(zip(range(1340001, 1340010), (1, 1, 1, 1, 1, 1, 2, 1, 2))),
         1002: dict(zip(range(1340101, 1340107), (2, 2, 2, 4, 2, 3)))}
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
        1340004: tools.get((302, 401), 0), 1340005: int(302401 in workers),
        1340006: buildings[305], 1340007: tools.get((305, 301), 0),
        1340008: int(305301 in workers), 1340009: buildings[301],
        1340101: tools[308, 101], 1340102: tools.get((308, 103), 0),
        1340103: buildings[308], 1340104: tools[308, 101],
        1340105: buildings[302], 1340106: buildings[301],
    }
    db.executemany("UPDATE goals SET progress=? WHERE id=? AND progress<?",
                   [(min(values[q], target), q, min(values[q], target))
                    for goals in GOALS.values() for q, target in goals.items()])


def current(db):
    done = {n for n, in db.execute("SELECT id FROM chapters")}
    return next((c for c in GOALS if c not in done), max(GOALS)), done


def snapshot(db):
    chapter, done = current(db)
    rows = list(db.execute("SELECT id,progress,claimed FROM goals ORDER BY id"))
    active = [row for row in rows if row[0] in GOALS[chapter]]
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
