#!/usr/bin/env python3
"""Generic preview renderer for Litematica schematics.

This is a small software renderer for previews, not part of the blueprint
format.  It reads block models/textures out of the official Minecraft client
jar, resolves every blockstate's variant/multipart models, and paints textured
orthographic quads back-to-front.  It is an approximate illustration tool:
custom block entities, entity models, fluid renderers, biome colours and
several special render layers are not implemented by this small engine.

Only files under ``assets/minecraft`` are read from the client jar.  The jar
is never modified.  A non-Minecraft block namespace is reported as skipped.
"""

from __future__ import annotations

import io
import json
import math
import os
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from collections import Counter

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Small 3-D helpers.  Positive JSON rotations follow Minecraft's measured
# Quadrant.fromXYZAngles mapping for the axes relevant here.
# ---------------------------------------------------------------------------


def rx(deg: float) -> np.ndarray:
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, s], [0, -s, c]], dtype=float)


def ry(deg: float) -> np.ndarray:
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]], dtype=float)


def rz(deg: float) -> np.ndarray:
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]], dtype=float)


def axis_rot(axis: str, deg: float) -> np.ndarray:
    return {"x": rx, "y": ry, "z": rz}[axis](deg)


DIR_VECS = {
    "north": np.array([0, 0, -1.0]),
    "south": np.array([0, 0, 1.0]),
    "east": np.array([1.0, 0, 0]),
    "west": np.array([-1.0, 0, 0]),
    "up": np.array([0, 1.0, 0]),
    "down": np.array([0, -1.0, 0]),
}


@dataclass
class Camera:
    width: int
    height: int
    az: float
    el: float
    scale: float
    ox: float
    oy: float

    def __post_init__(self) -> None:
        az, el = math.radians(self.az), math.radians(self.el)
        # Vector pointing from the scene toward the camera.
        self.to_cam = np.array([math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)])
        self.to_cam /= np.linalg.norm(self.to_cam)
        f = -self.to_cam
        r = np.cross(f, np.array([0.0, 1.0, 0.0]))
        r /= np.linalg.norm(r)
        u = np.cross(r, f)
        self.right = r
        self.up = u

    def project(self, pts: np.ndarray) -> np.ndarray:
        x = pts @ self.right
        y = pts @ self.up
        return np.stack([x * self.scale + self.ox, -y * self.scale + self.oy], axis=-1)

    def depth(self, pts: np.ndarray) -> np.ndarray:
        return pts @ self.to_cam

    def fit(self, pts: np.ndarray, margin_x: float, top: float, bottom: float, max_scale: float | None = None) -> "Camera":
        p = np.asarray(pts, dtype=float)
        x = p @ self.right
        y = p @ self.up
        minx, maxx, miny, maxy = float(x.min()), float(x.max()), float(y.min()), float(y.max())
        avail_w = self.width - 2 * margin_x
        avail_h = self.height - top - bottom
        s = min(avail_w / (maxx - minx), avail_h / (maxy - miny))
        if max_scale is not None:
            s = min(s, max_scale)
        self.scale = s
        self.ox = self.width / 2 - (minx + maxx) / 2 * s
        self.oy = top + avail_h / 2 + (miny + maxy) / 2 * s
        return self


# ---------------------------------------------------------------------------
# Vanilla resources
# ---------------------------------------------------------------------------


