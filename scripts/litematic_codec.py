#!/usr/bin/env python3
"""Small, dependency-free NBT / Litematica v7 codec used by this project.

The layout mirrors Litematica 0.30.x (Minecraft 26.4.1) and MaLiLib 0.31.x:

root
  MinecraftDataVersion: int   (5141 for Minecraft 26.4.1)
  Version: int                (7)
  SubVersion: int             (1)
  Metadata: compound
  Regions: compound
    <region name>: compound
      BlockStatePalette: list<compound>
      BlockStates: long[]
      TileEntities: list<compound>
      Entities: list<compound>
      PendingBlockTicks: list<compound>
      PendingFluidTicks: list<compound>
      Position: {x, y, z}
      Size: {x, y, z}

The bit stream is Litematica's own LSB-first "BitArray", not the vanilla
1.16+ packed block-state layout.  Bit width is max(2, ceil(log2(palette))).
"""

from __future__ import annotations

import gzip
import io
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping


TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12

MC_VERSION = "26.4.1"
MC_DATA_VERSION = 5141  # world_version in the 26.4.1 client jar's version.json
SCHEMATIC_VERSION = 7
SCHEMATIC_SUB_VERSION = 1


@dataclass
class Tag:
    kind: int
    value: Any


def TByte(v: int) -> Tag:
    return Tag(TAG_BYTE, int(v))


def TShort(v: int) -> Tag:
    return Tag(TAG_SHORT, int(v))


def TInt(v: int) -> Tag:
    return Tag(TAG_INT, int(v))


def TLong(v: int) -> Tag:
    return Tag(TAG_LONG, int(v))


def TFloat(v: float) -> Tag:
    return Tag(TAG_FLOAT, float(v))


def TDouble(v: float) -> Tag:
    return Tag(TAG_DOUBLE, float(v))


def TByteArray(values: Iterable[int]) -> Tag:
    return Tag(TAG_BYTE_ARRAY, bytes((int(v) & 0xFF) for v in values))


def TString(v: str) -> Tag:
    return Tag(TAG_STRING, str(v))


def TList(elem_kind: int, values: Iterable[Tag] = ()) -> Tag:
    return Tag(TAG_LIST, (elem_kind, list(values)))


def TCompound(mapping: Mapping[str, Tag] | None = None, **kwargs: Tag) -> Tag:
    d: dict[str, Tag] = {}
    if mapping:
        d.update(mapping)
    d.update(kwargs)
    return Tag(TAG_COMPOUND, d)


def TIntArray(values: Iterable[int]) -> Tag:
    return Tag(TAG_INT_ARRAY, [int(v) for v in values])


def TLongArray(values: Iterable[int]) -> Tag:
    return Tag(TAG_LONG_ARRAY, [int(v) for v in values])


def TLongList(values: Iterable[int]) -> Tag:
    """A TAG_List of TAG_Long (used only if a caller needs it)."""
    return TList(TAG_LONG, [TLong(v) for v in values])


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------


def _encode_modified_utf8(text: str) -> bytes:
    """Java DataOutput.writeUTF's modified UTF-8."""
    out = bytearray()
    for ch in text:
        cp = ord(ch)
        # Java's writeUTF handles UTF-16 code units (a supplementary character
        # therefore becomes two 3-byte surrogate code units).
        units = [cp] if cp <= 0xFFFF else [
            0xD800 + ((cp - 0x10000) >> 10),
            0xDC00 + ((cp - 0x10000) & 0x3FF),
        ]
        for c in units:
            if 0x0001 <= c <= 0x007F:
                out.append(c)
            elif c <= 0x07FF:
                out.extend((0xC0 | ((c >> 6) & 0x1F), 0x80 | (c & 0x3F)))
            else:
                out.extend((
                    0xE0 | ((c >> 12) & 0x0F),
                    0x80 | ((c >> 6) & 0x3F),
                    0x80 | (c & 0x3F),
                ))
    return bytes(out)


