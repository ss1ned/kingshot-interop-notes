"""Read-only services requested as the local city controllers start."""
from . import wire

READ = {2002, 2005, 2501, 2514, 8456}


def decode(method, data):
    if method in (2514, 8456):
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
