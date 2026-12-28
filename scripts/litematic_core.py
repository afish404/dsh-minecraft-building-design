#!/usr/bin/env python3
"""Shared, read-mostly Litematica helpers for the building-design plugin.

This module is deliberately independent of any one building project.  It
decodes every region, converts local region coordinates to schematic-world
coordinates, and reports factual measurements.  It does not guess that a
schematic is a house or apply building-specific rules.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import math
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from litematic_codec import (
    TAG_BYTE, TAG_BYTE_ARRAY, TAG_COMPOUND, TAG_DOUBLE, TAG_END, TAG_FLOAT,
    TAG_INT, TAG_INT_ARRAY, TAG_LIST, TAG_LONG, TAG_LONG_ARRAY, TAG_SHORT,
    TAG_STRING, TByte, TCompound, TDouble, TFloat, TInt, TList, TLong,
    TShort, TString, Tag, build_litematic_tag, write_litematic,
    blockstate_tag, dumps_nbt, loads_nbt,
)

AIR_IDS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}
SUPPORTED_FORMAT_VERSIONS = {5, 6, 7}
MAX_REGION_CELLS = int(os.environ.get("MC_DESIGN_MAX_REGION_CELLS", "25000000"))


class LitematicError(ValueError):
    """A schematic could not be decoded safely or is not a Litematica file."""


def is_air(block_id: str) -> bool:
    return block_id in AIR_IDS


def state_label(name: str, props: Mapping[str, str] | tuple[tuple[str, str], ...] | None = None) -> str:
    mapping = dict(props or ())
    if not mapping:
        return name
    return name + "[" + ",".join(f"{k}={mapping[k]}" for k in sorted(mapping)) + "]"


def _tag_to_python(tag: Tag) -> Any:
    """Lossless-enough JSON projection for report fields and NBT extras."""
    k, v = tag.kind, tag.value
    if k == TAG_COMPOUND:
        return {name: _tag_to_python(child) for name, child in v.items()}
    if k == TAG_LIST:
        return [_tag_to_python(child) for child in v[1]]
    if k in (TAG_BYTE_ARRAY,):
        return {"base64": base64.b64encode(v).decode("ascii"), "length": len(v)}
    if k in (TAG_INT_ARRAY, TAG_LONG_ARRAY):
        return list(v)
    return v


def _compound(tag: Tag, key: str) -> Tag:
    if tag.kind != TAG_COMPOUND or key not in tag.value:
        raise LitematicError(f"missing compound field {key!r}")
    child = tag.value[key]
    if child.kind != TAG_COMPOUND:
        raise LitematicError(f"field {key!r} is not a compound")
    return child


def _int(tag: Tag, key: str, default: int | None = None, *, required: bool = False) -> int | None:
    if tag.kind != TAG_COMPOUND or key not in tag.value:
        if required:
            raise LitematicError(f"missing integer field {key!r}")
        return default
    value = tag.value[key].value
    if isinstance(value, bool) or not isinstance(value, int):
        raise LitematicError(f"field {key!r} is not an integer")
    return int(value)


def _string(tag: Tag, key: str, default: str | None = None) -> str | None:
    if tag.kind != TAG_COMPOUND or key not in tag.value:
        return default
    value = tag.value[key].value
    if not isinstance(value, str):
        raise LitematicError(f"field {key!r} is not a string")
    return value


def _vec(tag: Tag, key: str, *, default: tuple[int, int, int] | None = None) -> tuple[int, int, int]:
    if key not in tag.value:
        if default is not None:
            return default
        raise LitematicError(f"missing vector field {key!r}")
    child = tag.value[key]
    if child.kind != TAG_COMPOUND:
        raise LitematicError(f"field {key!r} is not a compound vector")
    out = []
    for axis in ("x", "y", "z"):
        value = _int(child, axis, required=True)
        out.append(value)
    return tuple(out)  # type: ignore[return-value]


def _read_metadata(root: Tag) -> dict[str, Any]:
    if "Metadata" not in root.value or root.value["Metadata"].kind != TAG_COMPOUND:
        return {}
    meta = root.value["Metadata"]
    result: dict[str, Any] = {}
    for key in ("Name", "Author", "Description"):
        if key in meta.value and meta.value[key].kind == TAG_STRING:
            result[key.lower()] = meta.value[key].value
    for key, output_key in (("RegionCount", "region_count"), ("TotalVolume", "total_volume"),
                            ("TotalBlocks", "total_blocks")):
        if key in meta.value:
            result[output_key] = _tag_to_python(meta.value[key])
    for key, output_key in (("TimeCreated", "time_created"), ("TimeModified", "time_modified")):
        if key in meta.value:
            result[output_key] = _tag_to_python(meta.value[key])
    if "EnclosingSize" in meta.value and meta.value["EnclosingSize"].kind == TAG_COMPOUND:
        enc = meta.value["EnclosingSize"]
        result["enclosing_size"] = {
            axis: _int(enc, axis, default=0) for axis in ("x", "y", "z")
        }
    return result


def load_document(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Decode a Litematica file.

    Supported region layout is the modern Litematica layout (Version 5-7
    schemas): Regions -> BlockStatePalette / BlockStates / Size / Position.
    Unknown versions are decoded when their layout matches, and flagged in
    ``format_supported``; the validator treats that flag as an error.
    """
    p = Path(path).expanduser()
    if not p.is_file():
        raise LitematicError(f"schematic not found: {p}")
    p = p.resolve()
    compressed = p.read_bytes()
    try:
        raw = gzip.decompress(compressed)
    except Exception as exc:
        raise LitematicError(f"not a gzip-compressed Litematica file: {exc}") from exc
    try:
        root_name, root = loads_nbt(raw)
    except Exception as exc:
        raise LitematicError(f"invalid NBT: {exc}") from exc
    if root.kind != TAG_COMPOUND:
        raise LitematicError("NBT root is not a compound")
    version = _int(root, "Version", default=None)
    sub_version = _int(root, "SubVersion", default=None)
    data_version = _int(root, "MinecraftDataVersion", default=None)
    if version is None:
        raise LitematicError("not a Litematica schematic: missing Version")
    if "Regions" not in root.value or root.value["Regions"].kind != TAG_COMPOUND:
        raise LitematicError("not a Litematica schematic: missing Regions compound")
    regions_tag = root.value["Regions"]
    if not regions_tag.value:
        raise LitematicError("schematic has no regions")

    regions: list[dict[str, Any]] = []
    world_blocks: dict[tuple[int, int, int], tuple[str, tuple[tuple[str, str], ...]]] = {}
    issues: list[str] = []
    overlap_positions = 0

    for region_name, region in regions_tag.value.items():
        if region.kind != TAG_COMPOUND:
            raise LitematicError(f"region {region_name!r} is not a compound")
        size = _vec(region, "Size")
        position = _vec(region, "Position", default=(0, 0, 0))
        sx, sy, sz = size
        if sx <= 0 or sy <= 0 or sz <= 0:
            raise LitematicError(f"region {region_name!r} has a non-positive size {size}")
        volume = sx * sy * sz
        if volume > MAX_REGION_CELLS:
            raise LitematicError(
                f"region {region_name!r} has {volume:,} cells, above the safe decode limit "
                f"of {MAX_REGION_CELLS:,}; raise MC_DESIGN_MAX_REGION_CELLS only if you have the RAM"
            )
        if "BlockStatePalette" not in region.value or "BlockStates" not in region.value:
            raise LitematicError(f"region {region_name!r} lacks BlockStatePalette/BlockStates")
        palette_tag = region.value["BlockStatePalette"]
        if palette_tag.kind != TAG_LIST:
            raise LitematicError(f"region {region_name!r}: BlockStatePalette is not a list")
        palette: list[tuple[str, tuple[tuple[str, str], ...]]] = []
        for i, item in enumerate(palette_tag.value[1]):
            if item.kind != TAG_COMPOUND:
                raise LitematicError(f"region {region_name!r}: palette[{i}] is not a compound")
            name_tag = item.value.get("Name")
            if name_tag is None or name_tag.kind != TAG_STRING:
                raise LitematicError(f"region {region_name!r}: palette[{i}] lacks Name")
            props: list[tuple[str, str]] = []
            if "Properties" in item.value:
                pt = item.value["Properties"]
                if pt.kind != TAG_COMPOUND:
                    raise LitematicError(f"region {region_name!r}: palette[{i}].Properties is not a compound")
                for k, v in pt.value.items():
                    if v.kind != TAG_STRING:
                        raise LitematicError(
                            f"region {region_name!r}: palette[{i}] property {k!r} is not a string")
                    props.append((str(k), str(v.value)))
            palette.append((name_tag.value, tuple(sorted(props))))
        if not palette:
            raise LitematicError(f"region {region_name!r} has an empty palette")
        bs_tag = region.value["BlockStates"]
        if bs_tag.kind != TAG_LONG_ARRAY:
            raise LitematicError(f"region {region_name!r}: BlockStates is not a long array")
        words = [int(w) & 0xFFFFFFFFFFFFFFFF for w in bs_tag.value]
        bits = max(2, (len(palette) - 1).bit_length())
        expected_words = (volume * bits + 63) // 64
        if len(words) != expected_words:
            raise LitematicError(
                f"region {region_name!r}: BlockStates has {len(words)} longs, "
                f"expected {expected_words} for {volume} cells at {bits} bits")
        if len(set(palette)) != len(palette):
            issues.append(f"region {region_name!r}: palette contains duplicate states")
        if palette[0][0] != "minecraft:air":
            issues.append(f"region {region_name!r}: palette[0] is {palette[0][0]}, not minecraft:air")

        blocks: dict[tuple[int, int, int], tuple[str, tuple[tuple[str, str], ...]]] = {}
        mask = (1 << bits) - 1
        bad_indices = 0
        for i in range(volume):
            bit = i * bits
            wi, off = divmod(bit, 64)
            value = (words[wi] >> off) if wi < len(words) else 0
            if off + bits > 64 and wi + 1 < len(words):
                value |= words[wi + 1] << (64 - off)
            idx = value & mask
            if idx >= len(palette):
                bad_indices += 1
                continue
            name, props = palette[idx]
            if is_air(name):
                continue
            y, rem = divmod(i, sx * sz)
            z, x = divmod(rem, sx)
            blocks[(x, y, z)] = (name, props)
        if bad_indices:
            raise LitematicError(f"region {region_name!r}: {bad_indices} palette indices are out of range")
        for local, state in blocks.items():
            world = (local[0] + position[0], local[1] + position[1], local[2] + position[2])
            if world in world_blocks:
                overlap_positions += 1
            world_blocks[world] = state

        tile_entities: list[dict[str, Any]] = []
        if "TileEntities" in region.value:
            tt = region.value["TileEntities"]
            if tt.kind == TAG_LIST:
                tile_entities = [_tag_to_python(x) for x in tt.value[1]]
            else:
                issues.append(f"region {region_name!r}: TileEntities is not a list")
        entity_entries = 0
        if "Entities" in region.value:
            et = region.value["Entities"]
            if et.kind == TAG_LIST:
                entity_entries = len(et.value[1])
            else:
                issues.append(f"region {region_name!r}: Entities is not a list")
        pending_bt = 0
        if "PendingBlockTicks" in region.value:
            pt = region.value["PendingBlockTicks"]
            if pt.kind == TAG_LIST:
                pending_bt = len(pt.value[1])
        pending_ft = 0
        if "PendingFluidTicks" in region.value:
            ft = region.value["PendingFluidTicks"]
            if ft.kind == TAG_LIST:
                pending_ft = len(ft.value[1])

        regions.append({
            "name": region_name,
            "position": {"x": position[0], "y": position[1], "z": position[2]},
            "size": {"x": sx, "y": sy, "z": sz},
            "volume": volume,
            "block_count": len(blocks),
            "palette": [
                {"name": name, "properties": dict(props)} for name, props in palette
            ],
            "palette_states": len(palette),
            "bits_per_entry": bits,
            "packed_longs": len(words),
            "bad_indices": bad_indices,
            "blocks": blocks,
            "tile_entities": tile_entities,
            "entity_entries": entity_entries,
            "pending_block_ticks": pending_bt,
            "pending_fluid_ticks": pending_ft,
        })

    if overlap_positions:
        issues.append(f"{overlap_positions} occupied cells are covered by more than one region")

    all_keys = list(world_blocks.keys())
    if all_keys:
        occupied_bounds = {
            "min": {"x": min(k[0] for k in all_keys), "y": min(k[1] for k in all_keys),
                    "z": min(k[2] for k in all_keys)},
            "max": {"x": max(k[0] for k in all_keys), "y": max(k[1] for k in all_keys),
                    "z": max(k[2] for k in all_keys)},
        }
        occupied_size = {
            "x": occupied_bounds["max"]["x"] - occupied_bounds["min"]["x"] + 1,
            "y": occupied_bounds["max"]["y"] - occupied_bounds["min"]["y"] + 1,
            "z": occupied_bounds["max"]["z"] - occupied_bounds["min"]["z"] + 1,
        }
    else:
        occupied_bounds = None
        occupied_size = None

    region_min_x = min(r["position"]["x"] for r in regions)
    region_min_y = min(r["position"]["y"] for r in regions)
    region_min_z = min(r["position"]["z"] for r in regions)
    region_max_x = max(r["position"]["x"] + r["size"]["x"] - 1 for r in regions)
    region_max_y = max(r["position"]["y"] + r["size"]["y"] - 1 for r in regions)
    region_max_z = max(r["position"]["z"] + r["size"]["z"] - 1 for r in regions)
    total_volume = sum(r["volume"] for r in regions)
    non_air = len(world_blocks)
    tile_entities = [te for r in regions for te in r["tile_entities"]]
    entity_entries = sum(r["entity_entries"] for r in regions)
    pending_ticks = sum(r["pending_block_ticks"] + r["pending_fluid_ticks"] for r in regions)

    return {
        "path": str(p),
        "file_bytes": len(compressed),
        "nbt_uncompressed_bytes": len(raw),
        "sha256": hashlib.sha256(compressed).hexdigest(),
        "nbt_root_name": root_name,
        "format": {
            "version": version,
            "sub_version": sub_version,
            "minecraft_data_version": data_version,
            "supported": version in SUPPORTED_FORMAT_VERSIONS,
        },
        "format_supported": version in SUPPORTED_FORMAT_VERSIONS,
        "metadata": _read_metadata(root),
        "regions": regions,
        "region_count": len(regions),
        "region_bounds": {
            "min": {"x": region_min_x, "y": region_min_y, "z": region_min_z},
            "max": {"x": region_max_x, "y": region_max_y, "z": region_max_z},
        },
        "occupied_bounds": occupied_bounds,
        "occupied_size": occupied_size,
        "total_volume": total_volume,
        "non_air_blocks": non_air,
        "tile_entities": tile_entities,
        "entity_entries": entity_entries,
        "pending_ticks": pending_ticks,
        "overlap_positions": overlap_positions,
        "issues": issues,
        "blocks": world_blocks,
    }


