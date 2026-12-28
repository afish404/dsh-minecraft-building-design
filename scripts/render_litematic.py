#!/usr/bin/env python3
"""Render approximate preview images of any Litematica schematic."""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

from litematic_core import LitematicError, load_document, state_label

try:
    from render_engine import Resources, find_client_jar, render_scene, terrain_pad
except ModuleNotFoundError as exc:
    print(
        "render dependencies missing: this command needs numpy and Pillow. "
        f"Missing module: {exc.name}. Install them in the Python configured for the plugin.",
        file=sys.stderr,
    )
    raise SystemExit(3)

VIEWS = {
    "exterior": (-27.0, 22.0),
    "aerial": (-32.0, 42.0),
    "front": (0.0, 10.0),
    "back": (155.0, 20.0),
    "east": (62.0, 18.0),
    "west": (-62.0, 18.0),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--client-jar", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--views", nargs="+", default=["exterior"],
                    help="exterior aerial front back east west custom all")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=1300)
    ap.add_argument("--supersample", type=int, default=2)
    ap.add_argument("--no-terrain", action="store_true",
                    help="omit the preview-only grass/dirt plinth")
    ap.add_argument("--custom-az", type=float, default=None)
    ap.add_argument("--custom-el", type=float, default=None)
    ap.add_argument("--max-blocks", type=int, default=300000)
    args = ap.parse_args()

    if not (256 <= args.width <= 4096 and 256 <= args.height <= 4096):
        raise SystemExit("width and height must be between 256 and 4096")
    if not 1 <= args.supersample <= 3:
        raise SystemExit("supersample must be 1, 2 or 3")
    if not 1 <= args.max_blocks <= 2000000:
        raise SystemExit("max-blocks must be between 1 and 2000000")

    jar = find_client_jar(str(args.client_jar) if args.client_jar else None)
    doc = load_document(args.file)
    blocks = doc["blocks"]
    if not blocks:
        raise SystemExit("schematic has no non-air blocks to render")
    if len(blocks) > args.max_blocks:
        raise SystemExit(
            f"schematic has {len(blocks):,} non-air blocks, above the render limit "
            f"{args.max_blocks:,}; raise maxBlocks deliberately for a larger preview")

    views: list[str] = []
    for v in args.views:
        if v == "all":
            views.extend(VIEWS.keys())
        elif v in VIEWS or v == "custom":
            views.append(v)
        else:
            raise SystemExit(f"unknown view {v!r}; choose from {', '.join(list(VIEWS) + ['custom', 'all'])}")
    views = list(dict.fromkeys(views))
    if "custom" in views and (args.custom_az is None or args.custom_el is None):
        raise SystemExit("custom view needs --custom-az and --custom-el")

    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    res = Resources(jar)
    scene = dict(blocks) if args.no_terrain else terrain_pad(blocks)
    skipped: Counter = Counter()
    images = []
    t0 = time.time()
    for view in views:
        if view == "custom":
            az, el = args.custom_az, args.custom_el
        else:
            az, el = VIEWS[view]
        stats: dict = {}
        with contextlib.redirect_stdout(sys.stderr):
            image = render_scene(scene, res, width=args.width, height=args.height,
                                 az=az, el=el, margin_x=90, top=130, bottom=90,
                                 supersample=args.supersample, skipped=skipped, stats=stats)
        filename = f"{view}.png"
        path = out_dir / filename
        image.save(path)
        images.append({
            "view": view, "azimuth": az, "elevation": el, "path": str(path),
            "width": image.width, "height": image.height, "stats": stats,
        })
        print(f"saved {path}", file=sys.stderr)

    skipped_list = [
        {"state": state_label(key[0][0], key[0][1]), "reason": key[1], "count": count}
        for key, count in skipped.most_common()
    ]
    result = {
        "ok": True, "schema": "mcdesign/render-result-v1",
        "generator": "minecraft-building-design",
        "file": doc["path"], "sha256": doc["sha256"],
        "client_jar": str(jar), "renderer": "vanilla block models via official client jar",
        "out_dir": str(out_dir), "images": images,
        "terrain_preview": not args.no_terrain,
        "non_air_blocks": len(blocks), "scene_blocks": len(scene),
        "width": args.width, "height": args.height, "supersample": args.supersample,
        "elapsed_seconds": round(time.time() - t0, 2),
        "skipped_state_count": len(skipped_list),
        "skipped_states": skipped_list[:100],
        "skipped_states_truncated": len(skipped_list) > 100,
        "notes": [
            "This is a software-rendered approximation, not a Minecraft screenshot.",
            "Block entities, entities, fluids and special render layers may be omitted and are listed in skipped_states.",
            "The grass/dirt plinth, when enabled, is preview-only and is not in the schematic.",
            "Custom interior cutaway previews are project-specific and are not generated automatically.",
        ],
    }
    report_path = out_dir / "render-report.json"
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["report_path"] = str(report_path)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except LitematicError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        print(f"render failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
