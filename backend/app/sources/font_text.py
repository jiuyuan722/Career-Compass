"""Restore public-page characters only when their TrueType glyph bytes match exactly.

Unmatched or ambiguous characters remain unchanged. No OCR or language guesses.
The optional reference font is supplied locally and is never distributed.
"""
import hashlib
import struct


def _glyphs(data):
    def u16(offset):
        return struct.unpack_from('>H', data, offset)[0]

    def u32(offset):
        return struct.unpack_from('>I', data, offset)[0]

    base = u32(12) if data[:4] == b'ttcf' else 0
    tables = {data[base + 12 + i * 16:base + 16 + i * 16].decode('ascii'): u32(base + 20 + i * 16)
              for i in range(u16(base + 4))}
    cmap = tables['cmap']
    characters = {}
    for index in range(u16(cmap + 2)):
        offset = cmap + u32(cmap + 8 + index * 8)
        fmt = u16(offset)
        if fmt == 4:
            segments = u16(offset + 6) // 2
            for segment in range(segments):
                end = u16(offset + 14 + segment * 2)
                start = u16(offset + 16 + segments * 2 + segment * 2)
                delta = u16(offset + 16 + segments * 4 + segment * 2)
                position = offset + 16 + segments * 6 + segment * 2
                distance = u16(position)
                for cp in range(start, end + 1):
                    if cp == 0xFFFF:
                        continue
                    gid = u16(position + distance + 2 * (cp - start)) if distance else (cp + delta) % 65536
                    if distance and gid:
                        gid = (gid + delta) % 65536
                    if gid:
                        characters[cp] = gid
        elif fmt == 12:
            for group in range(u32(offset + 12)):
                start, end, first = struct.unpack_from('>III', data, offset + 16 + group * 12)
                if end - start > 0x110000:
                    raise ValueError('invalid font character range')
                characters.update({cp: first + cp - start for cp in range(start, end + 1)})
    long_locations = u16(tables['head'] + 50) == 1
    result = {}
    for cp, gid in characters.items():
        if long_locations:
            start, end = u32(tables['loca'] + gid * 4), u32(tables['loca'] + (gid + 1) * 4)
        else:
            start, end = u16(tables['loca'] + gid * 2) * 2, u16(tables['loca'] + (gid + 1) * 2) * 2
        glyph = data[tables['glyf'] + start:tables['glyf'] + end].rstrip(b'\0')
        if glyph:
            result[cp] = hashlib.sha256(glyph).digest()
    return result


def reference_index(reference):
    index = {}
    for cp, fingerprint in _glyphs(reference).items():
        if not 0xE000 <= cp <= 0xF8FF:
            index.setdefault(fingerprint, set()).add(cp)
    return index


def character_map(source, reference):
    return map_from_index(source, reference_index(reference))


def map_from_index(source, index):
    result = {}
    for cp, fingerprint in _glyphs(source).items():
        candidates = index.get(fingerprint, set())
        if 0xE000 <= cp <= 0xF8FF and len(candidates) == 1:
            result[cp] = next(iter(candidates))
    return result