def summarize_document(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Bounded factual summary.  Source remains the found path; nothing is changed."""
    blocks = doc["blocks"]
    id_counts = Counter(name for name, _props in blocks.values())
    state_counts = Counter((name, props) for name, props in blocks.values())
    layer_counts = Counter(y for (_x, y, _z) in blocks)
    regions_summary = []
    for region in doc["regions"]:
        regions_summary.append({
            "name": region["name"],
            "position": region["position"],
            "size": region["size"],
            "volume": region["volume"],
            "non_air_blocks": region["block_count"],
            "palette_states": region["palette_states"],
            "bits_per_entry": region["bits_per_entry"],
            "packed_longs": region["packed_longs"],
            "tile_entity_entries": len(region["tile_entities"]),
            "entity_entries": region["entity_entries"],
        })
    file_size = doc["file_bytes"]
    return {
        "file": doc["path"],
        "file_bytes": file_size,
        "sha256": doc["sha256"],
        "nbt_root_name": doc["nbt_root_name"],
        "format": doc["format"],
        "metadata": doc["metadata"],
        "region_count": doc["region_count"],
        "regions": regions_summary,
        "region_bounds": doc["region_bounds"],
        "occupied_bounds": doc["occupied_bounds"],
        "occupied_size": doc["occupied_size"],
        "total_volume": doc["total_volume"],
        "non_air_blocks": doc["non_air_blocks"],
        "density": round(doc["non_air_blocks"] / doc["total_volume"], 6) if doc["total_volume"] else 0,
        "palette_states": len(state_counts),
        "distinct_block_ids": len(id_counts),
        "bits_per_entry": max((r["bits_per_entry"] for r in doc["regions"]), default=2),
        "packed_longs": sum(r["packed_longs"] for r in doc["regions"]),
        "block_entity_entries": len(doc["tile_entities"]),
        "entity_entries": doc["entity_entries"],
        "pending_ticks": doc["pending_ticks"],
        "block_entity_ids": sorted({str(te.get("id")) for te in doc["tile_entities"] if te.get("id")}),
        "counts_by_block_id": dict(sorted(id_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "top_states": [
            {"state": state_label(name, props), "count": count}
            for (name, props), count in state_counts.most_common(20)
        ],
        "layer_counts": {str(y): layer_counts[y] for y in sorted(layer_counts)},
        "issues": list(doc["issues"]),
    }


# ---------------------------------------------------------------------------
# Small reusable builder for prompt-first designs
# ---------------------------------------------------------------------------


def parse_state_spec(spec: str) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Parse ``namespace:block[prop=value,...]`` (namespace optional)."""
    text = spec.strip()
    match = re.fullmatch(r"([a-zA-Z0-9_.-]+(?::[a-zA-Z0-9_./-]+)?)(?:\[([^\]]*)\])?", text)
    if not match:
        raise ValueError(f"invalid block state: {spec!r}")
    name, prop_text = match.group(1), match.group(2)
    if ":" not in name:
        name = "minecraft:" + name
    props: dict[str, str] = {}
    if prop_text is not None and prop_text.strip():
        for token in prop_text.split(","):
            if "=" not in token:
                raise ValueError(f"invalid block property {token!r} in {spec!r}")
            key, value = token.split("=", 1)
            key, value = key.strip(), value.strip()
            if not key or not value or any(ch.isspace() for ch in key + value):
                raise ValueError(f"invalid block property {token!r} in {spec!r}")
            if key in props and props[key] != value:
                raise ValueError(f"duplicate conflicting property {key!r} in {spec!r}")
            props[key] = value
    return name, tuple(sorted(props.items()))


def to_nbt(value: Any) -> Tag:
    """Convert ordinary Python values to conservative integer NBT tags."""
    if isinstance(value, Tag):
        return value
    if isinstance(value, bool):
        return TByte(1 if value else 0)
    if isinstance(value, int):
        return TInt(value)
    if isinstance(value, float):
        return TDouble(value)
    if isinstance(value, str):
        return TString(value)
    if isinstance(value, Mapping):
        return TCompound({str(k): to_nbt(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        values = [to_nbt(v) for v in value]
        if not values:
            return TList(TAG_END, [])
        kinds = {v.kind for v in values}
        if len(kinds) != 1:
            # Mixed lists are legal NBT only if every element is compound;
            # converting primitives to compounds would be surprising.
            raise ValueError("NBT lists must have one element kind (or all compounds)")
        kind = next(iter(kinds))
        return TList(kind, values)
    raise TypeError(f"cannot convert {type(value).__name__} to NBT")


class BuildPlan:
    """Tiny in-memory block canvas with tight trimming and TileEntity support."""

    def __init__(self) -> None:
        self.blocks: dict[tuple[int, int, int], tuple[str, tuple[tuple[str, str], ...]]] = {}
        self.tile_entities: list[dict[str, Any]] = []

    @staticmethod
    def state(spec: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        return parse_state_spec(spec)

    def set(self, x: int, y: int, z: int, spec: str) -> None:
        name, props = parse_state_spec(spec)
        if is_air(name):
            self.blocks.pop((x, y, z), None)
        else:
            self.blocks[(x, y, z)] = (name, props)

    put = set

    def box(self, x1: int, y1: int, z1: int, x2: int, y2: int, z2: int, spec: str) -> None:
        name, props = parse_state_spec(spec)
        if is_air(name):
            for x in range(min(x1, x2), max(x1, x2) + 1):
                for y in range(min(y1, y2), max(y1, y2) + 1):
                    for z in range(min(z1, z2), max(z1, z2) + 1):
                        self.blocks.pop((x, y, z), None)
            return
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                for z in range(min(z1, z2), max(z1, z2) + 1):
                    self.blocks[(x, y, z)] = (name, props)

    def tile_entity(self, x: int, y: int, z: int, block_id: str,
                    extra: Mapping[str, Any] | None = None) -> None:
        if ":" not in block_id:
            block_id = "minecraft:" + block_id
        self.tile_entities.append({
            "id": block_id, "x": int(x), "y": int(y), "z": int(z),
            "extra": dict(extra or {}),
        })

    def finalize(self, *, name: str, author: str = "", description: str = "",
                 time_ms: int | None = None, region_name: str = "main") -> tuple[Tag, dict[str, Any]]:
        if not self.blocks:
            raise ValueError("build plan is empty; place at least one block before finalizing")
        min_x = min(x for x, _y, _z in self.blocks)
        min_y = min(y for _x, y, _z in self.blocks)
        min_z = min(z for _x, _y, z in self.blocks)
        max_x = max(x for x, _y, _z in self.blocks)
        max_y = max(y for _x, y, _z in self.blocks)
        max_z = max(_z for _x, _y, _z in self.blocks)
        size = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)
        blocks = {
            (x - min_x, y - min_y, z - min_z): state
            for (x, y, z), state in self.blocks.items()
        }
        tile_tags: list[Tag] = []
        for te in self.tile_entities:
            x, y, z = te["x"], te["y"], te["z"]
            if (x, y, z) not in self.blocks:
                raise ValueError(f"tile entity {te['id']} at {(x, y, z)} does not stand on a placed block")
            if self.blocks[(x, y, z)][0] != te["id"]:
                raise ValueError(
                    f"tile entity {te['id']} at {(x, y, z)} does not match block "
                    f"{self.blocks[(x, y, z)][0]}")
            data: dict[str, Tag] = {
                "id": TString(te["id"]),
                "x": TInt(x - min_x), "y": TInt(y - min_y), "z": TInt(z - min_z),
            }
            for key, value in te["extra"].items():
                if key in {"id", "x", "y", "z"}:
                    raise ValueError(f"extra tile-entity data must not override {key!r}")
                data[str(key)] = to_nbt(value)
            tile_tags.append(TCompound(data))
        stamp = int(time.time() * 1000) if time_ms is None else int(time_ms)
        root, info = build_litematic_tag(
            blocks, size, name=name, author=author, description=description,
            time_ms=stamp, region_name=region_name, tile_entities=tile_tags,
        )
        info.update({
            "name": name,
            "author": author,
            "time_ms": stamp,
            "region_name": region_name,
            "offset": {"x": -min_x, "y": -min_y, "z": -min_z},
            "tile_entities": len(tile_tags),
            "tile_entity_records": self.tile_entities,
        })
        return root, info

    def write(self, path: str | os.PathLike[str], **kwargs: Any) -> dict[str, Any]:
        root, info = self.finalize(**kwargs)
        write_litematic(path, root)
        return info
