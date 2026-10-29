import struct

from app.sources.font_text import character_map


def font(characters):
    """Tiny synthetic TrueType tables; no downloaded font is included in tests."""
    head = bytearray(54)
    struct.pack_into('>h', head, 50, 1)
    glyphs = [b'', b'outline-A', b'outline-B']
    offsets = [0]
    for glyph in glyphs:
        offsets.append(offsets[-1] + len(glyph))
    groups = b''.join(struct.pack('>III', cp, cp, gid) for cp, gid in characters.items())
    subtable = struct.pack('>HHIII', 12, 0, 16 + len(groups), 0, len(characters)) + groups
    cmap = struct.pack('>HHHHI', 0, 1, 3, 10, 12) + subtable
    tables = {'head': bytes(head), 'loca': struct.pack('>4I', *offsets), 'glyf': b''.join(glyphs), 'cmap': cmap}
    offset = 12 + 16 * len(tables)
    records, body = [], b''
    for name, data in tables.items():
        records.append(struct.pack('>4sIII', name.encode(), 0, offset, len(data)))
        body += data
        offset += len(data)
    return struct.pack('>IHHHH', 0x10000, len(tables), 0, 0, 0) + b''.join(records) + body


def test_only_identical_unambiguous_glyphs_restore_characters():
    reference = font({ord('作'): 1, ord('学'): 2})
    source = font({0xF2EE: 1, 0xE123: 2})
    assert character_map(source, reference) == {0xF2EE: ord('作'), 0xE123: ord('学')}
    ambiguous = font({ord('作'): 1, ord('做'): 1})
    assert character_map(source, ambiguous) == {}
