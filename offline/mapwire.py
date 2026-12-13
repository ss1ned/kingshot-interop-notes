"""Strict decoding for the local map, march and healing subset."""
from . import wire

READ = {5601, 5607, 5609, 5615, 5617}
COMMANDS = READ | {5701, 5702, 2351, 2352, 2353, 2354}


def fields(data, required, optional=(), blobs=(), nested=True):
    allowed = set(required) | set(optional)
    values, rest = wire.read_fields(data, allowed, blobs=blobs)
    if not set(required) <= values.keys() or (nested and rest):
        raise ValueError("missing or trailing map fields")
    if any(not 0 <= v <= 2147483647 for k, v in values.items() if k not in blobs):
        raise ValueError("invalid map integer")
    return values, rest


def rows(data, limit):
    while data:
        size = int.from_bytes(data[:4], "little")
        if not limit or not 2 <= size <= len(data)-4:
            raise ValueError("invalid row")
        yield data[4:4+size]
        data = data[4+size:]
        limit -= 1


def pairs(data):
    result = {}
    for row in rows(data, 3):
        item, _ = fields(row, (0, 1))
        if item[0] in result or not item[1]:
            raise ValueError("invalid or duplicate entry")
        result[item[0]] = item[1]
    return result


def point(data):
    xy, _ = fields(data, (0, 1))
    return xy[0], xy[1]


def read(method, data):
    if method == 2353:
        return {}, data
    required, optional, blobs = {
        5601: ((0, 1), (2, 3), (0,)),
        5607: ((0, 1), (), (0,)),
        5609: ((0,), (), ()),
        5615: ((0,), (1, 2, 3, 4), ()),
        5617: ((0, 1), (), (1,)),
        5701: ((0, 1, 2), (3,), (1, 2, 3)),
        5702: ((0,), (1,), ()),
        2351: ((0,), (1,), (0,)),
        2352: ((0,), (1,), (1,)),
        2354: ((0, 1), (), ()),
    }[method]
    a, rest = fields(data, required, optional, blobs, False)
    if method == 5601:
        boxes = []
        for row in rows(a[0], 8):
            rect, _ = fields(row, (0, 1, 2), blobs=(0, 1))
            boxes.append((point(rect[0]), point(rect[1]), rect[2]))
        a[0] = boxes
    elif method == 5607:
        a[0] = point(a[0])
    elif method in (5617, 5701):
        a[1] = point(a[1])
        if method == 5701:
            group, _ = fields(a[2], (1,), (0,), (0, 1))
            a[2] = (pairs(group.get(0, b"")), pairs(group[1]))
            a[3] = fields(a[3], (), (0,))[0].get(0) if 3 in a else None
    elif method == 2351:
        a[0] = pairs(a[0])
    return a, rest
