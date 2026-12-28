#!/usr/bin/env python3
"""Generate a small synthetic Litematica fixture for the smoke tests.

The fixture is deliberately not a finished building.  It exercises an ordinary
palette, paired door/bed states, a slab/roof layer, a hanging-free lantern, and
one block entity.  No Mojang client resources are needed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from litematic_core import BuildPlan  # noqa: E402

FIXED_TIME_MS = 1767225600000  # 2026-01-01T00:00:00Z; keeps fixtures reproducible


def add_house(plan: BuildPlan, version: str) -> None:
    # Floor.
    plan.box(0, 0, 0, 5, 0, 4, "minecraft:stone_bricks")

    # Walls y=1..3, with a front doorway at x=2,z=4 and one glass pane.
    for y in range(1, 4):
        for x in range(6):
            plan.put(x, y, 0, "minecraft:cherry_planks")
            plan.put(x, y, 4, "minecraft:glass" if (x, y) == (4, 2) else "minecraft:cherry_planks")
        for z in range(1, 4):
            plan.put(0, y, z, "minecraft:cherry_planks")
            plan.put(5, y, z, "minecraft:cherry_planks")
    plan.put(2, 1, 4, "minecraft:cherry_door[facing=south,half=lower,hinge=left,open=false]")
    plan.put(2, 2, 4, "minecraft:cherry_door[facing=south,half=upper,hinge=left,open=false]")

    # Furnishings: crafting table, furnace with a matching block entity,
    # lantern resting on the floor, and a correctly paired white bed.
    plan.put(1, 1, 1, "minecraft:crafting_table")
    plan.put(3, 1, 1, "minecraft:furnace[facing=south]")
    plan.tile_entity(3, 1, 1, "minecraft:furnace", {"BurnTime": 0})
    plan.put(2, 1, 2, "minecraft:lantern[hanging=false]")
    plan.put(4, 1, 3, "minecraft:white_bed[facing=north,part=foot]")
    plan.put(4, 1, 2, "minecraft:white_bed[facing=north,part=head]")

    # A simple flat eave layer and a short ridge.  This is a render/read test,
    # not an architectural claim about the fixture.
    plan.box(0, 4, 0, 5, 4, 4, "minecraft:cherry_planks")
    for x in range(6):
        plan.put(x, 5, 2, "minecraft:cherry_stairs[facing=north,half=bottom,shape=straight]")

    if version == "v2":
        # A visibly different second revision for learning history tests.
        plan.put(0, 5, 0, "minecraft:stone_bricks")
        plan.put(0, 6, 0, "minecraft:stone_bricks")


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] not in {"v1", "v2"}:
        print("usage: build_fixture.py <v1|v2> <output.litematic>", file=sys.stderr)
        raise SystemExit(2)
    version, output = sys.argv[1], Path(sys.argv[2])
    plan = BuildPlan()
    add_house(plan, version)
    title = "Smoke Cottage" if version == "v1" else "Smoke Cottage v2"
    info = plan.write(
        output,
        name=title,
        author="Test Fixture",
        description="Synthetic Litematica fixture for smoke tests; not a finished building.",
        time_ms=FIXED_TIME_MS,
        region_name="main",
    )
    print(json.dumps({
        "version": version, "path": str(output), "size": info["size"],
        "non_air": info["non_air"], "palette": info["palette_size"],
        "tile_entities": info["tile_entities"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