class _Writer:
    def __init__(self) -> None:
        self.buf = io.BytesIO()

    def raw(self, data: bytes) -> None:
        self.buf.write(data)

    def fmt(self, fmt: str, *values: Any) -> None:
        self.buf.write(struct.pack(fmt, *values))

    def wutf(self, text: str) -> None:
        b = _encode_modified_utf8(text)
        if len(b) > 0xFFFF:
            raise ValueError("NBT string is too long for a 16-bit length")
        self.fmt(">H", len(b))
        self.raw(b)

    def payload(self, tag: Tag) -> None:
        k, v = tag.kind, tag.value
        if k == TAG_BYTE:
            self.fmt(">b", _signed(v, 8))
        elif k == TAG_SHORT:
            self.fmt(">h", _signed(v, 16))
        elif k == TAG_INT:
            self.fmt(">i", _signed(v, 32))
        elif k == TAG_LONG:
            self.fmt(">q", _signed(v, 64))
        elif k == TAG_FLOAT:
            self.fmt(">f", float(v))
        elif k == TAG_DOUBLE:
            self.fmt(">d", float(v))
        elif k == TAG_BYTE_ARRAY:
            self.fmt(">i", len(v))
            self.raw(bytes(v))
        elif k == TAG_STRING:
            self.wutf(v)
        elif k == TAG_LIST:
            elem_kind, items = v
            self.fmt(">bi", _signed(elem_kind, 8), len(items))
            for item in items:
                if item.kind != elem_kind:
                    raise ValueError("mixed NBT list element types")
                self.payload(item)
        elif k == TAG_COMPOUND:
            for name, child in v.items():
                self.fmt(">b", _signed(child.kind, 8))
                self.wutf(name)
                self.payload(child)
            self.fmt(">b", 0)
        elif k == TAG_INT_ARRAY:
            self.fmt(">i", len(v))
            for number in v:
                self.fmt(">i", _signed(number, 32))
        elif k == TAG_LONG_ARRAY:
            self.fmt(">i", len(v))
            for number in v:
                self.fmt(">Q", int(number) & 0xFFFFFFFFFFFFFFFF)
        else:
            raise ValueError(f"unsupported NBT tag kind {k}")

    def root(self, root: Tag, root_name: str = "") -> bytes:
        if root.kind != TAG_COMPOUND:
            raise ValueError("NBT root must be a compound")
        self.fmt(">b", TAG_COMPOUND)
        self.wutf(root_name)
        self.payload(root)
        return self.buf.getvalue()


def _signed(value: int, bits: int) -> int:
    value = int(value)
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1))
    if not (lo <= value < hi):
        # Wrap, matching how NBT stores bit patterns.
        value = ((value - lo) % (1 << bits)) + lo
    return value


def dumps_nbt(root: Tag, root_name: str = "") -> bytes:
    return _Writer().root(root, root_name)


def write_litematic(path: str | Path, root: Tag) -> None:
    raw = dumps_nbt(root)
    Path(path).write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))


