"""Small sproto subset for a localhost game-state service. No SDK transport."""
import struct


def pack(data):
    """Encode each group of eight bytes independently (no run combining)."""
    out = bytearray()
    data += bytes(-len(data) % 8)
    for offset in range(0, len(data), 8):
        block = data[offset:offset + 8]
        mask = sum(1 << i for i, value in enumerate(block) if value)
        out.append(mask)
        if mask == 255:
            out.append(0)
        out.extend(x for x in block if x)
    return bytes(out)


def unpack(data):
    result = bytearray()
    index = 0
    while index < len(data):
        mask = data[index]
        index += 1
        if mask == 255:
            if index == len(data):
                raise ValueError("missing run size")
            length = (data[index] + 1) * 8
            index += 1
            if index + length > len(data):
                raise ValueError("truncated run")
            result.extend(data[index:index + length])
            index += length
        else:
            if index + mask.bit_count() > len(data):
                raise ValueError("truncated block")
            for bit in range(8):
                if mask & (1 << bit):
                    result.append(data[index])
                    index += 1
                else:
                    result.append(0)
        if len(result) > 65536:
            raise ValueError("oversize")
    return bytes(result)


def blob(value):
    return struct.pack("<I", len(value)) + value


def objects(entries):
    return b"".join(blob(message(entry)) for entry in entries)


def message(fields):
    """Bytes are already encoded substructures, strings or arrays."""
    headers = []
    tail = bytearray()
    previous = -1
    for tag, value in sorted(fields.items()):
        gap = tag - previous - 1
        if gap:
            headers.append(gap * 2 - 1)
        previous = tag
        if isinstance(value, int) and 0 <= value < 32767:
            headers.append((value + 1) * 2)
        else:
            if isinstance(value, int):
                fmt = "<i" if -(1 << 31) <= value < (1 << 31) else "<q"
                value = struct.pack(fmt, value)
            headers.append(0)
            tail.extend(blob(value))
    return struct.pack("<H" + "H" * len(headers), len(headers), *headers) + tail


def read_fields(data, allowed, blobs=(), doubles=()):
    """Decode a narrow, explicitly typed set of fields including nested city data."""
    if len(data) < 2:
        raise ValueError("missing headers")
    count, = struct.unpack_from("<H", data)
    offset = 2 + 2 * count
    if count > 2 * len(allowed) or offset > len(data):
        raise ValueError("invalid header count")
    tag = -1
    fields = {}
    for i in range(count):
        word, = struct.unpack_from("<H", data, 2 + 2 * i)
        if word & 1:
            tag += (word + 1) // 2
            continue
        tag += 1
        if tag not in allowed:
            raise ValueError("unsupported field")
        if word:
            if tag in blobs or tag in doubles:
                raise ValueError("invalid inline value")
            fields[tag] = word // 2 - 1
        else:
            if offset + 4 > len(data):
                raise ValueError("missing integer size")
            size, = struct.unpack_from("<I", data, offset)
            offset += 4
            if offset + size > len(data):
                raise ValueError("truncated field")
            if tag in blobs:
                fields[tag] = data[offset:offset + size]
            elif tag in doubles and size == 8:
                fields[tag], = struct.unpack_from("<d", data, offset)
            elif tag not in doubles and size in (4, 8):
                fields[tag] = int.from_bytes(data[offset:offset + size], "little", signed=True)
            else:
                raise ValueError("bad numeric field")
            offset += size
    return fields, data[offset:]


def read_ints(data, allowed):
    return read_fields(data, allowed)


def read_save(data):
    outer, rest = read_fields(data, {0}, blobs={0})
    if not outer:
        raise ValueError("missing save")
    saved, tail = read_fields(outer[0], {0, 1}, blobs={1})
    if tail or set(saved) != {0, 1} or not 0 <= saved[0] <= 2147483647:
        raise ValueError("invalid save")
    entries = saved[1]
    needs = {}
    while entries:
        if len(entries) < 4 or len(needs) >= 2:
            raise ValueError("invalid resident list")
        size, = struct.unpack_from("<I", entries)
        if size > len(entries) - 4:
            raise ValueError("truncated resident")
        row, extra = read_fields(entries[4:4+size], range(6), doubles=range(1, 6))
        if extra or len(row) != 6 or row[0] in needs or row[0] <= 0:
            raise ValueError("invalid resident")
        values = tuple(row[i] for i in range(1, 6))
        if not all(0 <= v <= 100 for v in values):
            raise ValueError("invalid needs")
        needs[row[0]] = values
        entries = entries[4+size:]
    return {0: saved[0], 1: needs}, rest


