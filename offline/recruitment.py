"""Optional local city UI and recruitment model. No account, network or real purchases."""
from collections import Counter

from . import roster, wire

KEYS = {1: 600001, 2: 600002}
HUD = ((100101, 2), (600007, 1), (600010, 1))
CAP = 999_999_999
DAY = 86400
# GetFreeNextSearchTime adds these configured intervals to the wire timestamp.
INTERVAL = {1: 300, 2: 171000}


def enable(db):
    """Opt a local SQLite save into the post-tutorial interface. Caller owns transaction."""
    db.execute("""CREATE TABLE IF NOT EXISTS recruitment(
        id INTEGER PRIMARY KEY CHECK(id=1), free INTEGER, day INTEGER,
        score INTEGER, basic INTEGER, epic INTEGER)""")
    db.execute("INSERT OR IGNORE INTO recruitment VALUES(1,0,0,0,0,0)")
    ensure_timers(db)
    settle(db)
    db.executemany("""INSERT INTO guide VALUES(?,?) ON CONFLICT(id)
                      DO UPDATE SET step=max(step,excluded.step)""", HUD)


def settle(db):
    """A post-tutorial town has already skipped the normal first arrivals."""
    if db.execute("SELECT 1 FROM residents LIMIT 1").fetchone():
        return
    from . import city, economy, quests
    for sid, home in enumerate(city.BEDS, 1):
        db.execute("""INSERT INTO residents(sid,home)
                      SELECT ?,bid FROM furniture WHERE bid=? AND config=101 AND level>0""",
                   (sid, home))
    economy.auto_assign(db)
    quests.update(db)


