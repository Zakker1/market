"""Ray-traced film for the top block of the home page (Blender Cycles, no graphics card needed).

The goods of hero3d.js float at both edges among satin ribbons with the қошқар мүйіз embroidered in gold; the middle
stays dark for the text. The loop is seamless: everything moves on whole periods of LOOP seconds.

    python -m venv v && v/bin/pip install bpy pillow numpy
    v/bin/python tools/hero_film.py frames OUT_DIR [first last step]     (resumes: finished frames are skipped)
    v/bin/python tools/hero_film.py encode OUT_DIR
"""

import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "backend" / "app" / "static"
MODELS = STATIC / "models" / "hero"
W, H, FPS, LOOP = 1920, 864, 30, 12
BAND = 0.25  # share of the width rendered at each edge; the middle is only the backdrop
SAMPLES = 24
DIST, HH = 21.0, 3.75  # camera distance and half of the visible height at z = 0
HW = HH * W / H
TAU = math.pi * 2

# id, x and y on the screen (0..1 from the top left), depth, size (share of the width), resting turn (deg: x, y, z),
# sway (deg), phase. The first six are in focus, the rest are small and soft behind them.
GOODS = [
    ("camera_01", .041, .285, .3, .096, (14, 28, 0), 24, .0),
    ("materialsvariantsshoe", .047, .515, .8, .086, (20, 22, 10), 28, .37),
    ("gamepad", .037, .735, .6, .088, (52, 16, -10), 20, .71),
    ("sheenchair", .944, .275, .3, .090, (14, -32, 0), 26, .18),
    ("ukulele_01", .953, .515, .7, .112, (0, -18, -24), 24, .55),
    ("vintage_electric_kettle", .952, .745, .4, .092, (12, 25, 0), 24, .86),
    ("classic_laptop", .128, .20, -6, .085, (20, 30, 0), 22, .45),
    ("binoculars", .135, .80, -6, .070, (30, -25, 0), 26, .10),
    ("boombox", .875, .13, -6, .080, (12, -25, 0), 22, .62),
    ("glamvelvetsofa", .872, .87, -6, .090, (16, 28, 0), 22, .28),
]
# ribbon centre lines on the screen (x may leave the frame), width, depth, colour, phase
RIBBONS = [
    (((-.05, -.10), (.095, .20), (.018, .50), (.100, .78), (-.03, 1.12)), .74, -1.5, "teal", 0),
    (((1.05, 1.10), (.900, .80), (.980, .50), (.893, .22), (1.03, -.12)), .74, -1.5, "violet", 3),
]


# ---------- drawings ----------
def bezier(p0, p1, p2, p3, n=60):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = map(np.array, (p0, p1, p2, p3))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t**2 * p2 + t**3 * p3


def ornament(path: Path) -> None:
    """White on black: the same horn pair as in hero3d.js, two edge lines and diamonds; tiles along x."""
    w, h, u = 2048, 512, 2
    im = Image.new("L", (w * u, h * u))
    d = ImageDraw.Draw(im)

    def dot(x, y, r):
        d.ellipse([(x - r) * u, (y - r) * u, (x + r) * u, (y + r) * u], fill=255)

    s = 330
    for cx, flip in ((512, 1), (1536, -1)):
        lines = [np.linspace((0, .5), (0, .05), 40)]
        for k in (1, -1):
            lines += [bezier((0, .05), (0, -.38), (k * .58, -.48), (k * .58, -.05)),
                      bezier((k * .58, -.05), (k * .58, .3), (k * .22, .3), (k * .22, .04)),
                      bezier((k * .22, .04), (k * .22, -.13), (k * .42, -.13), (k * .41, .02)),
                      bezier((0, .36), (k * .1, .26), (k * .34, .27), (k * .33, .44)),
                      bezier((k * .33, .44), (k * .32, .53), (k * .2, .53), (k * .2, .45))]
        for ln in lines:
            for x, y in ln:
                dot(cx + x * s, h / 2 + y * s * flip, 12)
    for y in (34, 58, h - 34, h - 58):
        r = 6 if y in (34, h - 34) else 2.5
        d.rectangle([0, (y - r) * u, w * u, (y + r) * u], fill=255)
    for x in (0, 1024, 2048):
        d.polygon([((x + a) * u, (h / 2 + b) * u) for a, b in ((0, -62), (42, 0), (0, 62), (-42, 0))], fill=255)
    im.resize((w, h), Image.LANCZOS).save(path)