def frame(header, body=None):
    raw = message(header)
    if body is not None:
        raw += message(body)
    payload = pack(raw)
    return struct.pack(">H", len(payload)) + payload


# Required non-negative integer fields in the supported city commands.
CITY_FIELDS = {2703: 3, 2704: 2, 2707: 2, 2712: 1, 2807: 1, 2809: 1, 2811: 1, 2817: 1, 8001: 2}


CITY_FIELDS.update({1811: 2, 1812: 1, 1813: 1, 1816: 2, 1817: 2,
                    2255: 1, 4401: 1, 4501: 1, 3901: 1, 3902: 1, 4052: 2, 4101: 2, 4102: 1, 4103: 1})


def read_ids(data, limit, with_time=False):
    fields, rest = read_fields(data, {0, 1} if with_time else {0}, blobs={0})
    if with_time and not 0 <= fields.get(1, -1) <= 0x7fffffff:
        raise ValueError("missing shift timestamp")
    ids = fields.get(0, b"")
    if not ids or ids[0] not in (4, 8):
        raise ValueError("missing array IDs")
    width = ids[0]
    if (len(ids)-1) % width or not 1 <= (len(ids)-1)//width <= limit:
        raise ValueError("bad array IDs")
    fields[0] = tuple(int.from_bytes(ids[i:i+width], "little", signed=True)
                      for i in range(1, len(ids), width))
    return fields, rest


def request(payload):
    header, rest = read_ints(unpack(payload), {0, 1})
    if set(header) != {0, 1} or header[1] < 0:
        raise ValueError("request requires type and session")
    method = header[0]
    fields = {}
    from . import mapwire, community, entry
    if method in entry.READ or method in entry.WRITE:
        fields, rest = entry.decode(method, rest)
    elif method in community.FORMATS:
        fields, rest = community.decode(method, rest)
    elif method in mapwire.COMMANDS:
        fields, rest = mapwire.read(method, rest)
    elif method in (2001, 4701):
        from .recruitment import decode
        fields, rest = decode(method, rest)
    elif method == 2702:
        fields, rest = read_ints(rest, {0, 1, 2})
        if 0 not in fields or fields.get(1, 0) not in (0, 1) or fields.get(2, 0) < 0:
            raise ValueError("invalid upgrade")
    elif method in (2252, 4405):
        fields, rest = read_ids(rest, 3 if method == 2252 else 6)
    elif method == 2808:
        fields, rest = read_ids(rest, 16, with_time=True)
    elif method in (2711, 2818):
        fields, rest = read_fields(rest, {0}, blobs={0})
        batch = fields.get(0, b"")
        assignments = {}
        while batch:
            if len(batch) < 4 or len(assignments) >= 16:
                raise ValueError("invalid job list")
            size, = struct.unpack_from("<I", batch)
            if size > len(batch) - 4:
                raise ValueError("truncated job")
            job, tail = read_ints(batch[4:4+size], {0, 1})
            if tail or len(job) != 2 or job[0] in assignments or not 0 < job[0] <= 2147483647:
                raise ValueError("invalid map key")
            # A Lua boolean in an integer(0) field encodes as zero in this client.
            if method == 2711 and job[1] not in (0, 1):
                raise ValueError("invalid bed flag")
            if method == 2818 and not 0 < job[1] <= 2147483647:
                raise ValueError("invalid workplace")
            assignments[job[0]] = job[1]
            batch = batch[4+size:]
        if not assignments:
            raise ValueError("empty job list")
        fields = {0: assignments}
    elif method in (2801, 2251):
        keys = {0, 2, 3} if method == 2801 else {0, 1, 2}
        fields, rest = read_ints(rest, keys)
        if method == 2251:
            fields.setdefault(2, 0)
        if fields.keys() != keys or any(not 0 <= v <= 2147483647 for v in fields.values()):
            raise ValueError("invalid training or employment request")
    elif method == 3001:
        fields, rest = read_save(rest)
    elif method in CITY_FIELDS:
        keys = set(range(CITY_FIELDS[method]))
        fields, rest = read_ints(rest, keys)
        if fields.keys() != keys or any(not 0 <= v <= 2147483647 for v in fields.values()):
            raise ValueError("invalid city fields")
    elif method not in (21, 22, 1951, 2813):
        raise ValueError("unsupported request")
    if len(rest) >= 8 or any(rest):
        raise ValueError("unexpected request data")
    return method, header[1], fields
