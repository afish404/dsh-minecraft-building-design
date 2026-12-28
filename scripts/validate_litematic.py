#!/usr/bin/env python3
"""Structural and resource validation for arbitrary Litematica schematics.

Errors are reserved for things a decoder/loader cannot safely trust: broken
containers, invalid indices, mismatched block entities, or unsupported format
versions.  Non-tight regions, missing optional metadata, and semantic pairing
issues are warnings.  Official resource checking is optional and is explicitly
labelled a blockstate-resource check, not a full Java block-registry probe.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from litematic_core import (
    AIR_IDS, LitematicError, SUPPORTED_FORMAT_VERSIONS, is_air, load_document,
    state_label, summarize_document,
)

SCHEMA = "mcdesign/validation-v1"
GENERATOR = "minecraft-building-design"


def block_entity_ids_for_block(block_id: str) -> set[str]:
    """Block-entity type ids a block may legitimately store.

    Several colored block families use one shared block-entity type (the
    obvious case is every *shulker_box using minecraft:shulker_box).
    """
    if not block_id.startswith("minecraft:"):
        return {block_id}
    b = block_id.split(":", 1)[1]
    if b == "shulker_box" or b.endswith("_shulker_box"):
        return {"minecraft:shulker_box"}
    if b in {"banner", "wall_banner"} or b.endswith("_banner") or b.endswith("_wall_banner"):
        return {"minecraft:banner"}
    if b == "bed" or b.endswith("_bed"):
        return {"minecraft:bed"}
    if b.endswith("_hanging_sign") or b.endswith("_wall_hanging_sign"):
        return {"minecraft:hanging_sign"}
    if b == "sign" or b.endswith("_sign") or b.endswith("_wall_sign"):
        return {"minecraft:sign"}
    if b in {"skeleton_skull", "wither_skeleton_skull", "skeleton_wall_skull",
             "wither_skeleton_wall_skull", "player_head", "player_wall_head",
             "zombie_head", "zombie_wall_head", "creeper_head", "creeper_wall_head",
             "dragon_head", "dragon_wall_head", "piglin_head", "piglin_wall_head"}:
        return {"minecraft:skull"}
    if b == "flower_pot" or b.startswith("potted_"):
        return {"minecraft:flower_pot"}
    if b in {"piston", "sticky_piston", "moving_piston"}:
        return {"minecraft:piston"}
    if b in {"command_block", "repeating_command_block", "chain_command_block"}:
        return {"minecraft:command_block"}
    if b in {"suspicious_sand", "suspicious_gravel"}:
        return {"minecraft:brushable_block"}
    if b == "spawner":
        return {"minecraft:mob_spawner", "minecraft:spawner"}
    return {block_id}


def _cget(item: Any, key: str, default: Any = None) -> Any:
    return item.get(key, default) if isinstance(item, dict) else default


def load_blockstates(jar_path: Path) -> dict[str, dict]:
    result: dict[str, dict] = {}
    with zipfile.ZipFile(jar_path) as jar:
        for info in jar.infolist():
            name = info.filename
            if not (name.startswith("assets/minecraft/blockstates/") and name.endswith(".json")):
                continue
            bid = name.rsplit("/", 1)[-1][:-5]
            try:
                result["minecraft:" + bid] = json.loads(jar.read(name).decode("utf-8"))
            except Exception:
                continue
    return result


def _when_parts(when: Any) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    if isinstance(when, str):
        when = dict(x.split("=", 1) for x in when.split(",") if "=" in x)
    if not isinstance(when, dict):
        return out
    if "OR" in when:
        for clause in when["OR"]:
            for k, vs in _when_parts(clause).items():
                out.setdefault(k, set()).update(vs)
        return out
    if "AND" in when:
        for clause in when["AND"]:
            for k, vs in _when_parts(clause).items():
                out.setdefault(k, set()).update(vs)
        return out
    for k, v in when.items():
        values = v if isinstance(v, list) else str(v).split("|")
        out.setdefault(str(k), set()).update(str(x).lower() if isinstance(x, bool) else str(x) for x in values)
    return out


def check_state_against_blockstate(block_id: str, props: dict[str, str],
                                   catalog: dict[str, dict]) -> tuple[bool, str, list[str]]:
    """Check only properties the blockstate resource actually models.

    This deliberately does not pretend to know the complete Java BlockState
    registry (waterlogged, distance, etc. can be absent from model JSON).
    """
    bs = catalog.get(block_id)
    if bs is None:
        return False, "blockstate resource missing", []
    if "variants" in bs:
        variants = bs["variants"]
        if isinstance(variants, list):
            variants = variants[0] if variants else {}
        modeled: set[str] = set()
        keys: list[dict[str, str]] = []
        for key in variants:
            vp = {}
            for token in str(key).split(","):
                if "=" in token:
                    k, v = token.split("=", 1)
                    vp[k] = v
                    modeled.add(k)
            keys.append(vp)
        for key, vp in zip(variants.keys(), keys):
            # A fully specified modeled state must match; omitted modeled
            # properties are allowed (the file may rely on vanilla defaults).
            if any(k in modeled and k not in vp for k in props):
                continue
            if any(vp.get(k) != v for k, v in props.items() if k in vp):
                continue
            unchecked = sorted(k for k in props if k not in modeled)
            return True, "variants", unchecked
        return False, "no matching variants key for the supplied modeled properties", []
    if "multipart" in bs:
        observed: dict[str, set[str]] = {}
        for part in bs["multipart"]:
            for k, values in _when_parts(part.get("when")).items():
                observed.setdefault(k, set()).update(values)
        unchecked: list[str] = []
        for k, v in props.items():
            if k not in observed:
                unchecked.append(k)
                continue
            if v in observed[k]:
                continue
            if observed[k] <= {"true", "false"}:
                # Boolean multipart properties frequently mention only
                # "true": the false branch simply applies no extra model.
                if v in {"true", "false"}:
                    continue
                return False, f"boolean multipart property has invalid value: {k}={v}", []
            # For non-boolean properties, a resource that never mentions a
            # value cannot prove that value invalid (it may select no extra
            # part).  Leave it for a real registry probe instead of guessing.
            unchecked.append(k)
        return True, "multipart", sorted(set(unchecked))
    return False, "unknown blockstate definition shape", []


def _world_doors_and_beds(doc: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    blocks = doc["blocks"]

    def at(pos):
        return blocks.get(pos, ("minecraft:air", ()))

    for (x, y, z), (name, props_t) in blocks.items():
        props = dict(props_t)
        b = name.split(":", 1)[-1]
        if b.endswith("_door") and "half" in props:
            other_y = y + 1 if props["half"] == "lower" else y - 1
            other_name, other_p = at((x, other_y, z))
            other = dict(other_p)
            if other_name != name or other.get("half") == props.get("half") or \
                    other.get("facing") != props.get("facing") or \
                    other.get("hinge") != props.get("hinge"):
                warnings.append(f"unpaired door at {(x, y, z)} ({state_label(name, props_t)})")
        if b.endswith("_bed") and "facing" in props and "part" in props:
            dx, dz = {"north": (0, -1), "south": (0, 1),
                      "east": (1, 0), "west": (-1, 0)}[props["facing"]]
            other = (x + dx, y, z + dz) if props["part"] == "foot" else (x - dx, y, z - dz)
            other_name, other_p = at(other)
            other_d = dict(other_p)
            if other_name != name or other_d.get("facing") != props["facing"] or \
                    other_d.get("part") == props["part"]:
                warnings.append(f"unpaired bed at {(x, y, z)} ({state_label(name, props_t)})")
        if b == "lantern" and props.get("hanging") == "true" and at((x, y + 1, z))[0] == "minecraft:air":
            warnings.append(f"hanging lantern has no ceiling support at {(x, y, z)}")
    return warnings


def validate(file: Path, client_jar: Path | None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        doc = load_document(file)
    except LitematicError as exc:
        return {
            "schema": SCHEMA, "generator": GENERATOR, "generated_at": _now(),
            "file": str(file.expanduser().resolve()), "ok": False,
            "fatal": str(exc), "errors": [str(exc)], "warnings": [],
            "error_count": 1, "warning_count": 0,
            "official_resources": {"checked": False, "catalog": "not reached"},
        }

    summary = summarize_document(doc)
    for issue in doc["issues"]:
        warnings.append(issue)

    if doc["nbt_root_name"]:
        warnings.append(f"NBT root name is non-empty: {doc['nbt_root_name']!r}")
    if not doc["format_supported"]:
        errors.append(
            f"unsupported Litematica schematic Version {doc['format']['version']}; "
            f"supported major versions are {sorted(SUPPORTED_FORMAT_VERSIONS)}")
    meta = doc["metadata"]
    if not meta:
        warnings.append("Metadata compound is missing")
    else:
        for key in ("name", "author", "description"):
            if key not in meta:
                warnings.append(f"Metadata.{key.capitalize()} is missing")
        if meta.get("region_count") != doc["region_count"]:
            errors.append(
                f"Metadata.RegionCount={meta.get('region_count')} but the file contains "
                f"{doc['region_count']} regions")
        if "total_blocks" in meta and meta.get("total_blocks") != doc["non_air_blocks"]:
            errors.append(
                f"Metadata.TotalBlocks={meta.get('total_blocks')} but decoded occupied cells = "
                f"{doc['non_air_blocks']}")
        if "total_volume" in meta and meta.get("total_volume") != doc["total_volume"]:
            warnings.append(
                f"Metadata.TotalVolume={meta.get('total_volume')} differs from summed region "
                f"volumes {doc['total_volume']} (informational field; not a decode failure)")
        if "enclosing_size" in meta:
            enc = meta["enclosing_size"]
            rb = doc["region_bounds"]
            union_span = {
                "x": rb["max"]["x"] - rb["min"]["x"] + 1,
                "y": rb["max"]["y"] - rb["min"]["y"] + 1,
                "z": rb["max"]["z"] - rb["min"]["z"] + 1,
            }
            max_end = {
                "x": max(r["position"]["x"] + r["size"]["x"] for r in doc["regions"]),
                "y": max(r["position"]["y"] + r["size"]["y"] for r in doc["regions"]),
                "z": max(r["position"]["z"] + r["size"]["z"] for r in doc["regions"]),
            }
            if enc != union_span and enc != max_end:
                warnings.append(
                    f"Metadata.EnclosingSize={enc} matches neither region-union span "
                    f"{union_span} nor maximum region end {max_end}")

    # Per-region structural and TileEntity checks.
    tile_report: list[dict[str, Any]] = []
    tight_report: list[dict[str, Any]] = []
    for region in doc["regions"]:
        rname = region["name"]
        blocks = region["blocks"]
        if not blocks:
            warnings.append(f"region {rname!r} is empty")
        else:
            xs = [p[0] for p in blocks]
            ys = [p[1] for p in blocks]
            zs = [p[2] for p in blocks]
            tight = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))
            expected = (0, region["size"]["x"] - 1, 0, region["size"]["y"] - 1, 0, region["size"]["z"] - 1)
            is_tight = tight == expected
            tight_report.append({"region": rname, "tight": is_tight,
                                 "occupied_local_bounds": tight, "size": region["size"]})
            if not is_tight:
                warnings.append(f"region {rname!r} has empty padding; occupied cells do not touch all six sides")
        seen_te_positions: set[tuple[int, int, int]] = set()
        for te in region["tile_entities"]:
            tid = te.get("id")
            coords = tuple(te.get(k) for k in ("x", "y", "z"))
            entry: dict[str, Any] = {"region": rname, "id": tid, "local_position": list(coords)}
            if not isinstance(tid, str) or not all(isinstance(c, int) and not isinstance(c, bool) for c in coords):
                errors.append(f"region {rname!r}: block entity entry lacks string id or integer x/y/z: {te!r}")
                entry.update({"ok": False, "block": None})
                tile_report.append(entry)
                continue
            if coords in seen_te_positions:
                errors.append(f"region {rname!r}: duplicate block entity at {coords}")
            seen_te_positions.add(coords)
            local = tuple(coords)
            state = blocks.get(local)
            block = state[0] if state else "minecraft:air"
            accepted_ids = block_entity_ids_for_block(block)
            ok = tid in accepted_ids
            if not ok:
                errors.append(
                    f"region {rname!r}: block entity {tid} at local {coords} does not match "
                    f"block {block} (expected block entity id: {' or '.join(sorted(accepted_ids))})")
            entry.update({"ok": ok, "block": block,
                          "world_position": [coords[0] + region["position"]["x"],
                                             coords[1] + region["position"]["y"],
                                             coords[2] + region["position"]["z"]]})
            tile_report.append(entry)

    # Optional official blockstate-resource check, one row per distinct state.
    state_audit: list[dict[str, Any]] = []
    resource_info: dict[str, Any] = {"checked": False, "catalog": "not requested"}
    if client_jar is not None:
        jar_path = client_jar.expanduser().resolve()
        if not jar_path.is_file():
            errors.append(f"client jar not found: {jar_path}")
            resource_info = {"checked": False, "catalog": f"missing: {jar_path}"}
        else:
            try:
                catalog = load_blockstates(jar_path)
                resource_info = {"checked": True, "catalog": str(jar_path),
                                 "blockstate_files": len(catalog),
                                 "scope": "blockstate resource only; not a full Java registry probe"}
                distinct = {}
                for region in doc["regions"]:
                    for p in region["palette"]:
                        if is_air(p["name"]):
                            continue
                        key = state_label(p["name"], p["properties"])
                        distinct[key] = (p["name"], p["properties"])
                for state, (name, props) in sorted(distinct.items()):
                    if not name.startswith("minecraft:"):
                        state_audit.append({"state": state, "id": name, "properties": props,
                                            "ok": None, "via": "skipped: non-vanilla namespace"})
                        warnings.append(f"official resource check skipped for non-vanilla state {state}")
                        continue
                    ok, via, unchecked = check_state_against_blockstate(name, props, catalog)
                    state_audit.append({"state": state, "id": name, "properties": props,
                                        "ok": ok, "via": via, "unchecked_properties": unchecked})
                    if not ok:
                        errors.append(f"block state {state}: {via}")
            except Exception as exc:
                errors.append(f"could not read client blockstate resources: {exc}")
                resource_info = {"checked": False, "catalog": f"error: {exc}"}
    else:
        warnings.append("official client blockstate-resource check was not requested")

    warnings.extend(_world_doors_and_beds(doc))

    # Dedupe while preserving order for compact reports.
    errors = list(dict.fromkeys(errors))
    warnings = list(dict.fromkeys(warnings))
    report = {
        "schema": SCHEMA, "generator": GENERATOR, "generated_at": _now(),
        "ok": not errors, "fatal": None,
        "file": doc["path"], "file_bytes": doc["file_bytes"], "sha256": doc["sha256"],
        "nbt_uncompressed_bytes": doc["nbt_uncompressed_bytes"],
        "format": doc["format"],
        "metadata": meta,
        "region_count": doc["region_count"],
        "region_bounds": doc["region_bounds"],
        "occupied_bounds": doc["occupied_bounds"],
        "occupied_size": doc["occupied_size"],
        "total_volume": doc["total_volume"],
        "non_air_blocks": doc["non_air_blocks"],
        "palette_states": summary["palette_states"],
        "distinct_block_ids": summary["distinct_block_ids"],
        "block_entity_entries": len(doc["tile_entities"]),
        "entity_entries": doc["entity_entries"],
        "pending_ticks": doc["pending_ticks"],
        "error_count": len(errors), "errors": errors,
        "warning_count": len(warnings), "warnings": warnings,
        "tile_entity_audit": tile_report,
        "tightness": tight_report,
        "official_resources": resource_info,
        "blockstate_audit": state_audit,
        "summary": summary,
    }
    return report


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def write_markdown(report: dict[str, Any], out: Path) -> None:
    ok = bool(report.get("ok"))
    lines = ["# 蓝图校验报告", ""]
    if report.get("fatal"):
        lines += [f"- 文件：`{Path(report.get('file', '')).name}`",
                  "- 结果：**未通过（文件无法解码）**",
                  f"- 致命问题：{report['fatal']}", ""]
    else:
        size = report.get("occupied_size") or {}
        fmt = report.get("format") or {}
        res = report.get("official_resources") or {}
        lines += [
            f"- 文件：`{Path(report['file']).name}`",
            f"- SHA-256：`{report['sha256']}`",
            f"- 结果：**{'通过' if ok else '未通过'}**（{report['error_count']} 个错误、{report['warning_count']} 条警告）",
            f"- Litematica 格式：Version {fmt.get('version')} / SubVersion {fmt.get('sub_version')}；"
            f"MinecraftDataVersion {fmt.get('minecraft_data_version')}",
            f"- 区域数：{report['region_count']}",
            f"- 实际占用包络：{size.get('x')} × {size.get('y')} × {size.get('z')}（X×Y×Z）",
            f"- 占用方块：{report['non_air_blocks']} / {report['total_volume']} 个区域格位；"
            f"{report['distinct_block_ids']} 种方块、{report['palette_states']} 个非空气状态",
            f"- 方块实体 / 实体 / 待执行刻：{report['block_entity_entries']} / "
            f"{report['entity_entries']} / {report['pending_ticks']}",
            f"- 官方资源核对：{'已执行' if res.get('checked') else '未执行'}；"
            f"{res.get('catalog', '')}",
            "",
            "## 错误",
            "",
        ]
        if report["errors"]:
            lines += [f"{i}. {e}" for i, e in enumerate(report["errors"], 1)]
        else:
            lines.append("无。")
        lines += ["", "## 警告", ""]
        if report["warnings"]:
            lines += [f"- {w}" for w in report["warnings"]]
        else:
            lines.append("无。")
        lines += [
            "", "## 校验范围与边界", "",
            "错误只覆盖会破坏解码或数据可信度的项目：容器结构、位流与调色板索引、支持的格式版本、"
            "Metadata 计数、方块实体与所在方块的一致性。非紧凑区域、缺失的可选元数据、双格门/床配对"
            "和悬挂支撑只作为警告。",
            "",
            "官方资源检查读取客户端 jar 的 `assets/minecraft/blockstates`，只验证建模属性能否命中"
            "变体/多重模型条件；它不等价于启动 Java 注册表核对，也不会检查所有可以在运行时存在的方块属性"
            "组合。未使用 jar 时，不能把通过当作官方资源层面的验证。",
            "",
            "本报告不替代图形客户端加载或游戏内试玩。",
            "",
        ]
        if report.get("blockstate_audit"):
            lines += ["## 逐状态资源核对", "", "| 方块状态 | 结果 | 路径 |", "|---|---|---|"]
            for row in report["blockstate_audit"]:
                result = "通过" if row["ok"] else ("跳过" if row["ok"] is None else "未命中")
                note = row["via"]
                if row.get("unchecked_properties"):
                    note += "；资源未建模属性：" + ", ".join(row["unchecked_properties"])
                lines.append(f"| `{row['state']}` | {result} | {note} |")
            lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--client-jar", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    report = validate(args.file, args.client_jar)
    if args.out_dir is not None:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "validation.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        write_markdown(report, args.out_dir / "REPORT.md")
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # last-resort diagnostic for the tool bridge
        print(f"validation failed internally: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