def backdrop() -> np.ndarray:
    """Night-blue hero with the brand glows, float 0..255 with fine grain against banding."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = x / W, y / H
    img = np.empty((H, W, 3), np.float32)
    img[:] = (11, 21, 48)

    def glow(cx, cy, rx, ry, col, k):
        r = np.sqrt(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2)
        a = k * np.clip(1 - r, 0, 1) ** 2 * (1 + 2 * np.clip(r, 0, 1))
        img[:] += a[..., None] * (np.array(col, np.float32) - img)

    glow(.02, .22, .30, .95, (0, 137, 176), .50)
    glow(.98, .42, .30, 1.0, (91, 61, 245), .38)
    glow(.05, 1.02, .22, .55, (255, 176, 32), .16)
    glow(.96, -.02, .22, .5, (0, 194, 224), .22)
    glow(.45, 1.12, .30, .5, (255, 176, 32), .26)
    return img + np.random.default_rng(1).normal(0, .8, (H, W, 1)).astype(np.float32)


def sparks(t: float) -> np.ndarray:
    """Soft gold and cyan points that rise along the edges; added on top of the picture."""
    rng = np.random.default_rng(7)
    out = np.zeros((H, W, 3), np.float32)
    for i in range(64):
        side, u, y0, p = i % 2, rng.random() ** 1.5, rng.random(), rng.random() * TAU
        big = i % 8 == 0
        r = rng.uniform(9, 20) if big else rng.uniform(1.6, 3.6)
        x = u * .17 + .004 * math.sin(TAU * t / LOOP + p)
        x = (x if side == 0 else 1 - x) * W
        y = (1.1 - (y0 + t / LOOP) % 1 * 1.2) * H
        k = (.13 if big else .8) * (.6 + .4 * math.sin(TAU * t / LOOP * (2 + i % 2) + p)) * (1 - u * .6)
        x0, x1, y1, y2 = (int(max(0, x - r - 1)), int(min(W, x + r + 2)), int(max(0, y - r - 1)), int(min(H, y + r + 2)))
        if x1 <= x0 or y2 <= y1:
            continue
        gy, gx = np.mgrid[y1:y2, x0:x1]
        d = np.hypot(gx - x, gy - y) / r
        a = np.clip((1 - d) * 5, 0, 1) if big else np.clip(1 - d, 0, 1) ** 2
        out[y1:y2, x0:x1] += (a * k)[..., None] * np.array((255, 206, 96) if i % 3 else (140, 233, 255), np.float32)
    return out


# ---------- scene ----------
def world(x, y, z):
    """Screen point (0..1) at depth z to scene coordinates; the camera looks along -Z, Y is up."""
    k = (DIST - z) / DIST
    return np.array(((x * 2 - 1) * HW * k, (1 - y * 2) * HH * k, z))


class Scene:
    def __init__(self, tmp: Path, scale: int = 100):
        import bpy
        from mathutils import Matrix, Vector
        self.bpy, self.Matrix, self.Vector = bpy, Matrix, Vector
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = self.sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        c = sc.cycles
        c.device, c.samples, c.use_adaptive_sampling, c.adaptive_threshold = "CPU", SAMPLES, True, .03
        c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 5, 2, 3, 3
        c.caustics_reflective = c.caustics_refractive = False
        c.sample_clamp_indirect = 4
        c.seed, c.use_animated_seed = 3, False
        r = sc.render
        r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, scale
        r.film_transparent = r.use_persistent_data = True
        r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGBA"
        r.image_settings.compression = 15
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = .35

        cam = bpy.data.cameras.new("cam")
        cam.sensor_width, cam.lens = 36, 36 * DIST / (2 * HW)
        cam.dof.use_dof, cam.dof.focus_distance, cam.dof.aperture_fstop = True, DIST - .4, cam.lens / 1000 / .55
        self.cam = bpy.data.objects.new("cam", cam)
        self.cam.location = (0, 0, DIST)
        sc.collection.objects.link(self.cam)
        sc.camera = self.cam

        self._world()
        for loc, at, size, watts, col in (
            ((-9, 7, 9), (-7, 0, 0), 3, 800, (1, .95, .88)),        # key, left goods
            ((9, 7, 9), (7, 0, 0), 3, 800, (1, .95, .88)),          # key, right goods
            ((-13, 1, -5), (-7, 0, 0), 4, 900, (.10, .75, 1)),      # cyan edge light
            ((13, 1, -5), (7, 0, 0), 4, 900, (.45, .28, 1)),        # violet edge light
            ((-3, 5, -6), (-7, 0, 0), 3, 520, (1, .72, .28)),       # gold edge light from inside
            ((3, 5, -6), (7, 0, 0), 3, 520, (1, .72, .28)),
        ):
            self._light(loc, at, size, watts, col)
        ornament(tmp / f"ornament{os.getpid()}.png")
        self.orn = bpy.data.images.load(str(tmp / f"ornament{os.getpid()}.png"))
        self.orn.colorspace_settings.name = "Non-Color"
        self.goods = [self._good(*g) for g in GOODS]
        self.ribbons = [self._ribbon(*r) for r in RIBBONS]

    def _world(self):
        w = self.bpy.data.worlds.new("w")
        self.sc.world = w
        if hasattr(w, "use_nodes"):
            w.use_nodes = True
        n, ln = w.node_tree.nodes, w.node_tree.links
        bg = next(x for x in n if x.type == "BACKGROUND")
        co, sep, ramp = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
        ln.new(co.outputs["Generated"], sep.inputs[0])
        ln.new(sep.outputs["Y"], ramp.inputs[0])
        ln.new(ramp.outputs[0], bg.inputs[0])
        e = ramp.color_ramp.elements
        e[0].position, e[0].color = 0, (.03, .05, .14, 1)
        e[1].position, e[1].color = .9, (.75, .85, 1, 1)
        bg.inputs[1].default_value = .55

    def _light(self, loc, at, size, watts, col):
        d = self.bpy.data.lights.new("l", "AREA")
        d.shape, d.size, d.energy, d.color = "DISK", size, watts, col
        o = self.bpy.data.objects.new("l", d)
        o.location = loc
        o.rotation_euler = (self.Vector(at) - self.Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        self.sc.collection.objects.link(o)

    def _good(self, name, x, y, z, size, rest, sway, phase):
        bpy = self.bpy
        bpy.ops.object.select_all(action="DESELECT")
        bpy.ops.import_scene.gltf(filepath=str(MODELS / f"{name}.glb"))
        objs = list(bpy.context.selected_objects)
        if name == "gamepad":
            self._cut_cable(next(o for o in objs if o.type == "MESH"))
        bpy.context.view_layer.update()
        pts = np.concatenate([np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices])
                              for o in objs if o.type == "MESH"])
        # the importer turns models Z-up; back to Y-up, the way they stand in hero3d.js
        up = self.Matrix.Rotation(-math.pi / 2, 4, "X")
        pts = pts @ np.array(up.to_3x3()).T
        lo, hi = pts.min(0), pts.max(0)
        d = sorted(hi - lo)
        k = size * 2 * HW * (DIST - z) / DIST / (.6 * d[2] + .4 * d[1])
        root = bpy.data.objects.new(name, None)
        self.sc.collection.objects.link(root)
        fit = self.Matrix.Scale(k, 4) @ self.Matrix.Translation(-(lo + hi) / 2) @ up
        for o in objs:
            if o.parent is None:
                m = o.matrix_world.copy()
                o.parent = root
                o.matrix_parent_inverse = self.Matrix.Identity(4)
                o.matrix_basis = fit @ m
            if o.type == "MESH":
                for p in o.data.polygons:
                    p.use_smooth = True
        return root, (x, y, z), rest, sway, phase

    def _cut_cable(self, o):
        """The long cable made the pad itself tiny: keep only the parts that belong to the body."""
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        left, parts = set(bm.verts), []
        while left:
            todo, part = [left.pop()], []
            while todo:
                v = todo.pop()
                part.append(v)
                for e in v.link_edges:
                    w = e.other_vert(v)
                    if w in left:
                        left.remove(w)
                        todo.append(w)
            parts.append(part)
        cable = [v for part in parts if max(v.co.y for v in part) > -.6 for v in part]
        assert 0 < len(cable) < len(bm.verts), "gamepad.glb changed"
        bmesh.ops.delete(bm, geom=cable, context="VERTS")
        bm.to_mesh(o.data)
        bm.free()

    def _ribbon(self, pts, width, z, colour, phase):
        bpy = self.bpy
        n, m = 260, 9
        me = bpy.data.meshes.new("ribbon")
        faces = [(i * m + j, i * m + j + 1, (i + 1) * m + j + 1, (i + 1) * m + j) for i in range(n - 1) for j in range(m - 1)]
        me.from_pydata([(0, 0, 0)] * (n * m), [], faces)
        me.uv_layers.new()
        me.polygons.foreach_set("use_smooth", [True] * len(faces))
        o = bpy.data.objects.new("ribbon", me)
        self.sc.collection.objects.link(o)
        mat = bpy.data.materials.new("satin")
        if hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        nt = mat.node_tree
        p = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
        tex, mix, rough = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeMix"), nt.nodes.new("ShaderNodeMapRange")
        tex.image, mix.data_type = self.orn, "RGBA"
        sock = {s.identifier: s for s in mix.inputs}
        cloth = {"teal": (.004, .17, .25, 1), "violet": (.075, .035, .36, 1)}[colour]
        sock["A_Color"].default_value, sock["B_Color"].default_value = cloth, (1, .55, .10, 1)
        nt.links.new(tex.outputs[0], sock["Factor_Float"])
        nt.links.new(next(s for s in mix.outputs if s.identifier == "Result_Color"), p.inputs["Base Color"])
        metal = nt.nodes.new("ShaderNodeMapRange")
        metal.inputs["To Max"].default_value = .65  # pure metal turned grey between the lamps
        nt.links.new(tex.outputs[0], metal.inputs["Value"])
        nt.links.new(metal.outputs[0], p.inputs["Metallic"])
        rough.inputs["To Min"].default_value, rough.inputs["To Max"].default_value = .42, .28
        nt.links.new(tex.outputs[0], rough.inputs["Value"])
        nt.links.new(rough.outputs[0], p.inputs["Roughness"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .5, .02
        nt.links.new(tex.outputs[0], bump.inputs["Height"])
        nt.links.new(bump.outputs[0], p.inputs["Normal"])
        p.inputs["Sheen Weight"].default_value = .5
        p.inputs["Anisotropic"].default_value = .5
        me.materials.append(mat)
        loops = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", loops)
        return me, pts, width, z, phase, n, m, loops

    def pose(self, t):
        ph = TAU * t / LOOP
        self.cam.location = (.22 * math.sin(ph), .12 * math.sin(2 * ph), DIST)
        self.cam.rotation_euler = (-.12 * math.sin(2 * ph) / DIST, .22 * math.sin(ph) / DIST, 0)
        for root, (x, y, z), rest, sway, p in self.goods:
            q = ph + p * TAU
            root.location = world(x + .0035 * math.sin(q + 1), y + .016 * math.sin(q), z)
            a = [math.radians(v) for v in rest]
            a[0] += .10 * math.sin(q + .8)
            a[1] += math.radians(sway) * math.sin(q + 2)
            a[2] += .07 * math.sin(q + 1.7)
            R = self.Matrix.Rotation
            root.rotation_euler = (R(a[2], 3, "Z") @ R(a[0], 3, "X") @ R(a[1], 3, "Y")).to_euler()
        for me, pts, width, z, p, n, m, loops in self.ribbons:
            ctl = np.array([world(x + .006 * math.sin(ph + j * 1.3 + p), y + .012 * math.cos(ph + j * 1.1 + p),
                                  z + .35 * math.sin(ph + j + p)) for j, (x, y) in enumerate(pts)])
            P = spline(ctl, n)
            T = np.gradient(P, axis=0)
            T /= np.linalg.norm(T, axis=1)[:, None]
            N = np.cross(T, (0, 0, 1))
            N /= np.linalg.norm(N, axis=1)[:, None]
            B = np.cross(T, N)
            s = np.linspace(0, 1, n)
            a = (.62 * np.sin(TAU * s * 1.5 + ph + p))[:, None]
            side, face = N * np.cos(a) + B * np.sin(a), B * np.cos(a) - N * np.sin(a)
            v = np.linspace(-.5, .5, m)
            curl = .10 * (4 * v * v) * width  # the edges bend towards the viewer a little
            co = P[:, None] + side[:, None] * (v * width)[None, :, None] - face[:, None] * curl[None, :, None]
            me.vertices.foreach_set("co", co.astype(np.float32).ravel())
            length = 11.0  # fixed, so the pattern does not breathe with the curve
            uv = np.empty((n, m, 2), np.float32)
            uv[..., 0] = (s * round(length / (width * 4)) - t / LOOP)[:, None]
            uv[..., 1] = v + .5
            me.uv_layers[0].data.foreach_set("uv", uv.reshape(-1, 2)[loops].ravel())
            me.update()

    def render(self, path, x0, x1):
        r = self.sc.render
        r.use_border, r.use_crop_to_border = True, False
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = x0, x1, 0, 1
        r.filepath = str(path)
        self.bpy.ops.render.render(write_still=True)


def spline(p, n):
    """Points at equal distances along a Catmull-Rom curve."""
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, 120, endpoint=False)[:, None]
    c = np.vstack([.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3)
                   for a, b, c, d in zip(q, q[1:], q[2:], q[3:], strict=False)] + [p[-1:]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    return np.column_stack([np.interp(np.linspace(0, s[-1], n), s, c[:, k]) for k in range(3)])


def fade() -> np.ndarray:
    """The scene melts into the backdrop towards the text."""
    x = np.minimum(np.linspace(0, 1, W), np.linspace(1, 0, W))
    k = np.clip((x - .06) / (BAND - .04 - .06), 0, 1)
    return (1 - k * k * (3 - 2 * k)).astype(np.float32)[None, :, None]


def compose(layers, back, mask, t) -> Image.Image:
    img = back.copy()
    for im in layers:
        a = np.asarray(im.resize((W, H)) if im.size != (W, H) else im, np.float32)
        al = a[..., 3:] / 255 * mask
        img = img * (1 - al) + a[..., :3] * al
        # bloom: bright metal glows softly
        hot = Image.fromarray((np.clip(a[..., :3] - 170, 0, 85) * 3 * al).astype(np.uint8)).resize((W // 4, H // 4))
        img += np.asarray(hot.filter(ImageFilter.GaussianBlur(7)).resize((W, H), Image.BILINEAR), np.float32) * .22
    return Image.fromarray(np.clip(img + sparks(t), 0, 255).astype(np.uint8))


def frames(out: Path, first=0, last=FPS * LOOP, step=1, scale=100) -> None:
    out.mkdir(parents=True, exist_ok=True)
    sc, back, mask = Scene(out, scale), backdrop(), fade()
    for i in range(first, last, step):
        dst = out / f"f{i:04}.png"
        if dst.exists():
            continue
        t = i / FPS
        sc.pose(t)
        layers = []
        for x0, x1 in ((0, BAND), (1 - BAND, 1)):
            sc.render(out / f"band{first}.png", x0, x1)
            layers.append(Image.open(out / f"band{first}.png").convert("RGBA"))
            layers[-1].load()
        part = dst.with_suffix(".part")
        compose(layers, back, mask, t).save(part, "PNG", compress_level=1)
        part.rename(dst)


def encode(out: Path) -> None:
    """hero-film: full size for ordinary computers; hero-loop: small and 15 frames a second for old ones."""
    assert len(list(out.glob("f*.png"))) == FPS * LOOP, "not all frames are rendered"
    dst = STATIC / "video"
    small = "fps=15,scale=1366:616:flags=lanczos,format=yuv420p"
    x264 = ["-c:v", "libx264", "-preset", "slow", "-movflags", "+faststart", "-colorspace", "bt709"]
    for name, vf, codec in (
        ("hero-film.mp4", "format=yuv420p", [*x264, "-profile:v", "high", "-crf", "24"]),
        ("hero-loop.mp4", small, [*x264, "-profile:v", "main", "-crf", "26"]),
        ("hero-loop.webm", small, ["-c:v", "libvpx", "-crf", "24", "-b:v", "900k"]),
    ):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(out / "f%04d.png"),
                        "-vf", vf, *codec, str(dst / name)], check=True)
        print(name, f"{(dst / name).stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    if sys.argv[1] == "frames":
        frames(Path(sys.argv[2]), *map(int, sys.argv[3:]))
    else:
        encode(Path(sys.argv[2]))
