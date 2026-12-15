"""Local services requested as the city controllers start."""
from . import wire

READ = {2002, 2005, 2501, 2514, 3613, 8456, 8702, 15864, 30841}
WRITE = {1703, 2901}


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS city_services(
        id INTEGER PRIMARY KEY CHECK(id=1), meals INTEGER NOT NULL, queue_until INTEGER NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO city_services VALUES(1,0,0)")


def queue_until(db):
    return db.execute("SELECT queue_until FROM city_services WHERE id=1").fetchone()[0]


def queues(db):
    for qid, until in ((1, -1), (2, queue_until(db))):
        yield {0: qid, 1: wire.message({1: 1, 2: until, 3: until != 0}),
               2: 1, 3: 0, 4: 0, 5: 0}


def apply(db, method, fields, now):
    if method == 1703:
        count = fields[0]
        if not 1 <= count <= 999999999:
            return {0: 1}, []
        db.execute("UPDATE city_services SET meals=meals+? WHERE id=1", (count,))
        return {0: 0}, []
    if method != 2901:
        raise ValueError("unknown city action")
    qid, diamond, count = fields[0], fields.get(1, 0), fields.get(2, 1)
    if qid == 1:
        return {0: 0, 1: -1}, []
    if qid != 2 or not 0 <= count <= 999:
        return {0: 1}, []
    previous = queue_until(db)
    if not previous and not diamond and count <= 1:
        until = now + 900
    elif diamond and count:
        # Local diamonds are fixed. No transaction with a storefront.
        until = max(now, previous) + 172800 * count
    else:
        return {0: 1}, []
    db.execute("UPDATE city_services SET queue_until=? WHERE id=1", (until,))
    return {0: 0, 1: until}, []


def discard_settings(data):
    # Only check array framing. Do not persist or log device values.
    fields, rest = wire.read_fields(data, {0}, blobs={0})
    buf = fields.get(0, b"")
    n = 0
    while buf:
        size = int.from_bytes(buf[:4], "little")
        if len(buf) < 4 + size or size > 256 or n == 8:
            raise ValueError("invalid settings array")
        buf = buf[4 + size:]
        n += 1
    return {}, rest



def decode(method, data):
    if method == 3613:
        return discard_settings(data)
    if method in WRITE or method == 15864:
        fields, rest = wire.read_ints(data, {0, 1, 2} if method == 2901 else {0})
        if 0 not in fields or fields.get(1, 0) not in (0, 1):
            raise ValueError("invalid city service request")
        return fields, rest
    if method in (2514, 8456, 8702, 30841):
        return {}, data
    if method == 2005:
        fields, rest = wire.read_ids(data, 96)
        ids = fields[0]
        if len(set(ids)) != len(ids) or any(not 1 <= i <= 2147483647 for i in ids):
            raise ValueError("invalid shop IDs")
        return fields, rest
    keys = {0, 1, 2} if method == 2501 else {0}
    fields, rest = wire.read_ints(data, keys)
    if fields.keys() != keys or any(not 0 <= i <= 2147483647 for i in fields.values()):
        raise ValueError("invalid entry request")
    if not fields[0] or (method == 2501 and fields[1] > fields[2]):
        raise ValueError("invalid category or range")
    return fields, rest


def shop(key):
    # No external catalog, purchases or timed offers in the local save.
    return {0: key, 1: b"", 2: 0, 3: 0, 4: 0, 5: 0}


def answer(method, fields):
    if method == 15864:
        return ({0: 0, 1: 0} if fields[0] == 1 else {0: 1}), []
    if method == 8702:
        return {0: 0, 1: b"", 2: b""}, []
    if method == 3613:
        return {0: 0, 1: b""}, []
    if method == 30841:
        # Reporting another user is unavailable in the single-player world.
        return {0: 1}, []
    if method == 2514:
        # The mail controller initializes from the notification, not the acknowledgement.
        rows = ({0: key, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0} for key in (10, 50))
        return {0: 0}, [(2560, {0: wire.objects(rows), 1: b""})]
    if method in (2501, 8456):
        return {0: 0, 1: b""}, []
    if method == 2002:
        return {0: 0, 1: wire.message(shop(fields[0]))}, []
    if method == 2005:
        return {0: 0, 1: wire.objects(shop(key) for key in fields[0])}, []
    raise ValueError("unknown city entry method")