# ---------------------------------------------------------------------------
# Decoding (kept independent from the builder so the artifact can be audited)
# ---------------------------------------------------------------------------


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.p = 0

    def raw(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.data):
            raise ValueError("truncated NBT")
        out = self.data[self.p:self.p + n]
        self.p += n
        return out

    def un(self, fmt: str) -> Any:
        size = struct.calcsize(fmt)
        vals = struct.unpack(fmt, self.raw(size))
        return vals[0] if len(vals) == 1 else vals

    def rutf(self) -> str:
        n = self.un(">H")
        return self.raw(n).decode("utf-8")

    def payload(self, k: int) -> Tag:
        if k == TAG_BYTE:
            return Tag(k, self.un(">b"))
        if k == TAG_SHORT:
            return Tag(k, self.un(">h"))
        if k == TAG_INT:
            return Tag(k, self.un(">i"))
        if k == TAG_LONG:
            return Tag(k, self.un(">q"))
        if k == TAG_FLOAT:
            return Tag(k, self.un(">f"))
        if k == TAG_DOUBLE:
            return Tag(k, self.un(">d"))
        if k == TAG_BYTE_ARRAY:
            return Tag(k, self.raw(self.un(">i")))
        if k == TAG_STRING:
            return Tag(k, self.rutf())
        if k == TAG_LIST:
            elem_kind = self.un(">b")
            n = self.un(">i")
            if n < 0:
                raise ValueError("negative NBT list size")
            if elem_kind == TAG_END and n:
                raise ValueError("non-empty TAG_End list")
            return Tag(k, (elem_kind, [self.payload(elem_kind) for _ in range(n)]))
        if k == TAG_COMPOUND:
            d: dict[str, Tag] = {}
            while True:
                child_kind = self.un(">b")
                if child_kind == TAG_END:
                    break
                name = self.rutf()
                d[name] = self.payload(child_kind)
            return Tag(k, d)
        if k == TAG_INT_ARRAY:
            n = self.un(">i")
            if n < 0:
                raise ValueError("negative NBT int array size")
            return Tag(k, [self.un(">i") for _ in range(n)])
        if k == TAG_LONG_ARRAY:
            n = self.un(">i")
            if n < 0:
                raise ValueError("negative NBT long array size")
            return Tag(k, [self.un(">Q") for _ in range(n)])
        raise ValueError(f"unknown NBT tag kind {k}")

    def root(self) -> tuple[str, Tag]:
        k = self.un(">b")
        if k != TAG_COMPOUND:
            raise ValueError("root tag is not a compound")
        name = self.rutf()
        tag = self.payload(k)
        if self.p != len(self.data):
            raise ValueError(f"{len(self.data) - self.p} trailing bytes after NBT root")
        return name, tag


def loads_nbt(raw: bytes) -> tuple[str, Tag]:
    name, tag = _Reader(raw).root()
    return name, tag


def read_litematic(path: str | Path) -> tuple[str, Tag, bytes]:
    compressed = Path(path).read_bytes()
    raw = gzip.decompress(compressed)
    name, root = loads_nbt(raw)
    return name, root, raw


def cget(tag: Tag, name: str) -> Tag:
    if tag.kind != TAG_COMPOUND or name not in tag.value:
        raise KeyError(name)
    return tag.value[name]


# ---------------------------------------------------------------------------
# Litematica-specific packing helpers
# ---------------------------------------------------------------------------


def state(name: str, **props: Any) -> tuple[str, tuple[tuple[str, str], ...]]:
    """A palette state: base block id plus explicit block-state properties."""
    norm: list[tuple[str, str]] = []
    for k, v in normalized_props(props).items():
        norm.append((k, v))
    return (name, tuple(sorted(norm)))