def enabled(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recruitment'").fetchone() is not None


def state(db, now):
    free, day, score, basic, epic = db.execute(
        "SELECT free,day,score,basic,epic FROM recruitment WHERE id=1").fetchone()
    return free if day == now // 86400 else 0, score, basic, epic


def ensure_timers(db):
    db.execute("""CREATE TABLE IF NOT EXISTS free_draws(
        kind INTEGER PRIMARY KEY CHECK(kind IN (1,2)), last_used INTEGER NOT NULL)""")


def last_used(db, now):
    return dict(db.execute("SELECT kind,last_used FROM free_draws WHERE last_used>=?",
                           (now - now % DAY,)))


def timers(db, now):
    used = last_used(db, now)
    # The stock client adds 171000s for Epic. Align its countdown to the
    # next UTC midnight while keeping the actual usage time in the save.
    if 2 in used:
        used[2] = (used[2] // DAY + 1) * DAY - INTERVAL[2]
    return wire.objects({0: kind, 1: used.get(kind, 0)} for kind in KEYS)


def initial(db, now):
    if enabled(db):
        free, score, basic, epic = state(db, now)
        yield 4703, {0: free, 1: score, 2: timers(db, now), 3: bool(basic), 4: bool(epic)}
        yield 9675, {0: b"", 1: b"", 2: b""}
        yield 21250, {0: 0, 1: 0, 2: 0, 3: b"", 4: b"", 5: 0}
        yield 12525, {0: 0, 1: 0, 2: 0, 3: 0}
        yield 1550, {0: wire.message({0: 0, 1: 0})}


def decode(method, data):
    if method == 2001:
        fields, tail = wire.read_fields(data, range(4), blobs={3})
        if not {0, 1} <= fields.keys() or fields.get(2, 0) not in (0, 1):
            raise ValueError("invalid quick buy")
    else:
        fields, tail = wire.read_ints(data, range(3))
        if fields.keys() != {0, 1, 2}:
            raise ValueError("incomplete draw")
    return fields, tail


def items(rows):
    return wire.objects({0: item, 1: count} for item, count in rows.items())


def stock(db, item):
    row = db.execute("SELECT amount FROM inventory WHERE item=?", (item,)).fetchone()
    return row[0] if row else 0


def grant(db, rows):
    db.executemany("""INSERT INTO inventory VALUES(?,?) ON CONFLICT(item)
                      DO UPDATE SET amount=amount+excluded.amount""", rows.items())
    return 1102, {0: b"add", 1: items(rows)}


def apply(db, method, args, now):
    """All effects share the caller's transaction and session replay cache."""
    if not enabled(db):
        return {0: 1}, []
    if method == 2001:
        key, count = args[0], args[1]
        if (key not in KEYS.values() or count not in (1, 10, 100) or args.get(2)
                # Empty use_item_extra encodes a struct with a zero field count.
                or args.get(3) not in (None, b"", b"\x00\x00")
                or stock(db, key) + count > CAP):
            return {0: 1}, []
        batch = {key: count}
        return {0: 0, 1: items(batch)}, [grant(db, batch)]

    kind, cost, count = args[0], args[1], args[2]
    if kind not in (1, 2, 3) or count not in (1, 10) or cost not in (1, 2):
        return {0: 1}, []
    free, score, basic, epic = state(db, now)
    spend = None
    if kind == 3:
        if score < 720 * count:
            return {0: 1}, []
        score -= 720 * count
    else:
        if cost == 2:
            spend = KEYS[kind]
            if stock(db, spend) < count:
                return {0: 1}, []
        elif count != 1:
            return {0: 1}, []
        else:
            used = last_used(db, now)
            if kind == 2 and 2 in used:
                return {0: 1}, []
            if kind == 1:
                if free >= 5 or (1 in used and now < used[1] + INTERVAL[1]):
                    return {0: 1}, []
                free += 1
        score = min(CAP, score + (8 if kind == 1 else 30) * count)

    # A single draw animation dereferences slots 1, 2 and 3. Ten draws use
    # a map keyed by item ID, so distinct IDs must survive aggregation.
    hero = 50004 if kind == 2 else 50000
    owned = db.execute("SELECT 1 FROM heroes WHERE id=?", (hero,)).fetchone()
    unlock = kind != 3 and not owned
    pool = [500000 + i for i in range(10)]
    if kind == 2:
        pool = pool[4:] + pool[:4]
    if kind == 3:
        pool[0] = 500012
    if unlock:
        pool[0] = hero
    groups = [[(pool[(i + j) % 10], 1) for j in range(3)] for i in range(count)]
    # A hero is unlocked only once even when a ten-draw sequence wraps.
    if unlock:
        for group in groups[1:]:
            for j, (item, _) in enumerate(group):
                if item == hero:
                    group[j] = (pool[4], 1)
    rewards = Counter(item for group in groups for item, _ in group)
    inventory = rewards.copy()
    if unlock:
        del inventory[hero]
    if any(stock(db, item) + n > CAP for item, n in inventory.items()):
        return {0: 1}, []

    events = []
    if spend:
        db.execute("UPDATE inventory SET amount=amount-? WHERE item=?", (count, spend))
        db.execute("DELETE FROM inventory WHERE item=? AND amount=0", (spend,))
        events.append((1102, {0: b"del", 1: items({spend: count})}))
    if unlock:
        result, changes = roster.hero_action(db, 1813, {0: hero}, now)
        if result[0]:
            raise RuntimeError("local roster and draw disagree")
        events.extend(changes)
    events.append(grant(db, inventory))
    if kind in KEYS and cost == 1:
        db.execute("INSERT OR REPLACE INTO free_draws VALUES(?,?)", (kind, now))
    db.execute("""UPDATE recruitment SET free=?,day=?,score=?,basic=?,epic=? WHERE id=1""",
               (free, now // 86400, score, basic + (count if kind == 1 else 0),
                epic + (count if kind == 2 else 0)))
    ordered = wire.objects({0: pos, 1: items(dict(group))}
                           for pos, group in enumerate(groups, 1))
    return {0: 0, 1: b"", 2: timers(db, now), 3: items(rewards), 4: ordered, 5: free}, events
