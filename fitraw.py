"""Lossless FIT message representation for the uncompressed profile subset."""
from dataclasses import dataclass
from fitcheck import crc, read_fit


@dataclass(frozen=True)
class Definition:
    local: int
    number: int
    order: str
    fields: tuple
    developer: tuple
    wire: bytes


@dataclass(frozen=True)
class Message:
    definition: Definition
    values: tuple
    developer: bytes

    def raw(self, field):
        for spec, raw in zip(self.definition.fields, self.values):
            if spec[0] == field:
                return spec, raw
        return None

    def integer(self, field):
        item = self.raw(field)
        if item is None:
            return None
        (_, width, kind), raw = item
        base = kind & 31
        if {0: 1, 1: 1, 2: 1, 3: 2, 4: 2, 5: 4, 6: 4}.get(base) != width:
            raise ValueError('Unsupported scalar field encoding')
        signed = base in (1, 3, 5)
        value = int.from_bytes(raw, self.definition.order, signed=signed)
        return None if value == (1 << (width * 8 - int(signed))) - 1 else value

    def replace(self, updates):
        """updates maps field number to (width, base type, integer or None)."""
        d = self.definition
        fields = list(d.fields)
        values = list(self.values)
        for field, (width, kind, value) in updates.items():
            signed = (kind & 31) in (1, 3, 5)
            invalid = (1 << (width * 8 - int(signed))) - 1
            if value is not None and value == invalid:
                raise ValueError('Value collides with FIT invalid sentinel')
            raw = (invalid if value is None else value).to_bytes(width, d.order, signed=signed)
            spec = (field, width, kind)
            existing = next((i for i, f in enumerate(fields) if f[0] == field), None)
            if existing is None:
                fields.append(spec)
                values.append(raw)
            else:
                if fields[existing] != spec:
                    raise ValueError('Unexpected field definition')
                values[existing] = raw
        if len(fields) > 255:
            raise ValueError('Too many fields')
        header = bytes([0x40 | d.local | (0x20 if d.developer else 0), 0,
                        int(d.order == 'big')])
        wire = header + d.number.to_bytes(2, d.order) + bytes([len(fields)])
        wire += bytes(v for field in fields for v in field)
        if d.developer:
            wire += bytes([len(d.developer)]) + bytes(v for field in d.developer for v in field)
        return Message(Definition(d.local, d.number, d.order, tuple(fields),
                                  d.developer, wire), tuple(values), self.developer)


def decode(data):
    # Existing validator rejects truncated, compressed or invalid FIT files.
    read_fit(data)
    end = len(data) - 2
    pos = data[0]
    active = {}
    messages = []
    while pos < end:
        start = pos
        flag = data[pos]
        pos += 1
        local = flag & 15
        if flag & 64:
            order = 'big' if data[pos+1] else 'little'
            number = int.from_bytes(data[pos+2:pos+4], order)
            count = data[pos+4]
            pos += 5
            fields = tuple(tuple(data[i:i+3]) for i in range(pos, pos+count*3, 3))
            pos += count*3
            developer = ()
            if flag & 32:
                count = data[pos]
                pos += 1
                developer = tuple(tuple(data[i:i+3]) for i in range(pos, pos+count*3, 3))
                pos += count*3
            active[local] = Definition(local, number, order, fields, developer, data[start:pos])
        else:
            d = active[local]
            values = []
            for _, width, _ in d.fields:
                values.append(data[pos:pos+width])
                pos += width
            length = sum(width for _, width, _ in d.developer)
            messages.append(Message(d, tuple(values), data[pos:pos+length]))
            pos += length
    return data[:data[0]], messages


def encode(header, messages):
    active = {}
    payload = bytearray()
    for message in messages:
        d = message.definition
        if active.get(d.local) != d.wire:
            payload.extend(d.wire)
            active[d.local] = d.wire
        payload.append(d.local)
        payload.extend(b''.join(message.values))
        payload.extend(message.developer)
    result = bytearray(header)
    result[4:8] = len(payload).to_bytes(4, 'little')
    if len(result) == 14:
        result[12:14] = crc(result[:12]).to_bytes(2, 'little')
    result.extend(payload)
    result.extend(crc(result).to_bytes(2, 'little'))
    output = bytes(result)
    read_fit(output)
    return output
