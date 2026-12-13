"""UTC daily activity and one-time growth milestones in the local save."""
from . import wire
from .community import integer_array

DAILY = {1320000: ("visit", 1), 1320010: ("upgrade", 1), 1320011: ("upgrade", 5),
         1320020: ("train", 5), 1320030: ("research", 1), 1320070: ("win", 1)}
GROWTH = {1330001: (301,5), 1330002: (302,5), 1330003: (305,5),
          1330004: (301,6), 1330005: (302,6), 1330006: (305,6)}
METHODS = {4401, 4405, 4501}


def initialize(db, now):
    db.execute("""CREATE TABLE IF NOT EXISTS milestones(
        id INTEGER PRIMARY KEY, progress INTEGER DEFAULT 0, claimed INTEGER DEFAULT 0)""")
    db.execute("CREATE TABLE IF NOT EXISTS cycle(id INTEGER PRIMARY KEY CHECK(id=1), day INTEGER)")
    db.execute("INSERT OR IGNORE INTO cycle VALUES(1,?)", (now//86400,))
    db.executemany("INSERT OR IGNORE INTO milestones(id) VALUES(?)", [(n,) for n in (*DAILY,*GROWTH)])
    rollover(db, now)
    grow(db)


def rollover(db, now):
    day = now // 86400
    if db.execute("UPDATE cycle SET day=? WHERE day<?", (day,day)).rowcount:
        db.executemany("UPDATE milestones SET progress=0,claimed=0 WHERE id=?", [(n,) for n in DAILY])
    add(db, "visit", 1)


def add(db, action, value):
    for key,(kind,target) in DAILY.items():
        if kind == action:
            db.execute("UPDATE milestones SET progress=min(?,progress+?) WHERE id=? AND progress<?",
                       (target, value, key, target))


def grow(db):
    levels = dict(db.execute("SELECT bid, level FROM buildings"))
    db.executemany("UPDATE milestones SET progress=max(progress,?) WHERE id=?",
                   [(min(levels[b],limit),k) for k,(b,limit) in GROWTH.items()])


def score(db):
    return 10 * sum(n for k,n in db.execute("SELECT id,claimed FROM milestones") if k in DAILY)


def snapshot(db, table):
    rows = [(k,n,done) for k,n,done in db.execute(
        "SELECT id,progress,claimed FROM milestones ORDER BY id") if k in table]
    state = {0: wire.objects({0:k,1:n} for k,n,_ in rows),
             1: wire.objects({0:k,1:bool(done)} for k,n,done in rows if n>=table[k][1])}
    if table is DAILY:
        state.update({2:db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()[0],
                      3:score(db)})
    return state


def claim(db, method, args):
    keys = args[0] if method == 4405 else (args[0],)
    table = GROWTH if method == 4501 else DAILY
    ready = {k for k,n,done in db.execute("SELECT id,progress,claimed FROM milestones")
             if k in table and n>=table[k][1] and not done}
    if not keys or len(set(keys)) != len(keys) or not set(keys) <= ready:
        return {0:1}, []
    before = score(db)
    db.executemany("UPDATE milestones SET claimed=1 WHERE id=?", [(n,) for n in keys])
    points = score(db)
    level, = db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()
    boxes = [min(level,30)*100+1] if before < 40 <= points else []
    count = len(keys) + 3*len(boxes)
    db.execute("""INSERT INTO inventory VALUES(600002,?) ON CONFLICT(item)
                  DO UPDATE SET amount=amount+excluded.amount""", (count,))
    events = [(1102, {0:b"add",1:wire.objects([{0:600002,1:count}])})]
    if table is GROWTH:
        return {0:0,1:b""}, events + [(4502, snapshot(db,GROWTH))]
    return {0:0,1:points,2:integer_array(boxes),3:b""}, events + [
        (4404,{0:points}), (4402,snapshot(db,DAILY))]