def find_client_jar(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("MC_CLIENT_JAR"):
        candidates.append(Path(os.environ["MC_CLIENT_JAR"]))
    for p in candidates:
        if p.is_file():
            return p.resolve()
    raise FileNotFoundError(
        "Minecraft client jar not found. Pass --client-jar, set MC_CLIENT_JAR, "
        "or configure clientJar in the plugin."
    )


class Resources:
    def __init__(self, jar_path: Path) -> None:
        self.zip = zipfile.ZipFile(jar_path)
        self.names = set(self.zip.namelist())
        self.model_cache: dict[str, dict] = {}
        self.tex_cache: dict[str, Image.Image] = {}
        self.blockstate_cache: dict[str, dict] = {}
        self.tint_green = (0.61, 0.81, 0.46)  # a warm temperate-biome grass tint

    def blockstate(self, block_id: str) -> dict:
        if not block_id.startswith("minecraft:"):
            raise KeyError(f"non-vanilla namespace: {block_id}")
        bid = block_id.split(":")[-1]
        if bid not in self.blockstate_cache:
            self.blockstate_cache[bid] = json.loads(
                self.zip.read(f"assets/minecraft/blockstates/{bid}.json").decode("utf-8"))
        return self.blockstate_cache[bid]

    @staticmethod
    def _id_parts(identifier: str) -> tuple[str, str]:
        identifier = identifier.split(":")[-1] if identifier.count(":") >= 1 else identifier
        return "minecraft", identifier

    def model(self, identifier: str) -> dict:
        identifier = identifier.replace("minecraft:", "")
        if identifier in self.model_cache:
            return self.model_cache[identifier]
        path = f"assets/minecraft/models/{identifier}.json"
        raw = json.loads(self.zip.read(path).decode("utf-8"))
        parent = raw.get("parent")
        base = {"elements": [], "textures": {}}
        if parent:
            if parent.startswith("builtin/"):
                pass
            else:
                try:
                    base = self.model(parent)
                except KeyError:
                    pass
        merged = {
            "elements": raw.get("elements", base.get("elements", [])),
            "textures": {**base.get("textures", {}), **raw.get("textures", {})},
            "ambientocclusion": raw.get("ambientocclusion", base.get("ambientocclusion", True)),
        }
        self.model_cache[identifier] = merged
        return merged

    def texture(self, ref: str) -> Image.Image:
        if ref not in self.tex_cache:
            p = f"assets/minecraft/textures/{ref}.png"
            if p not in self.names:
                raise KeyError(f"texture missing: {ref}")
            img = Image.open(io.BytesIO(self.zip.read(p))).convert("RGBA")
            # Animated textures are vertical strips.  Use their first frame.
            w, h = img.size
            if h > w and w in (16, 32, 64, 128, 256):
                frame = w
                if h % frame == 0:
                    img = img.crop((0, 0, w, frame))
            elif w > h and h in (16, 32, 64, 128, 256):
                if w % h == 0:
                    img = img.crop((0, 0, h, h))
            self.tex_cache[ref] = img
        return self.tex_cache[ref]


def parse_variant_key(key: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not key:
        return out
    for token in key.split(","):
        if "=" in token:
            k, v = token.split("=", 1)
            out[k] = v
    return out


# Vanilla defaults for properties commonly omitted from compact palettes.
# These affect preview selection only; validation never uses this table.
PROPERTY_DEFAULTS = {
    "facing": "north", "half": "bottom", "hinge": "left", "open": "false",
    "powered": "false", "part": "foot", "shape": "straight", "type": "bottom",
    "axis": "y", "waterlogged": "false", "lit": "false", "hanging": "false",
    "attached": "false", "disarmed": "false", "conditional": "false",
    "signal_fire": "false", "candles": "1", "distance": "7", "persistent": "false",
    "power": "0", "age": "0", "stage": "0", "rotation": "0", "moisture": "0",
    "level": "0", "snowy": "false", "eye": "false", "extended": "false",
}


def condition_matches(when: Any, props: dict[str, str]) -> bool:
    if when is None:
        return True
    if isinstance(when, str):
        when = parse_variant_key(when)
    if not isinstance(when, dict):
        return False
    if "OR" in when:
        return any(condition_matches(c, props) for c in when["OR"])
    if "AND" in when:
        return all(condition_matches(c, props) for c in when["AND"])
    for k, v in when.items():
        actual = props.get(k, PROPERTY_DEFAULTS.get(k, "false"))
        if isinstance(v, list):
            if actual not in [str(x) for x in v]:
                return False
        else:
            # Vanilla multipart conditions may offer alternatives with '|'
            # (e.g. flower_amount: "2|3|4" on pink petals).
            expected = str(v).lower() if isinstance(v, bool) else str(v)
            if actual not in expected.split("|"):
                return False
    return True


def select_model_applies(bs: dict, props: dict[str, str]) -> list[dict]:
    if "variants" in bs:
        variants = bs["variants"]
        if isinstance(variants, list):
            variants = variants[0]
        model_keys: set[str] = set()
        for key in variants:
            model_keys.update(parse_variant_key(key))
        for key, apply in variants.items():
            vp = parse_variant_key(key)
            # Every supplied prop that this block models must occur in the key
            # with the requested value.  Props that the model does not use
            # (waterlogged, distance, ...) are ignored.
            if any(k in model_keys and k not in vp for k in props):
                continue
            if any(vp[k] != v for k, v in props.items() if k in vp):
                continue
            if isinstance(apply, list):
                return [apply[0]] if apply else []
            return [apply]
        raise KeyError(f"no variant for {props}: {list(variants)[:6]}")
    if "multipart" in bs:
        out: list[dict] = []
        for part in bs["multipart"]:
            if condition_matches(part.get("when"), props):
                ap = part["apply"]
                out += ap if isinstance(ap, list) else [ap]
        return out
    raise KeyError("unsupported blockstate JSON")


@dataclass
class RawFace:
    points: np.ndarray      # (4,3) in world coords, TL TR BR BL
    uv: tuple[float, float, float, float]
    texture_ref: str        # "block/xyz"
    normal: np.ndarray      # world normal
    tintindex: int | None
    brightness_override: str | None
    tag: str = ""


FACE_DIRS = ("north", "south", "east", "west", "up", "down")


def quad_for_face(direction: str, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    fx, fy, fz = lo
    tx, ty, tz = hi
    if direction == "north":
        pts = [(fx, ty, fz), (tx, ty, fz), (tx, fy, fz), (fx, fy, fz)]
    elif direction == "south":
        pts = [(fx, ty, tz), (tx, ty, tz), (tx, fy, tz), (fx, fy, tz)]
    elif direction == "east":
        pts = [(tx, ty, fz), (tx, ty, tz), (tx, fy, tz), (tx, fy, fz)]
    elif direction == "west":
        pts = [(fx, ty, tz), (fx, ty, fz), (fx, fy, fz), (fx, fy, tz)]
    elif direction == "up":
        pts = [(fx, ty, fz), (tx, ty, fz), (tx, ty, tz), (fx, ty, tz)]
    elif direction == "down":
        pts = [(fx, fy, tz), (tx, fy, tz), (tx, fy, fz), (fx, fy, fz)]
    else:
        raise ValueError(direction)
    return np.asarray(pts, dtype=float)


def resolve_texture_ref(ref: str, textures: dict[str, str]) -> str:
    seen = 0
    if isinstance(ref, dict):
        ref = ref.get("sprite", "#missing")
    while ref.startswith("#"):
        if seen > 20:
            raise ValueError("texture reference cycle")
        key = ref[1:]
        if key not in textures:
            raise KeyError(f"unresolved texture reference {ref}")
        ref = textures[key]
        if isinstance(ref, dict):
            ref = ref.get("sprite", "#missing")
        seen += 1
    return ref.replace("minecraft:", "")


def raw_faces_for_state(res: Resources, block_name: str, props: dict[str, str], origin: tuple[int, int, int],
                        tag: str = "") -> list[RawFace]:
    bs = res.blockstate(block_name)
    applies = select_model_applies(bs, props)
    ox, oy, oz = origin
    out: list[RawFace] = []
    for ap in applies:
        model_id = ap["model"]
        m = res.model(model_id)
        textures = m["textures"]
        rot_x = float(ap.get("x", 0.0))
        rot_y = float(ap.get("y", 0.0))
        # Measured against Minecraft's Quadrant.fromXYZAngles: Y is applied
        # after X for the (x=90,y=90) log case.
        rb = ry(rot_y) @ rx(rot_x)
        for element in m["elements"]:
            if "rotation" in element:
                r = element["rotation"]
                # Only the simple angle/pivot form is needed here.
                R_elem = axis_rot(r.get("axis", "y"), float(r.get("angle", 0)))
                pivot = np.asarray(r.get("origin", [8, 8, 8]), dtype=float)
            else:
                R_elem = np.eye(3)
                pivot = np.zeros(3)
            lo = np.asarray(element["from"], dtype=float)
            hi = np.asarray(element["to"], dtype=float)
            for direction, face in element.get("faces", {}).items():
                if direction not in FACE_DIRS:
                    continue
                pts_model = quad_for_face(direction, lo, hi)
                pts_model = (pts_model - pivot) @ R_elem.T + pivot
                pts_centered = pts_model - 8.0
                pts_world_block = pts_centered @ rb.T + 8.0
                pts_world_block = pts_world_block / 16.0 + np.array([ox, oy, oz], dtype=float)
                normal_m = DIR_VECS[direction] @ R_elem.T
                normal_w = normal_m @ rb.T
                normal_w = normal_w / (np.linalg.norm(normal_w) or 1.0)
                uv = face.get("uv")
                if uv is None:
                    # Reasonable default: use the whole texture.  All models
                    # where region cropping matters in this build specify uv.
                    uv = (0, 0, 16, 16)
                try:
                    tex_ref = resolve_texture_ref(face.get("texture", "#missing"), textures)
                except KeyError:
                    continue
                out.append(RawFace(
                    points=pts_world_block,
                    uv=tuple(float(x) for x in uv),  # type: ignore[arg-type]
                    texture_ref=tex_ref,
                    normal=normal_w,
                    tintindex=face.get("tintindex"),
                    brightness_override=face.get("shade_direction_override"),
                    tag=tag,
                ))
    return out


# ---------------------------------------------------------------------------
# The raster stage
# ---------------------------------------------------------------------------


BRIGHTNESS = {
    "up": 1.02,
    "south": 0.86,
    "east": 0.73,
    "west": 0.70,
    "north": 0.64,
    "down": 0.47,
}


def dominant_direction(normal: np.ndarray) -> str:
    k = int(np.argmax(np.abs(normal)))
    axis = "xyz"[k]
    return {
        ("x", 1): "east", ("x", -1): "west",
        ("y", 1): "up", ("y", -1): "down",
        ("z", 1): "south", ("z", -1): "north",
    }[(axis, 1 if normal[k] >= 0 else -1)]


class Renderer:
    def __init__(self, res: Resources, cam: Camera, background: tuple[int, int, int, int] = (243, 238, 226, 255)) -> None:
        self.res = res
        self.cam = cam
        self.canvas = Image.new("RGBA", (cam.width, cam.height), background)
        self.texture_variant_cache: dict[tuple, Image.Image] = {}
        self.drawn = 0
        self.skipped_faces = 0

    def _texture_variant(self, ref: str, direction: str, brightness: float, tintindex: int | None) -> Image.Image:
        key = (ref, direction, round(brightness, 3), tintindex)
        if key in self.texture_variant_cache:
            return self.texture_variant_cache[key]
        img = self.res.texture(ref).copy()
        if tintindex is not None:
            r, g, b, a = img.split()
            tr, tg, tb = self.res.tint_green
            # Cherry leaves keep their baked pink texture; their in-game
            # block colour is white, so do not apply the temperate-grass
            # green multiplier used for the oak restoration's hedges.
            if "cherry_leaves" in ref:
                tr, tg, tb = (1.0, 1.0, 1.0)
            # A few common non-foliage tint layers.  This is a presentation
            # approximation, not a biome/block-colour simulation.
            elif ref.startswith("block/water"):
                tr, tg, tb = (0.38, 0.56, 1.0)
            elif "redstone" in ref:
                tr, tg, tb = (0.9, 0.16, 0.12)
            r = r.point(lambda x: int(x * tr))
            g = g.point(lambda x: int(x * tg))
            b = b.point(lambda x: int(x * tb))
            img = Image.merge("RGBA", (r, g, b, a))
        r, g, b, a = img.split()
        # Slight warm/cool tint follows the face orientation for a sunlit feel.
        warmth = {"up": (1.045, 1.015, 0.95), "south": (1.02, 0.995, 0.94),
                  "east": (0.97, 0.99, 1.0), "west": (1.0, 0.985, 0.95),
                  "north": (0.95, 0.975, 0.99), "down": (0.94, 0.95, 1.0)}[direction]
        r = r.point(lambda x: min(255, int(x * brightness * warmth[0])))
        g = g.point(lambda x: min(255, int(x * brightness * warmth[1])))
        b = b.point(lambda x: min(255, int(x * brightness * warmth[2])))
        img = Image.merge("RGBA", (r, g, b, a))
        self.texture_variant_cache[key] = img
        return img

    def draw(self, faces: list[RawFace]) -> None:
        cam = self.cam
        W, H = cam.width, cam.height
        visible: list[tuple[float, RawFace, np.ndarray]] = []
        for f in faces:
            if float(f.normal @ cam.to_cam) <= 1e-7:
                continue
            center_depth = float(f.points.mean(axis=0) @ cam.to_cam)
            visible.append((center_depth, f, cam.project(f.points)))
        visible.sort(key=lambda t: t[0])  # far to near
        for depth, f, p2 in visible:
            x0 = max(0, int(math.floor(p2[:, 0].min())) - 1)
            x1 = min(W, int(math.ceil(p2[:, 0].max())) + 2)
            y0 = max(0, int(math.floor(p2[:, 1].min())) - 1)
            y1 = min(H, int(math.ceil(p2[:, 1].max())) + 2)
            if x1 <= x0 or y1 <= y0:
                continue
            bw, bh = x1 - x0, y1 - y0
            p = p2 - np.array([x0, y0], dtype=float)
            # Quad -> screen affine: dest = P0 + u*(P1-P0) + v*(P3-P0)
            ex = p[1] - p[0]
            ey = p[3] - p[0]
            M = np.array([[ex[0], ey[0]], [ex[1], ey[1]]], dtype=float)
            det = M[0, 0] * M[1, 1] - M[0, 1] * M[1, 0]
            if abs(det) < 1e-8:
                continue
            invM = np.array([[M[1, 1], -M[0, 1]], [-M[1, 0], M[0, 0]]], dtype=float) / det
            try:
                tex = self._texture_variant(
                    f.texture_ref,
                    f.brightness_override or dominant_direction(f.normal),
                    BRIGHTNESS[f.brightness_override or dominant_direction(f.normal)],
                    f.tintindex,
                )
            except Exception:
                self.skipped_faces += 1
                continue
            tw, th = tex.size
            u1, v1, u2, v2 = f.uv
            su = (u2 - u1) / 16.0 * tw
            sv = (v2 - v1) / 16.0 * th
            c_u = u1 / 16.0 * tw
            c_v = v1 / 16.0 * th
            # dest->uv is invM*(dest-p0); uv->src is linear.
            a = invM[0, 0] * su
            b = invM[0, 1] * su
            c = c_u - a * p[0, 0] - b * p[0, 1]
            d = invM[1, 0] * sv
            e = invM[1, 1] * sv
            ff = c_v - d * p[0, 0] - e * p[0, 1]
            try:
                tile = tex.transform((bw, bh), Image.Transform.AFFINE, (a, b, c, d, e, ff),
                                     resample=Image.Resampling.BILINEAR)
            except Exception:
                continue
            # Polygon mask in local bbox coordinates.
            mask = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(mask).polygon([(float(px), float(py)) for px, py in p], fill=255)
            alpha = ImageChops.multiply(tile.getchannel("A"), mask)
            # Premultiplied-ish alpha compositing is handled by Pillow.
            tile.putalpha(alpha)
            self.canvas.alpha_composite(tile, (x0, y0))
            self.drawn += 1


# ---------------------------------------------------------------------------
# Scene preparation and a generic diorama base
# ---------------------------------------------------------------------------


def terrain_pad(blocks: dict[tuple[int, int, int], Any], margin_x: int = 3,
                depth: int = 3) -> dict[tuple[int, int, int], Any]:
    """Add a preview-only grass/dirt plinth below the lowest blueprint block.

    The plinth is never written back to a schematic.  It is placed one block
    below the lowest occupied level, so it cannot hide a floor at the current
    minimum Y.  It is a presentation aid, not a terrain reconstruction.
    """
    if not blocks:
        return {}
    out = dict(blocks)
    minx = min(x for x, _y, _z in blocks)
    maxx = max(x for x, _y, _z in blocks)
    miny = min(y for _x, y, _z in blocks)
    minz = min(z for _x, _y, z in blocks)
    maxz = max(z for _x, _y, z in blocks)
    ground_y = miny - 1
    for x in range(minx - margin_x, maxx + margin_x + 1):
        for z in range(minz - margin_x, maxz + margin_x + 1):
            if (x, ground_y, z) not in out:
                out[(x, ground_y, z)] = ("minecraft:grass_block", ())
            for y in range(ground_y - depth, ground_y):
                out[(x, y, z)] = ("minecraft:dirt", ())
    return out


def _skip_reason(exc: Exception) -> str:
    text = str(exc).replace("\n", " ").strip()
    return f"{type(exc).__name__}: {text}"[:240]


def prepare_faces(res: Resources, blocks: dict[tuple[int, int, int], Any],
                  skipped: Counter | None = None) -> list[RawFace]:
    """Resolve block models, collecting states the small renderer cannot draw."""
    faces: list[RawFace] = []
    for (x, y, z), st in blocks.items():
        name, props_tuple = st
        if name in {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}:
            continue
        key = (name, tuple(props_tuple))
        if not name.startswith("minecraft:"):
            if skipped is not None:
                skipped[(key, "non-vanilla or modded namespace")] += 1
            continue
        try:
            produced = raw_faces_for_state(res, name, dict(props_tuple), (x, y, z))
        except Exception as exc:
            if skipped is not None:
                skipped[(key, _skip_reason(exc))] += 1
            continue
        if not produced:
            if skipped is not None:
                skipped[(key, "model produced no geometry (entity/fluid/special renderer or unmatched state)")] += 1
            continue
        faces += produced
    return faces


def render_scene(blocks: dict[tuple[int, int, int], Any], res: Resources, *,
                 width: int, height: int, az: float, el: float,
                 margin_x: float = 90, top: float = 130, bottom: float = 90,
                 max_scale: float | None = None, background=(243, 238, 226, 255),
                 supersample: int = 2, skipped: Counter | None = None,
                 stats: dict | None = None) -> Image.Image:
    W, H = width * supersample, height * supersample
    cam = Camera(W, H, az, el, 1.0, 0.0, 0.0)
    pts = world_probe_points(blocks)
    if len(pts) == 0:
        raise ValueError("nothing to render: no non-air blocks")
    cam.fit(pts, margin_x * supersample, top * supersample, bottom * supersample,
            None if max_scale is None else max_scale * supersample)
    t0 = time.time()
    faces = prepare_faces(res, blocks, skipped)
    print(f"  scene: {len(blocks)} blocks -> {len(faces)} model faces; "
          f"scale={cam.scale:.2f}px/block (SS {supersample}x)", file=__import__("sys").stderr)
    rend = Renderer(res, cam, background)
    rend.draw(faces)
    print(f"  rasterized {rend.drawn} front-facing faces in {time.time()-t0:.1f}s",
          file=__import__("sys").stderr)
    if stats is not None:
        stats.update({
            "faces_total": len(faces),
            "faces_drawn": rend.drawn,
            "faces_skipped_during_raster": rend.skipped_faces,
            "scale_px_per_block": round(cam.scale / max(1, supersample), 3),
            "viewport": [width, height],
            "supersample": supersample,
        })
    img = rend.canvas
    if supersample != 1:
        img = img.resize((width, height), Image.Resampling.LANCZOS)
    return img.convert("RGB") if background[3] == 255 else img.convert("RGBA")


def world_probe_points(blocks: dict[tuple[int, int, int], Any]) -> np.ndarray:
    pts = []
    for x, y, z in blocks:
        pts.append((x, y, z))
        pts.append((x + 1, y + 1, z + 1))
    return np.asarray(pts, dtype=float)


def fit_camera(blocks: dict[tuple[int, int, int], Any], W: int, H: int,
               az: float, el: float, margin_x: float = 90, top: float = 130,
               bottom: float = 90, max_scale: float | None = None) -> Camera:
    cam = Camera(W, H, az, el, 1.0, 0.0, 0.0)
    cam.fit(world_probe_points(blocks), margin_x, top, bottom, max_scale)
    return cam


# ---------------------------------------------------------------------------
