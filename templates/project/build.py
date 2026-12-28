#!/usr/bin/env python3
"""Project builder created by the DeepSeek Harness building-design plugin.

Run this file with the project's tools/ directory beside it.  Edit build() to
describe the building with blocks; finalize() trims the occupied bounds to a
tight region, converts coordinates, and writes a Litematica v7 schematic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT / "tools"))

from litematic_codec import write_litematic
from litematic_core import BuildPlan

BLUEPRINT_NAME = __NAME_LITERAL__
AUTHOR = __AUTHOR_LITERAL__
DESCRIPTION = __DESCRIPTION_LITERAL__
ARTIFACT_FILENAME = __ARTIFACT_LITERAL__


def build() -> BuildPlan:
    """Return the complete design as a BuildPlan.

    A single starter block keeps this scaffold runnable.  Replace it with the
    real building.  Useful methods:

      plan.put(x, y, z, "minecraft:stone_bricks")
      plan.set(x, y, z, "minecraft:cherry_stairs[facing=north,half=bottom]")
      plan.box(x1, y1, z1, x2, y2, z2, "minecraft:stone_bricks")
      plan.tile_entity(x, y, z, "minecraft:furnace", {"BurnTime": 0})

    `box` fills an inclusive axis-aligned cuboid.  Use `set(..., "minecraft:air")`
    to carve an opening.  A block state string accepts the full vanilla state,
    including facing/half/shape/type/axes.  Tile-entity records need an id,
    integer coordinates matching the placed block, and any optional NBT fields.
    """
    plan = BuildPlan()

    # Scaffold placeholder — deliberately not a finished design.
    plan.put(0, 0, 0, "minecraft:stone_bricks")

    # Start shaping the building here.  Keep geometry data-driven rather than
    # duplicating magic coordinates in several places if the design grows.
    return plan


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=None,
                    help="output .litematic (default: out/<artifact filename>)")
    ap.add_argument("--time-ms", type=int, default=None,
                    help="fixed creation timestamp for reproducible output")
    args = ap.parse_args()

    out = (args.out or (PROJECT / "out" / ARTIFACT_FILENAME)).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    plan = build()
    time_ms = args.time_ms
    if time_ms is None:
        raw = json.loads((PROJECT / ".mcdesign.json").read_text(encoding="utf-8"))
        time_ms = int(raw.get("createdAtMs") or time.time() * 1000)
    root, info = plan.finalize(
        name=BLUEPRINT_NAME, author=AUTHOR, description=DESCRIPTION,
        time_ms=time_ms, region_name="main",
    )
    write_litematic(out, root)

    raw = out.read_bytes()
    id_counts = Counter(name for name, _props in plan.blocks.values())
    summary = {
        "schema": "mcdesign/build-summary-v1",
        "artifact": str(out),
        "file_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "name": BLUEPRINT_NAME,
        "author": AUTHOR,
        "description": DESCRIPTION,
        "size": {"x": info["size"][0], "y": info["size"][1], "z": info["size"][2]},
        "volume": info["volume"],
        "non_air_blocks": info["non_air"],
        "distinct_block_ids": len(id_counts),
        "palette_states": len(set(plan.blocks.values())),
        "palette_size_with_air": info["palette_size"],
        "bits_per_entry": info["bits"],
        "packed_long_words": info["long_words"],
        "tile_entity_count": info["tile_entities"],
        "entity_count": info["entities"],
        "offset": info["offset"],
        "time_ms": time_ms,
        "counts_by_block_id": dict(sorted(id_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
    }
    checks = PROJECT / "checks"
    checks.mkdir(parents=True, exist_ok=True)
    (checks / "build_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out}")
    print(f"EnclosingSize = {info['size'][0]} x {info['size'][1]} x {info['size'][2]} (X x Y x Z)")
    print(f"non-air = {info['non_air']}; palette = {info['palette_size']} states; "
          f"bits = {info['bits']}; longs = {info['long_words']}")
    print(f"SHA-256 = {summary['sha256']}")


if __name__ == "__main__":
    main()
