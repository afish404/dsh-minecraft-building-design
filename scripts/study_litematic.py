#!/usr/bin/env python3
"""Build a compact, provenance-bearing style profile from a Litematica.

The profile intentionally contains counts and construction-language signals,
not a copyable coordinate map.  It is a reference-study aid, not a license to
clone another builder's design.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from litematic_core import LitematicError, is_air, load_document, state_label, summarize_document

SCHEMA = "mcdesign/style-profile-v1"
GENERATOR = "minecraft-building-design"

FRAMES = {
    "log", "wood", "hyphae", "stem", "bamboo_block", "stripped_bamboo_block",
}
COLORS = {
    "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray",
    "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black",
}
WOODS = [
    "dark_oak", "pale_oak", "mangrove", "cherry", "spruce", "birch", "jungle",
    "acacia", "crimson", "warped", "bamboo", "oak",
]
MINERALS = [
    "mossy_stone_brick", "stone_brick", "deepslate_brick", "deepslate_tile",
    "polished_deepslate", "cobbled_deepslate", "deepslate", "mossy_cobblestone",
    "cobblestone", "sandstone", "red_sandstone", "smooth_sandstone",
    "cut_sandstone", "nether_brick", "red_nether_brick", "mud_brick", "stone",
    "granite", "diorite", "andesite", "tuff", "brick", "quartz", "prismarine",
    "blackstone", "basalt", "purpur", "end_stone", "copper", "terracotta",
]
LIGHT_EXACT = {
    "torch", "wall_torch", "soul_torch", "soul_wall_torch", "lantern", "soul_lantern",
    "candle", "candle_cake", "red_candle", "red_candle_cake", "orange_candle",
    "orange_candle_cake", "yellow_candle", "yellow_candle_cake", "lime_candle",
    "lime_candle_cake", "green_candle", "green_candle_cake", "cyan_candle",
    "cyan_candle_cake", "light_blue_candle", "light_blue_candle_cake", "blue_candle",
    "blue_candle_cake", "purple_candle", "purple_candle_cake", "magenta_candle",
    "magenta_candle_cake", "pink_candle", "pink_candle_cake", "white_candle",
    "white_candle_cake", "gray_candle", "gray_candle_cake", "light_gray_candle",
    "light_gray_candle_cake", "black_candle", "black_candle_cake", "brown_candle",
    "brown_candle_cake", "end_rod", "glowstone", "sea_lantern", "shroomlight",
    "ochre_froglight", "verdant_froglight", "pearlescent_froglight",
    "redstone_lamp", "jack_o_lantern", "beacon", "campfire", "soul_campfire",
}
FURNISHING_EXACT = {
    "bed", "white_bed", "orange_bed", "magenta_bed", "light_blue_bed", "yellow_bed",
    "lime_bed", "pink_bed", "gray_bed", "light_gray_bed", "cyan_bed", "purple_bed",
    "blue_bed", "brown_bed", "green_bed", "red_bed", "black_bed", "crafting_table",
    "furnace", "blast_furnace", "smoker", "campfire", "soul_campfire", "bookshelf",
    "chiseled_bookshelf", "enchanting_table", "anvil", "chipped_anvil",
    "damaged_anvil", "grindstone", "stonecutter", "loom", "cartography_table",
    "fletching_table", "smithing_table", "lectern", "composter", "cauldron",
    "brewing_stand", "flower_pot", "decorated_pot", "note_block", "jukebox",
    "ladder", "scaffolding", "bell",
}
STORAGE_EXACT = {
    "chest", "trapped_chest", "ender_chest", "barrel", "shulker_box",
} | {f"{c}_shulker_box" for c in COLORS}
VEGETATION_EXACT = {
    "short_grass", "tall_grass", "fern", "large_fern", "dead_bush", "bush", "cactus",
    "sugar_cane", "bamboo", "vine", "glow_lichen", "hanging_roots", "moss_carpet",
    "moss_block", "pink_petals", "wildflowers", "leaf_litter", "lily_pad",
} | {
    name for name in (
        # common flowers; unknown modded flowers remain "other"
        "dandelion", "poppy", "blue_orchid", "allium", "azure_bluet", "red_tulip",
        "orange_tulip", "white_tulip", "pink_tulip", "oxeye_daisy", "cornflower",
        "lily_of_the_valley", "torchflower", "closed_eyeblossom", "open_eyeblossom",
        "sunflower", "lilac", "rose_bush", "peony", "pitcher_plant", "spore_blossom",
    )
}
DECOR_EXACT = {
    "chain", "flower_pot", "decorated_pot", "painting", "item_frame", "glow_item_frame",
    "armor_stand", "banner", "white_banner", "orange_banner", "magenta_banner",
    "light_blue_banner", "yellow_banner", "lime_banner", "pink_banner", "gray_banner",
    "light_gray_banner", "cyan_banner", "purple_banner", "blue_banner", "brown_banner",
    "green_banner", "red_banner", "black_banner", "head", "player_head",
    "skeleton_skull", "wither_skeleton_skull", "creeper_head", "dragon_head",
    "piglin_head", "zombie_head", "cobblestone_wall_sign", "oak_sign",
}
FUNCTION_HINTS = {
    "crafting_table", "furnace", "blast_furnace", "smoker", "chest", "trapped_chest",
    "ender_chest", "barrel", "shulker_box", "bookshelf", "chiseled_bookshelf",
    "enchanting_table", "anvil", "grindstone", "stonecutter", "loom",
    "cartography_table", "fletching_table", "smithing_table", "lectern", "composter",
    "cauldron", "brewing_stand", "campfire", "soul_campfire", "bed", "ladder",
    "scaffolding", "flower_pot", "bell", "lightning_rod", "beacon",
}


def _base(block_id: str) -> str:
    return block_id.split(":", 1)[-1]


def _wood_species(base: str) -> str | None:
    for species in WOODS:
        if re.search(rf"(?:^|_){re.escape(species)}(?:_|$)", base):
            return species
    return None


def form_role(base: str) -> str:
    """One coarse construction form per block ID; descriptive, not normative."""
    if base in LIGHT_EXACT or base.endswith("_candle") or base.endswith("_candle_cake"):
        return "lighting"
    if base in STORAGE_EXACT or base.endswith("_shulker_box"):
        return "storage"
    if base in FURNISHING_EXACT or base in DECOR_EXACT:
        return "furnishing"
    if base in VEGETATION_EXACT or base.endswith("_leaves") or base.endswith("_sapling"):
        return "vegetation"
    if base == "glass" or base in {"glass_pane", "tinted_glass"} or \
            base.endswith("_stained_glass") or base.endswith("_stained_glass_pane"):
        return "glazing"
    if base.endswith("_stairs"):
        return "stairs"
    if base.endswith("_slab"):
        return "slabs"
    if base.endswith("_door") or base.endswith("_trapdoor") or base.endswith("_fence") or \
            base.endswith("_fence_gate") or base in {"iron_bars", "chain"}:
        return "openings_and_screens"
    if base in {"dirt", "grass_block", "podzol", "coarse_dirt", "rooted_dirt", "mud",
                "farmland", "gravel", "sand", "red_sand", "clay", "snow_block",
                "snow", "ice", "packed_ice", "blue_ice", "mycelium", "path",
                "dirt_path"}:
        return "ground"
    if any(base.endswith(s) for s in ("_log", "_wood", "_hyphae", "_stem")) or \
            base in FRAMES or base.startswith("stripped_"):
        return "frame"
    if base.endswith("_planks") or base in {"bamboo_mosaic"}:
        return "planks"
    mineral_hit = any(part in base for part in MINERALS)
    if mineral_hit:
        if any(part in base for part in ("cobblestone", "stone", "deepslate", "blackstone",
                                         "basalt", "tuff", "andesite", "granite", "diorite")):
            return "masonry"
        return "masonry_and_finish"
    if base.endswith("_wool") or base.endswith("_carpet") or base.endswith("_concrete") or \
            base.endswith("_concrete_powder") or base.endswith("_terracotta") or \
            base.endswith("_glazed_terracotta"):
        return "panel_or_finish"
    if base.endswith("_banner") or base == "carpet":
        return "furnishing"
    return "other"


def material_family(base: str) -> str:
    species = _wood_species(base)
    if species:
        return f"wood:{species}"
    for part in MINERALS:
        if part in base:
            return f"mineral:{part}"
    if base in LIGHT_EXACT or base.endswith("_candle") or base.endswith("_candle_cake"):
        return "light"
    if base in STORAGE_EXACT or base.endswith("_shulker_box"):
        return "storage_blocks"
    if base == "glass" or base.endswith("_stained_glass") or base.endswith("_glass_pane") or \
            base.endswith("_stained_glass_pane") or base == "tinted_glass":
        return "glass"
    if base.endswith("_leaves") or base in VEGETATION_EXACT or base.endswith("_sapling"):
        return "vegetation"
    if base.endswith("_wool") or base.endswith("_carpet") or base.endswith("_banner") or \
            base.endswith("_bed"):
        return "textiles"
    if base.endswith("_concrete") or base.endswith("_concrete_powder"):
        return "concrete"
    if base.endswith("_terracotta") or base.endswith("_glazed_terracotta"):
        return "terracotta"
    if base.endswith("_ice"):
        return "ice_snow"
    if base in FURNISHING_EXACT:
        return "furnishing"
    return "other"


def accent_color(base: str) -> str | None:
    for color in COLORS:
        if base.startswith(color + "_"):
            return color
    return None


def build_profile(doc: dict[str, Any]) -> dict[str, Any]:
    blocks = doc["blocks"]
    node_counts = Counter(name for name, _props in blocks.values())
    state_counts = Counter((name, props) for name, props in blocks.values())
    forms: Counter[str] = Counter()
    families: Counter[str] = Counter()
    colors: Counter[str] = Counter()
    for name, count in node_counts.items():
        base = _base(name)
        forms[form_role(base)] += count
        families[material_family(base)] += count
        color = accent_color(base)
        if color:
            colors[color] += count
    denom = max(1, doc["non_air_blocks"])
    layer_counts = Counter(y for (_x, y, _z) in blocks)
    layers_sorted = sorted(layer_counts.items())
    max_layer = max(layer_counts.values(), default=0)
    dense_layers = [y for y, count in layers_sorted if max_layer and count >= max_layer * 0.65]
    meta = doc["metadata"]
    summary = summarize_document(doc)

    def count_if(pred) -> int:
        return sum(count for name, count in node_counts.items() if pred(_base(name)))

    def exact_count(names: set[str]) -> int:
        return sum(count for name, count in node_counts.items() if _base(name) in names)

    features = {
        "door_block_records": count_if(lambda b: b.endswith("_door")),
        "door_count_est": count_if(lambda b: b.endswith("_door")) // 2,
        "trapdoor_block_records": count_if(lambda b: b.endswith("_trapdoor")),
        "bed_block_records": exact_count(FURNISHING_EXACT & {n for n in FURNISHING_EXACT if n == "bed" or n.endswith("_bed")}),
        "bed_count_est": exact_count(FURNISHING_EXACT & {n for n in FURNISHING_EXACT if n == "bed" or n.endswith("_bed")}) // 2,
        "stair_block_records": count_if(lambda b: b.endswith("_stairs")),
        "slab_block_records": count_if(lambda b: b.endswith("_slab")),
        "glass_block_records": count_if(lambda b: b == "glass" or b.endswith("_stained_glass") or b.endswith("_glass_pane") or b.endswith("_stained_glass_pane") or b == "tinted_glass"),
        "log_or_frame_block_records": sum(forms.get(k, 0) for k in ("frame", "planks")),
        "light_block_records": forms.get("lighting", 0),
        "vegetation_block_records": forms.get("vegetation", 0),
        "functional_block_ids": sorted({
            _base(name) for name in node_counts
            if _base(name) in FUNCTION_HINTS or any(
                key in _base(name) for key in ("crafting_table", "furnace", "chest", "barrel",
                                               "bookshelf", "bed", "campfire", "shulker_box"))
        }),
        "block_entity_ids": sorted({str(te.get("id")) for te in doc["tile_entities"] if te.get("id")}),
        "entity_entries": doc["entity_entries"],
        "tile_entity_entries": len(doc["tile_entities"]),
        "pending_ticks": doc["pending_ticks"],
    }

    top_blocks = []
    for name, count in node_counts.most_common(15):
        base = _base(name)
        top_blocks.append({
            "id": name, "count": count, "share": round(count / denom, 4),
            "form": form_role(base), "material_family": material_family(base),
        })
    top_states = [
        {"state": state_label(name, props), "count": count}
        for (name, props), count in state_counts.most_common(15)
    ]
    observations: list[str] = []
    if top_blocks:
        top = "、".join(f"{b['id']} {b['count']}（{b['share'] * 100:.1f}%）" for b in top_blocks[:3])
        observations.append(f"数量最多的方块：{top}。这是用量线索，不代表这些方块在空间上如何排布。")
    if forms:
        top_forms = "、".join(f"{role} {count}（{count / denom * 100:.1f}%）" for role, count in forms.most_common(4))
        observations.append(f"按构造形态粗略归类：{top_forms}。归类由方块 ID 规则得出，可能把楼梯屋面或家具误归入形态类。")
    if dense_layers:
        observations.append(
            "Y 层方块计数的相对高密度层为 " + "、".join(f"Y{y}" for y in dense_layers[:12]) +
            (" 等" if len(dense_layers) > 12 else "") +
            "；它们可能是楼板、地板、天花或屋面，不能仅凭截面密度断定实际层高。")
    if features["block_entity_ids"]:
        observations.append("存在方块实体记录：" + "、".join(features["block_entity_ids"]) +
                            "。学习这类方块时需要保留对应的方块实体记录，尤其是容器与炉类。")
    else:
        observations.append("未发现方块实体记录。依赖方块实体保存数据的功能方块可能需要额外检查。")
    if doc["entity_entries"]:
        observations.append(f"文件含 {doc['entity_entries']} 条实体记录；样式卡不解析实体模型，渲染预览时通常不会显示它们。")

    profile = {
        "schema": SCHEMA,
        "generator": GENERATOR,
        "learned_at": _now(),
        "usage": "参考风格与构造语言的分析摘要；不要据此复制他人的坐标、平面、屋顶或房间布局。",
        "identity": {
            "name": meta.get("name", ""), "author": meta.get("author", ""),
            "description": meta.get("description", ""),
        },
        "source": {
            "path": doc["path"], "file_bytes": doc["file_bytes"], "sha256": doc["sha256"],
            "metadata_author": meta.get("author", ""),
        },
        "geometry": {
            "occupied_size": doc["occupied_size"],
            "occupied_bounds": doc["occupied_bounds"],
            "region_count": doc["region_count"],
            "region_sizes": [r["size"] for r in doc["regions"]],
            "total_region_volume": doc["total_volume"],
            "non_air_blocks": doc["non_air_blocks"],
            "density": round(doc["non_air_blocks"] / doc["total_volume"], 6) if doc["total_volume"] else 0,
            "format": doc["format"],
        },
        "palette": {
            "states": len(state_counts), "distinct_block_ids": len(node_counts),
            "top_blocks": top_blocks,
            "top_states": top_states,
            "forms": [
                {"role": role, "count": count, "share": round(count / denom, 4)}
                for role, count in forms.most_common()
            ],
            "material_families": [
                {"family": family, "count": count, "share": round(count / denom, 4)}
                for family, count in families.most_common(20)
            ],
            "accent_colors": [
                {"color": color, "count": count, "share": round(count / denom, 4)}
                for color, count in colors.most_common(15)
            ],
        },
        "vertical": {
            "layer_counts": {str(y): count for y, count in layers_sorted},
            "max_layer_count": max_layer,
            "dense_layers": dense_layers,
            "caveat": "dense_layers 只是每层方块数的相对峰值，不是楼层检测结果。",
        },
        "features": features,
        "observations": observations,
        "limitations": [
            "样式卡只统计非空气方块与少量记录；不包含可用于复刻的坐标图。",
            "材料族与形态是启发式 ID 规则；模组方块、自定义方块和部分新版本方块会落入 other。",
            "预览不在此脚本中生成；需要 Pillow、numpy、官方客户端 jar 与 mc_render。",
            "方块实体 ID 匹配不等于其 NBT 内容完整；不要仅凭样式卡判定机器可运行。",
        ],
        "counts_by_block_id": summary["counts_by_block_id"],
    }
    return profile


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def safe_stem(name: str, sha: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name or "").strip().rstrip(".")
    text = text[:60] or "schematic"
    return f"{text}-{sha[:8]}"


def profile_markdown(profile: dict[str, Any]) -> str:
    ident = profile["identity"]
    source = profile["source"]
    geom = profile["geometry"]
    features = profile["features"]
    size = geom.get("occupied_size") or {}
    lines = [
        "# 投影样式卡 · " + (ident.get("name") or "未命名"),
        "",
        f"- 文件：`{Path(source['path']).name}`",
        f"- 作者（Metadata）：{ident.get('author') or '未填写'}",
        f"- SHA-256：`{source['sha256']}`",
        f"- 实际占用包络：{size.get('x')} × {size.get('y')} × {size.get('z')}（X×Y×Z）",
        f"- 非空气方块：{geom['non_air_blocks']}；方块种类：{profile['palette']['distinct_block_ids']}；状态：{profile['palette']['states']}",
        "",
        "> 用途：学习配色、材料比例、构造语言与功能密度。**不要据此照搬参考设计的坐标、平面、屋顶或房间布局。**",
        "",
        "## 观察摘要", "",
    ]
    lines += [f"- {text}" for text in profile["observations"]]
    lines += ["", "## 主要方块", "", "| 方块 ID | 数量 | 占非空气方块 | 形态归类 | 材料族 |", "|---|---:|---:|---|---|"]
    for row in profile["palette"]["top_blocks"]:
        lines.append(f"| `{row['id']}` | {row['count']} | {row['share'] * 100:.1f}% | {row['form']} | {row['material_family']} |")
    lines += ["", "## 构造形态比例", ""]
    lines += [f"- {r['role']}：{r['count']}（{r['share'] * 100:.1f}%）" for r in profile["palette"]["forms"]]
    lines += ["", "## 功能与关键记录", ""]
    lines += [
        f"- 门方块记录 {features['door_block_records']} 格（约 {features['door_count_est']} 扇双格门）；"
        f"床方块记录 {features['bed_block_records']} 格（约 {features['bed_count_est']} 张床）。",
        f"- 楼梯方块记录 {features['stair_block_records']}；半砖/台阶 {features['slab_block_records']}；"
        f"玻璃/窗格 {features['glass_block_records']}；原木/木板/框架 {features['log_or_frame_block_records']}。",
        f"- 照明方块记录 {features['light_block_records']}；植被记录 {features['vegetation_block_records']}。",
        "- 功能线索：" + ("、".join(features["functional_block_ids"]) or "未识别"),
        "- 方块实体：" + ("、".join(features["block_entity_ids"]) or "无") + f"（{features['tile_entity_entries']} 条记录）",
        f"- 实体记录：{features['entity_entries']}；待执行刻：{features['pending_ticks']}。",
        "",
        "## 限制", "",
    ]
    lines += [f"- {x}" for x in profile["limitations"]]
    lines += ["", "完整数值与各层计数见同目录 JSON 样式卡。", ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    failures = []
    for path in args.files:
        try:
            doc = load_document(path)
            profile = build_profile(doc)
            stem = safe_stem(doc["metadata"].get("name", ""), doc["sha256"])
            json_path = args.out_dir / (stem + ".json")
            md_path = args.out_dir / (stem + ".md")
            json_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
            md_path.write_text(profile_markdown(profile), encoding="utf-8")
            results.append({
                "file": str(path.expanduser().resolve()), "name": doc["metadata"].get("name", ""),
                "author": doc["metadata"].get("author", ""), "sha256": doc["sha256"],
                "size": doc["occupied_size"], "non_air_blocks": doc["non_air_blocks"],
                "distinct_block_ids": profile["palette"]["distinct_block_ids"],
                "top_blocks": profile["palette"]["top_blocks"][:5],
                "top_forms": profile["palette"]["forms"][:5],
                "profile_json": str(json_path.resolve()), "profile_markdown": str(md_path.resolve()),
                "observations": profile["observations"],
            })
        except Exception as exc:
            failures.append({"file": str(path), "error": f"{type(exc).__name__}: {exc}"})
    print(json.dumps({"ok": len(failures) == 0, "schema": SCHEMA, "generator": GENERATOR,
                      "profiles": results, "failures": failures,
                      "out_dir": str(args.out_dir.resolve())},
                     ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"study failed internally: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
