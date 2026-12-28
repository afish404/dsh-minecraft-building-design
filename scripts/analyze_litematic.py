#!/usr/bin/env python3
"""Summarize one Litematica schematic as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from litematic_core import LitematicError, load_document, summarize_document


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    doc = load_document(args.file)
    summary = summarize_document(doc)
    result = {"ok": True, "schema": "mcdesign/analysis-v1",
              "generator": "minecraft-building-design", **summary}
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except LitematicError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        print(f"analysis failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