def normalized_props(props: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in props.items():
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        else:
            out[k] = str(v)
    return out


def blockstate_tag(name: str, props: Mapping[str, str] | Iterable[tuple[str, str]]) -> Tag:
    d: dict[str, Tag] = {"Name": TString(name)}
    props_d = dict(props)
    if props_d:
        d["Properties"] = TCompound({k: TString(str(v)) for k, v in props_d.items()})
    return TCompound(d)


def palette_for(blocks: Mapping[tuple[int, int, int], Any]) -> list[tuple[str, tuple[tuple[str, str], ...]]]:
    """Stable palette, with air at id 0 like Litematica's own containers."""
    counts: dict[Any, int] = {}
    for s in blocks.values():
        counts[s] = counts.get(s, 0) + 1
    # Most frequent first after air makes the file a little smaller/cleaner.
    return [("minecraft:air", ())] + sorted(
        (s for s in counts if s != ("minecraft:air", ())),
        key=lambda s: (-counts[s], s[0], s[1]),
    )


def bit_width_for_palette(palette_size: int) -> int:
    if palette_size <= 1:
        return 2
    return max(2, (palette_size - 1).bit_length())


def pack_long_array(indices: Iterable[int], bits: int) -> list[int]:
    """Pack values exactly like fi.dy.masa.litematica.schematic.container.LitematicaBitArray.

    Entry i occupies bits [i*bits, (i+1)*bits) of one huge little-endian bit
    string; every 64 bits of that string become one (unsigned) long.
    """
    vals = list(indices)
    total_bits = len(vals) * bits
    words = max(1, (total_bits + 63) // 64) if vals else 0
    big = 0
    for i, val in enumerate(vals):
        if val < 0 or val >= (1 << bits):
            raise ValueError(f"palette index {val} does not fit in {bits} bits")
        big |= (val & ((1 << bits) - 1)) << (i * bits)
    return [(big >> (64 * w)) & 0xFFFFFFFFFFFFFFFF for w in range(words)]


def unpack_long_array(words: Iterable[int], count: int, bits: int) -> list[int]:
    vals: list[int] = []
    mask = (1 << bits) - 1
    for i in range(count):
        bit = i * bits
        wi, off = divmod(bit, 64)
        lo = (words[wi] >> off) if wi < len(words) else 0
        if off + bits > 64:
            hi = words[wi + 1] if wi + 1 < len(words) else 0
            lo |= hi << (64 - off)
        vals.append(lo & mask)
    return vals


def encode_long_array(words: Iterable[int]) -> Tag:
    return TLongArray([int(w) & 0xFFFFFFFFFFFFFFFF for w in words])


def build_litematic_tag(
    blocks: Mapping[tuple[int, int, int], Any],
    size: tuple[int, int, int],
    *,
    name: str,
    author: str,
    description: str,
    time_ms: int,
    region_name: str = "main",
    tile_entities: Iterable[Tag] | None = None,
    entities: Iterable[Tag] | None = None,
) -> tuple[Tag, dict[str, Any]]:
    """Create the complete root NBT tag for a single-region Litematica file."""
    sx, sy, sz = size
    palette = palette_for(blocks)
    state_to_id = {s: i for i, s in enumerate(palette)}
    volume = sx * sy * sz
    bits = bit_width_for_palette(len(palette))
    indices = [0] * volume
    non_air = 0
    for (x, y, z), s in blocks.items():
        if not (0 <= x < sx and 0 <= y < sy and 0 <= z < sz):
            raise ValueError(f"block outside region: {(x, y, z)}")
        if s == ("minecraft:air", ()):
            continue
        indices[(y * sz + z) * sx + x] = state_to_id[s]
        non_air += 1
    words = pack_long_array(indices, bits)
    palette_tags = [blockstate_tag(n, p) for n, p in palette]
    tile_tags = list(tile_entities or ())
    entity_tags = list(entities or ())
    for tag in tile_tags:
        if tag.kind != TAG_COMPOUND:
            raise ValueError("tile entities must be compound tags")
    for tag in entity_tags:
        if tag.kind != TAG_COMPOUND:
            raise ValueError("entities must be compound tags")
    region = TCompound({
        "BlockStatePalette": TList(TAG_COMPOUND, palette_tags),
        "BlockStates": encode_long_array(words),
        "TileEntities": TList(TAG_COMPOUND, tile_tags) if tile_tags else TList(TAG_END, []),
        "Entities": TList(TAG_COMPOUND, entity_tags) if entity_tags else TList(TAG_END, []),
        "PendingBlockTicks": TList(TAG_END, []),
        "PendingFluidTicks": TList(TAG_END, []),
        "Position": TCompound({"x": TInt(0), "y": TInt(0), "z": TInt(0)}),
        "Size": TCompound({"x": TInt(sx), "y": TInt(sy), "z": TInt(sz)}),
    })
    metadata = TCompound({
        "Name": TString(name),
        "Author": TString(author),
        "Description": TString(description),
        "RegionCount": TInt(1),
        "TotalVolume": TInt(volume),
        "TotalBlocks": TInt(non_air),
        "TimeCreated": TLong(time_ms),
        "TimeModified": TLong(time_ms),
        "EnclosingSize": TCompound({"x": TInt(sx), "y": TInt(sy), "z": TInt(sz)}),
    })
    root = TCompound({
        "MinecraftDataVersion": TInt(MC_DATA_VERSION),
        "Version": TInt(SCHEMATIC_VERSION),
        "SubVersion": TInt(SCHEMATIC_SUB_VERSION),
        "Metadata": metadata,
        "Regions": TCompound({region_name: region}),
    })
    info = {
        "size": size,
        "palette_size": len(palette),
        "bits": bits,
        "long_words": len(words),
        "volume": volume,
        "non_air": non_air,
        "palette": palette,
        "tile_entities": len(tile_tags),
        "entities": len(entity_tags),
    }
    return root, info
