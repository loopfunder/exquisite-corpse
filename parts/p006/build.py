"""Procedural Blender build for p006: Rain-Slick Ironglass Arcade.

A 1930s iron-and-glass shopping passage: wet basalt setts, mahogany shopfronts,
rusticated limestone portals with sunburst fan lights, trussed wrought-iron barrel
vault ribs, and cast-iron lamp standards. Surface maps are baked in Cycles from
tileable procedural shader networks (albedo, ORM, tangent-space normal).

Usage:
  blender -b --factory-startup --python-exit-code 1 -P build.py -- [--out part.gltf]
"""
import base64
import json
import math
import pathlib
import struct
import sys
import tempfile

import bmesh
import bpy
from mathutils import Vector

TAU = 2.0 * math.pi

# ---------------------------------------------------------------- layout (Blender Z-up, metres)
W = 3.6            # vault radius / walkway half width
FX = 4.0           # shop facade plane |x|
OX = 7.2           # outer brick wall |x|
ZP = 0.18          # plinth top
YB = 12.2          # inner face of the end portals
YE = 12.25         # long members run 5 cm into the portals
YP = 13.0          # outer face of the end portals
ZC = 8.98          # vault spring centre (2 cm inside the cornice top)
PIERS = [-11.85 + i * 4.74 for i in range(6)]
BAYS = [0.5 * (PIERS[i] + PIERS[i + 1]) for i in range(5)]

MATS = {}
DOWN = lambda n: n.z < -0.9          # buried underside
VERT = lambda n: abs(n.z) > 0.9     # underside in the plinth, top under the roof


# ---------------------------------------------------------------- mesh accumulation
class Part:
    def __init__(self, name, mat_names, tiles):
        self.name = name
        self.mat_names = mat_names
        self.tiles = tiles
        self.v, self.f, self.m = [], [], []

    def add_bm(self, bm, mi, closed=True, cull=None):
        if closed:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        if cull is not None:  # drop faces that are buried in the plinth or capped by other parts
            bm.normal_update()
            dead = [f for f in bm.faces if cull(f.normal)]
            bmesh.ops.delete(bm, geom=dead, context="FACES_ONLY")
        bm.verts.index_update()
        off = len(self.v)
        self.v.extend(tuple(v.co) for v in bm.verts)
        for f in bm.faces:
            self.f.append([off + v.index for v in f.verts])
            self.m.append(mi)
        bm.free()

    def add(self, verts, faces, mi, closed=True, cull=None):
        bm = bmesh.new()
        bv = [bm.verts.new(p) for p in verts]
        for fc in faces:
            try:
                bm.faces.new([bv[i] for i in fc])
            except ValueError:
                pass
        self.add_bm(bm, mi, closed, cull)

    def build(self):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.v, [], self.f)
        me.update()
        me.polygons.foreach_set("material_index", self.m)
        me.polygons.foreach_set("use_smooth", [True] * len(self.f))
        me.set_sharp_from_angle(angle=math.radians(38.0))
        for n in self.mat_names:
            me.materials.append(MATS[n])
        uv = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            n = poly.normal
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            t = self.tiles[poly.material_index]
            for li in poly.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                if az >= ax and az >= ay:
                    uv.data[li].uv = (co.x / t, co.y / t)
                elif ax >= ay:
                    uv.data[li].uv = (co.y / t, co.z / t)
                else:
                    uv.data[li].uv = (co.x / t, co.z / t)
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


# ---------------------------------------------------------------- primitives
def box(p, mi, x0, x1, y0, y1, z0, z1, bev=0.0, segs=1, axis=None, cull=None):
    """Axis-aligned block; with bev > 0 the four edges running along `axis` (default: the longest
    dimension) get a crisp 45-degree chamfer, built as an extruded octagonal section."""
    lo = [min(x0, x1), min(y0, y1), min(z0, z1)]
    hi = [max(x0, x1), max(y0, y1), max(z0, z1)]
    sz = [hi[k] - lo[k] for k in range(3)]
    if axis is None:
        axis = max(range(3), key=lambda k: sz[k])
    elif isinstance(axis, str):
        axis = "xyz".index(axis)
    a, b = [k for k in range(3) if k != axis]
    U, V, T = [0, 0, 0], [0, 0, 0], [0, 0, 0]
    U[a], V[b], T[axis] = 1, 1, 1
    u0, u1, v0, v1 = lo[a], hi[a], lo[b], hi[b]
    c = min(bev, 0.45 * sz[a], 0.45 * sz[b])
    if c > 1e-4:
        poly = [(u0 + c, v0), (u1 - c, v0), (u1, v0 + c), (u1, v1 - c), (u1 - c, v1), (u0 + c, v1),
                (u0, v1 - c), (u0, v0 + c)]
    else:
        poly = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    prism(p, mi, poly, (0, 0, 0), U, V, T, lo[axis], hi[axis], cull)


def sx(s, d):
    """x coordinate on side s at depth d in front of the shop facade plane."""
    return s * (FX - d)


def xbox(p, mi, s, d0, d1, y0, y1, z0, z1, bev=0.0, segs=1, axis=None):
    """Block against the shop facade; faces buried in the wall or in the plinth are not emitted."""
    into_wall = d0 <= 0.0
    on_floor = z0 <= ZP
    cull = (lambda n: (into_wall and n.x * s > 0.9) or (on_floor and n.z < -0.9)) if (into_wall or on_floor) else None
    box(p, mi, sx(s, d0), sx(s, d1), y0, y1, z0, z1, bev, segs, axis, cull)


def xquad(p, mi, s, d, y0, y1, z0, z1):
    """Single pane facing the walkway (used for glass and lit transoms)."""
    x = sx(s, d)
    pts = [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]
    if s > 0:
        pts.reverse()
    p.add(pts, [[0, 1, 2, 3]], mi, closed=False)


def xpoly(p, mi, s, d, yc, pts2d):
    """Flat polygon (y offset, z) in the wall plane at depth d, facing the walkway."""
    x = sx(s, d)
    pts = [(x, yc + u, v) for u, v in pts2d]
    if s > 0:
        pts.reverse()
    p.add(pts, [list(range(len(pts)))], mi, closed=False)


def prism(p, mi, poly2d, origin, U, V, T, t0, t1, cull=None):
    """Extrude a 2D polygon (in the U,V plane at origin) along T from t0 to t1."""
    o, U, V, T = Vector(origin), Vector(U), Vector(V), Vector(T)
    n = len(poly2d)
    verts = [o + U * a + V * b + T * t0 for a, b in poly2d] + [o + U * a + V * b + T * t1 for a, b in poly2d]
    faces = [list(range(n - 1, -1, -1)), list(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
    p.add(verts, faces, mi, cull=cull)


def arc(p, mi, origin, U, V, T, r0, r1, t0, t1, a0, a1, segs, caps=True):
    """Sweep a rectangular (radial x thickness) section along a circular arc."""
    o, U, V, T = Vector(origin), Vector(U), Vector(V), Vector(T)
    sec = [(r0, t0), (r1, t0), (r1, t1), (r0, t1)]
    verts = []
    for i in range(segs + 1):
        a = a0 + (a1 - a0) * i / segs
        d = U * math.cos(a) + V * math.sin(a)
        for r, t in sec:
            verts.append(o + d * r + T * t)
    faces = []
    for i in range(segs):
        for k in range(4):
            a, b = i * 4 + k, i * 4 + (k + 1) % 4
            faces.append([a, b, b + 4, a + 4])
    if caps:
        faces.append([3, 2, 1, 0])
        last = segs * 4
        faces.append([last, last + 1, last + 2, last + 3])
    p.add(verts, faces, mi)


def lathe(p, mi, prof, cx, cy, segs, phase=0.0, closed=True):
    verts, faces, rings = [], [], []
    for r, z in prof:
        if r < 1e-6:
            rings.append([len(verts)])
            verts.append((cx, cy, z))
        else:
            ring = []
            for i in range(segs):
                a = phase + TAU * i / segs
                ring.append(len(verts))
                verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
            rings.append(ring)
    for ra, rb in zip(rings, rings[1:]):
        if len(ra) == 1 and len(rb) == 1:
            continue
        if len(ra) == 1:
            for i in range(segs):
                faces.append([ra[0], rb[i], rb[(i + 1) % segs]])
        elif len(rb) == 1:
            for i in range(segs):
                faces.append([ra[i], rb[0], ra[(i + 1) % segs]])
        else:
            for i in range(segs):
                faces.append([ra[i], ra[(i + 1) % segs], rb[(i + 1) % segs], rb[i]])
    if closed:
        if len(rings[0]) > 1:
            faces.append(list(reversed(rings[0])))
        if len(rings[-1]) > 1:
            faces.append(list(rings[-1]))
    p.add(verts, faces, mi, closed=closed)


def radial_bar(p, mi, cx, cz, ang, r0, r1, w, y0, y1):
    d = Vector((math.cos(ang), 0.0, math.sin(ang)))
    n = Vector((-math.sin(ang), 0.0, math.cos(ang)))
    c = Vector((cx, 0.0, cz))
    poly = [(r0, -w), (r1, -w), (r1, w), (r0, w)]
    prism(p, mi, poly, c, d, n, (0, 1, 0), y0, y1)


# ---------------------------------------------------------------- Cycles-baked procedural texture sets
def _ln(nt, a, b):
    nt.links.new(a, b)


def _set(nt, sock, val):
    if isinstance(val, bpy.types.NodeSocket):
        nt.links.new(val, sock)
    else:
        sock.default_value = val


def _math(nt, op, a, b=0.0, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    _set(nt, n.inputs[0], a)
    _set(nt, n.inputs[1], b)
    return n.outputs[0]


def _mix(nt, fac, a, b):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    _set(nt, n.inputs["Factor"], fac)
    _set(nt, n.inputs[6], a)
    _set(nt, n.inputs[7], b)
    return n.outputs[2]


def _mapr(nt, val, a, b, c=0.0, d=1.0, smooth=True):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
    _set(nt, n.inputs["Value"], val)
    n.inputs["From Min"].default_value = a
    n.inputs["From Max"].default_value = b
    n.inputs["To Min"].default_value = c
    n.inputs["To Max"].default_value = d
    return n.outputs["Result"]


class Ctx:
    """Tileable coordinate helpers: UV mapped onto a 4D torus so every noise wraps seamlessly."""

    def __init__(self, nt):
        self.nt = nt
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        _ln(nt, tc.outputs["UV"], sep.inputs[0])
        self.uv = tc.outputs["UV"]
        self.u, self.v = sep.outputs[0], sep.outputs[1]
        tu = _math(nt, "MULTIPLY", self.u, TAU)
        tv = _math(nt, "MULTIPLY", self.v, TAU)
        self.cu, self.su = _math(nt, "COSINE", tu), _math(nt, "SINE", tu)
        self.cv, self.sv = _math(nt, "COSINE", tv), _math(nt, "SINE", tv)

    def noise(self, scale, detail=4.0, rough=0.55, fu=1.0, fv=1.0, seed=0.0):
        nt = self.nt
        cx = nt.nodes.new("ShaderNodeCombineXYZ")
        _set(nt, cx.inputs[0], _math(nt, "MULTIPLY", self.cu, fu))
        _set(nt, cx.inputs[1], _math(nt, "MULTIPLY", self.su, fu))
        _set(nt, cx.inputs[2], _math(nt, "MULTIPLY", self.cv, fv))
        w = _math(nt, "ADD", _math(nt, "MULTIPLY", self.sv, fv), seed)
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.noise_dimensions = "4D"
        _ln(nt, cx.outputs[0], n.inputs["Vector"])
        _ln(nt, w, n.inputs["W"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        return n.outputs["Fac"]

    def bricks(self, cols, rows, mortar, smooth, c1, c2, cm, bias=0.0):
        nt = self.nt
        b = nt.nodes.new("ShaderNodeTexBrick")
        b.offset = 0.5
        b.offset_frequency = 2
        _ln(nt, self.uv, b.inputs["Vector"])
        b.inputs["Scale"].default_value = 1.0
        b.inputs["Brick Width"].default_value = 1.0 / cols
        b.inputs["Row Height"].default_value = 1.0 / rows
        b.inputs["Mortar Size"].default_value = mortar
        b.inputs["Mortar Smooth"].default_value = smooth
        b.inputs["Bias"].default_value = bias
        b.inputs["Color1"].default_value = (*c1, 1.0)
        b.inputs["Color2"].default_value = (*c2, 1.0)
        b.inputs["Mortar"].default_value = (*cm, 1.0)
        return b.outputs["Color"], b.outputs["Fac"]


def recipe_cobble(c):
    nt = c.nt
    col, mortar = c.bricks(6, 10, 0.012, 0.85, (0.040, 0.042, 0.047), (0.064, 0.058, 0.052), (0.012, 0.011, 0.010), 0.1)
    grain = c.noise(9.0, 8.0, 0.6, seed=3.1)
    puddle = _mapr(nt, c.noise(0.9, 2.0, 0.5, seed=7.7), 0.52, 0.60)
    col = _mix(nt, _math(nt, "MULTIPLY", grain, 0.35), col, (0.085, 0.08, 0.075, 1.0))
    col = _mix(nt, _math(nt, "MULTIPLY", puddle, 0.6), col, (0.010, 0.012, 0.015, 1.0))
    stone_r = _math(nt, "ADD", 0.38, _math(nt, "MULTIPLY", grain, 0.22))
    rough = _math(nt, "ADD", stone_r, _math(nt, "MULTIPLY", mortar, 0.5))
    rough = _mix(nt, puddle, rough, (0.04, 0.04, 0.04, 1.0))
    dome = _math(nt, "SUBTRACT", 1.0, mortar)
    height = _math(nt, "ADD", _math(nt, "MULTIPLY", dome, 0.85), _math(nt, "MULTIPLY", grain, 0.15))
    height = _mix(nt, puddle, height, (0.55, 0.55, 0.55, 1.0))
    return col, rough, 0.0, height, 1.2


def recipe_limestone(c):
    nt = c.nt
    col, mortar = c.bricks(2, 4, 0.010, 0.3, (0.300, 0.262, 0.205), (0.262, 0.230, 0.182), (0.070, 0.062, 0.052), 0.0)
    grain = c.noise(22.0, 8.0, 0.65, seed=1.3)
    cloud = c.noise(2.2, 4.0, 0.55, seed=5.9)
    streak = _mapr(nt, c.noise(5.0, 3.0, 0.5, fu=1.0, fv=0.05, seed=2.2), 0.45, 0.75)
    col = _mix(nt, _math(nt, "MULTIPLY", grain, 0.25), col, (0.42, 0.38, 0.31, 1.0))
    col = _mix(nt, _math(nt, "MULTIPLY", cloud, 0.55), col, (0.15, 0.137, 0.115, 1.0))
    col = _mix(nt, _math(nt, "MULTIPLY", streak, 0.7), col, (0.06, 0.058, 0.054, 1.0))
    rough = _math(nt, "ADD", 0.70, _math(nt, "MULTIPLY", grain, 0.2))
    rough = _math(nt, "SUBTRACT", rough, _math(nt, "MULTIPLY", streak, 0.18))
    height = _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, mortar), 0.7),
                   _math(nt, "MULTIPLY", grain, 0.3))
    return col, rough, 0.0, height, 1.0


def recipe_brick(c):
    nt = c.nt
    col, mortar = c.bricks(6, 16, 0.016, 0.1, (0.125, 0.040, 0.024), (0.092, 0.036, 0.024), (0.105, 0.095, 0.082), 0.0)
    grain = c.noise(30.0, 6.0, 0.6, seed=4.4)
    soot = c.noise(1.6, 3.0, 0.5, seed=8.8)
    col = _mix(nt, _math(nt, "MULTIPLY", grain, 0.3), col, (0.09, 0.03, 0.018, 1.0))
    col = _mix(nt, _mapr(nt, soot, 0.40, 0.7, 0.0, 0.65), col, (0.030, 0.020, 0.017, 1.0))
    rough = _math(nt, "ADD", 0.78, _math(nt, "MULTIPLY", mortar, 0.15))
    height = _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, mortar), 0.8),
                   _math(nt, "MULTIPLY", grain, 0.2))
    return col, rough, 0.0, height, 1.4


def recipe_mahogany(c):
    nt = c.nt
    warp = c.noise(3.0, 3.0, 0.5, fu=0.4, fv=1.0, seed=6.1)
    phase = _math(nt, "ADD", _math(nt, "MULTIPLY", c.u, TAU * 18.0), _math(nt, "MULTIPLY", warp, 7.0))
    bands = _math(nt, "MULTIPLY", _math(nt, "ADD", _math(nt, "SINE", phase), 1.0), 0.5)
    fine = c.noise(40.0, 4.0, 0.6, fu=0.15, fv=1.0, seed=9.4)
    col = _mix(nt, bands, (0.105, 0.030, 0.014, 1.0), (0.060, 0.016, 0.008, 1.0))
    col = _mix(nt, _math(nt, "MULTIPLY", fine, 0.4), col, (0.15, 0.05, 0.02, 1.0))
    rough = _math(nt, "ADD", 0.26, _math(nt, "MULTIPLY", bands, 0.12))
    height = _math(nt, "ADD", _math(nt, "MULTIPLY", bands, 0.5), _math(nt, "MULTIPLY", fine, 0.5))
    return col, rough, 0.0, height, 0.35


def recipe_iron(c):
    nt = c.nt
    rust = _mapr(nt, c.noise(4.0, 6.0, 0.62, seed=2.7), 0.58, 0.70)
    pit = c.noise(28.0, 6.0, 0.6, seed=1.9)
    col = _mix(nt, _math(nt, "MULTIPLY", pit, 0.3), (0.030, 0.032, 0.036, 1.0), (0.055, 0.055, 0.058, 1.0))
    col = _mix(nt, rust, col, (0.13, 0.050, 0.022, 1.0))
    rough = _math(nt, "ADD", 0.34, _math(nt, "MULTIPLY", rust, 0.5))
    metal = _math(nt, "SUBTRACT", 0.85, _math(nt, "MULTIPLY", rust, 0.65))
    height = _math(nt, "ADD", _math(nt, "MULTIPLY", pit, 0.6), _math(nt, "MULTIPLY", rust, 0.4))
    return col, rough, metal, height, 0.6


def bake_texture_set(name, recipe, sizes):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 6
    me = bpy.data.meshes.new("bake_" + name)
    me.from_pydata([(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)], [], [(0, 1, 2, 3)])
    uvl = me.uv_layers.new(name="UVMap")
    for li, uvc in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uvl.data[li].uv = uvc
    ob = bpy.data.objects.new("bake_" + name, me)
    scene.collection.objects.link(ob)
    mat = bpy.data.materials.new("bake_" + name)
    me.materials.append(mat)
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    c = Ctx(nt)
    col, rough, metal, height, bump_str = recipe(c)
    emit = nt.nodes.new("ShaderNodeEmission")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_str
    bump.inputs["Distance"].default_value = 0.02
    _set(nt, bump.inputs["Height"], height)
    _ln(nt, bump.outputs["Normal"], bsdf.inputs["Normal"])
    comb = nt.nodes.new("ShaderNodeCombineColor")
    comb.inputs[0].default_value = 1.0
    _set(nt, comb.inputs[1], rough)
    _set(nt, comb.inputs[2], metal)
    img_node = nt.nodes.new("ShaderNodeTexImage")

    for o in scene.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob

    images = {}
    for kind in ("albedo", "orm", "normal"):
        size = sizes[kind]
        img = bpy.data.images.new(f"{name}_{kind}", size, size, alpha=False)
        img.colorspace_settings.name = "sRGB" if kind == "albedo" else "Non-Color"
        img_node.image = img
        nt.nodes.active = img_node
        if kind == "albedo":
            _ln(nt, col, emit.inputs["Color"])
            _ln(nt, emit.outputs[0], out.inputs["Surface"])
            bpy.ops.object.bake(type="EMIT", margin=0, use_clear=True)
        elif kind == "orm":
            _ln(nt, comb.outputs[0], emit.inputs["Color"])
            _ln(nt, emit.outputs[0], out.inputs["Surface"])
            bpy.ops.object.bake(type="EMIT", margin=0, use_clear=True)
        else:
            _ln(nt, bsdf.outputs[0], out.inputs["Surface"])
            bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", margin=0, use_clear=True)
        img.pack()
        images[kind] = img
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.materials.remove(mat)
    return images


def textured_material(name, imgs, normal_strength=1.0, coat=0.0, coat_rough=0.1):
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = imgs["albedo"]
    _ln(nt, ta.outputs["Color"], bsdf.inputs["Base Color"])
    to = nt.nodes.new("ShaderNodeTexImage")
    to.image = imgs["orm"]
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    _ln(nt, to.outputs["Color"], sep.inputs["Color"])
    _ln(nt, sep.outputs["Green"], bsdf.inputs["Roughness"])
    _ln(nt, sep.outputs["Blue"], bsdf.inputs["Metallic"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = imgs["normal"]
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = normal_strength
    _ln(nt, tn.outputs["Color"], nm.inputs["Color"])
    _ln(nt, nm.outputs["Normal"], bsdf.inputs["Normal"])
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    return mat


def flat_material(name, rgb, rough, metal, alpha=1.0, emit=None, emit_strength=0.0):
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit is not None:
        bsdf.inputs["Emission Color"].default_value = (*emit, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
        mat.use_backface_culling = False
    return mat


def make_materials():
    s512 = {"albedo": 512, "orm": 256, "normal": 256}
    s256 = {"albedo": 256, "orm": 128, "normal": 256}
    MATS["cobble"] = textured_material("WetBasaltSetts", bake_texture_set("setts", recipe_cobble, s512),
                                       1.0, coat=0.6, coat_rough=0.06)
    MATS["stone"] = textured_material("WeatheredLimestone", bake_texture_set("limestone", recipe_limestone, s512), 0.9)
    MATS["brick"] = textured_material("SootedTerracottaBrick", bake_texture_set("brick", recipe_brick, s512), 1.0)
    MATS["wood"] = textured_material("VarnishedMahogany", bake_texture_set("mahogany", recipe_mahogany, s256),
                                     0.6, coat=0.5, coat_rough=0.12)
    MATS["iron"] = textured_material("WroughtIron", bake_texture_set("iron", recipe_iron, s256), 0.8)
    MATS["glass"] = flat_material("SmokedShopGlass", (0.010, 0.014, 0.018), 0.05, 0.0)
    MATS["roofglass"] = flat_material("RainVaultGlass", (0.045, 0.060, 0.065), 0.08, 0.0, alpha=0.32)
    MATS["glow"] = flat_material("LanternGlow", (0.9, 0.55, 0.25), 0.3, 0.0, emit=(1.0, 0.58, 0.24), emit_strength=3.5)
    MATS["brass"] = flat_material("AgedBrass", (0.32, 0.20, 0.07), 0.32, 1.0)


# ---------------------------------------------------------------- architecture
def build_ground():
    p = Part("PlinthAndSetts", ["stone", "cobble"], [2.0, 1.5])
    box(p, 0, -7.75, 7.75, -13.3, 13.3, 0.0, ZP, 0.03, cull=DOWN)
    for s in (-1, 1):
        box(p, 0, -3.9, 3.9, s * 13.25, s * 13.72, 0.0, 0.09, 0.02, cull=DOWN)
    # crowned wet sett walkway, draining to the kerbs
    nx, ys = 18, [-13.0 + 26.0 * i / 8 for i in range(9)]
    xs = [-3.58 + 7.16 * i / nx for i in range(nx + 1)]
    top = lambda x: 0.235 - 0.05 * (x / 3.58) ** 2
    verts, faces = [], []
    for y in ys:
        for x in xs:
            verts.append((x, y, top(x)))
    base = len(verts)
    for y in ys:
        for x in xs:
            verts.append((x, y, ZP - 0.004))
    row = nx + 1
    for j in range(len(ys) - 1):
        for i in range(nx):
            a = j * row + i
            faces.append([a, a + 1, a + row + 1, a + row])
    for j in range(len(ys) - 1):
        for i in (0, nx):
            a, c = j * row + i, (j + 1) * row + i
            faces.append([a, c, base + c, base + a])
    for j in (0, len(ys) - 1):
        for i in range(nx):
            a = j * row + i
            faces.append([a, a + 1, base + a + 1, base + a])
    p.add(verts, faces, 1, closed=False)
    for s in (-1, 1):  # granite kerbs
        box(p, 0, s * 3.40, s * 3.66, -YE, YE, ZP - 0.004, 0.27, 0.03, 2, cull=DOWN)
    return p


def build_brick():
    p = Part("BrickShopRanges", ["brick", "stone", "iron", "glass"], [1.2, 2.0, 1.0, 1.0])
    for s in (-1, 1):
        box(p, 0, s * FX, s * OX, -YE, YE, 0.17, 9.0, 0.02, cull=VERT)
        box(p, 1, s * 7.05, s * 7.36, -YE, YE, 8.72, 9.02, 0.05)                 # eaves course
        # pitched zinc roof over each shop range, valley gutter against the vault
        roof = [(3.9, 8.97), (7.38, 8.97), (7.38, 9.06), (5.6, 10.45), (3.9, 9.10)]
        roof = [(s * x, z) for x, z in roof]
        if s < 0:
            roof.reverse()
        prism(p, 2, roof, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), -YE, YE)
        for yc in (-6.0, 6.0):  # chimney stacks with stone caps and terracotta pots
            box(p, 0, s * 5.55, s * 6.45, yc - 0.55, yc + 0.55, 9.2, 11.3, 0.02)
            box(p, 1, s * 5.45, s * 6.55, yc - 0.65, yc + 0.65, 11.28, 11.45, 0.04, 2)
            for dy in (-0.28, 0.28):
                lathe(p, 0, [(0.0, 11.43), (0.15, 11.43), (0.13, 11.55), (0.11, 11.85), (0.12, 11.95),
                             (0.09, 11.98), (0.0, 11.98)], s * 6.0, yc + dy, 8)
        # street-side elevation: brick pilasters, stone courses, sash windows with lintels and sills
        ox = lambda d: s * (OX + d)
        wall = lambda n, s=s: n.x * s < -0.9
        box(p, 1, ox(-0.02), ox(0.09), -YE, YE, ZP - 0.004, 0.78, 0.04, cull=lambda n, s=s: n.z < -0.9 or n.x * s < -0.9)       # plinth course
        box(p, 1, ox(-0.02), ox(0.12), -YE, YE, 4.60, 4.80, 0.04, cull=wall)                       # string course
        for yk in PIERS[1:-1]:
            box(p, 0, ox(-0.02), ox(0.14), yk - 0.34, yk + 0.34, 0.76, 8.74, 0.03, axis="z", cull=wall)
        for yc in BAYS:
            for (z0, z1, hw) in ((1.25, 3.55, 0.72), (5.35, 7.85, 0.66)):
                gl = [(ox(0.004), yc - hw, z0), (ox(0.004), yc + hw, z0), (ox(0.004), yc + hw, z1),
                      (ox(0.004), yc - hw, z1)]
                if s < 0:
                    gl.reverse()
                p.add(gl, [[0, 1, 2, 3]], 3, closed=False)                              # smoked glass
                box(p, 2, ox(-0.02), ox(0.05), yc - 0.025, yc + 0.025, z0, z1, cull=wall)              # sash bars
                box(p, 2, ox(-0.02), ox(0.05), yc - hw, yc + hw, 0.5 * (z0 + z1) - 0.03, 0.5 * (z0 + z1) + 0.03, cull=wall)
                box(p, 1, ox(-0.02), ox(0.13), yc - hw - 0.16, yc + hw + 0.16, z1, z1 + 0.34, 0.04, cull=wall)  # lintel
                box(p, 1, ox(-0.02), ox(0.16), yc - hw - 0.10, yc + hw + 0.10, z0 - 0.15, z0 + 0.01, 0.04, cull=wall)  # sill
                for side in (-1, 1):                                                      # brick reveals
                    box(p, 0, ox(-0.02), ox(0.06), yc + side * hw, yc + side * (hw + 0.12), z0, z1, 0.0, cull=wall)
    return p


def build_stone():
    p = Part("LimestoneDressings", ["stone", "iron"], [2.0, 1.0])
    for s in (-1, 1):
        for yk in PIERS:
            y0, y1 = yk - 0.35, yk + 0.35
            if yk > 11:
                y1 = YE
            if yk < -11:
                y0 = -YE
            xbox(p, 0, s, -0.02, 0.45, y0, y1, ZP - 0.004, 4.4, 0.02)
            xbox(p, 0, s, -0.02, 0.55, y0 - 0.07 * (yk > -11), y1 + 0.07 * (yk < 11), ZP - 0.004, 0.70, 0.04)
            zc = 0.70
            for k in range(4):  # rusticated drums with chamfered joints
                z1 = 0.70 + (4.30 - 0.70) * (k + 1) / 4
                xbox(p, 0, s, 0.40, 0.52, y0 + 0.04, y1 - 0.04, zc + 0.003, z1, 0.05, 1, axis='x')
                zc = z1
            xbox(p, 0, s, -0.02, 0.58, y0 - 0.08 * (yk > -11), y1 + 0.08 * (yk < 11), 4.30, 4.62, 0.05)
        # string course and moulded cornice
        xbox(p, 0, s, -0.02, 0.33, -YE, YE, 4.60, 4.82, 0.04, 2)
        prof = [(-0.02, 8.40), (0.08, 8.40), (0.08, 8.52), (0.20, 8.60), (0.28, 8.72), (0.34, 8.80),
                (0.45, 8.84), (0.45, 9.00), (-0.02, 9.00)]
        poly = [(sx(s, d), z) for d, z in prof]
        if s < 0:
            poly = list(reversed(poly))
        prism(p, 0, poly, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), -YE, YE)
        # dentil band under the cornice
        for i in range(18):
            y = -12.0 + 24.0 * (i + 0.5) / 18
            xbox(p, 0, s, -0.02, 0.14, y - 0.16, y + 0.16, 8.20, 8.42, 0.0)
    return p


def build_shopfronts():
    p = Part("MahoganyShopfronts", ["wood", "glass", "brass", "glow"], [0.8, 1.0, 1.0, 1.0])
    for s in (-1, 1):
        for bi, yc in enumerate(BAYS):
            ya, yb = yc - 2.05, yc + 2.05
            for (w0, w1) in ((ya, yc - 0.62), (yc + 0.62, yb)):
                xbox(p, 0, s, -0.02, 0.22, w0, w1, ZP - 0.004, 0.74, 0.03)          # stallboard
                xbox(p, 0, s, 0.20, 0.25, w0 + 0.12, w1 - 0.12, 0.30, 0.62)          # fielded panel
                xbox(p, 0, s, 0.0, 0.31, w0, w1, 0.74, 0.82, 0.03)               # sill
                xquad(p, 1, s, 0.12, w0, w1, 0.81, 3.18)                             # display glass
                for yy in (0.5 * (w0 + w1),):
                    xbox(p, 0, s, 0.08, 0.21, yy - 0.04, yy + 0.04, 0.80, 3.18)  # mullions
            for yy in (yc - 0.62, yc + 0.62):                                      # door posts
                xbox(p, 0, s, -0.02, 0.26, yy - 0.06, yy + 0.06, ZP - 0.004, 3.18)
            xbox(p, 0, s, -0.02, 0.04, yc - 0.56, yc + 0.56, ZP - 0.004, 2.95)      # door leaf
            xbox(p, 0, s, 0.03, 0.07, yc - 0.42, yc + 0.42, 0.36, 1.28)       # door panel
            xquad(p, 1, s, 0.043, yc - 0.42, yc + 0.42, 1.45, 2.78)                # door glass
            xbox(p, 0, s, -0.02, 0.10, yc - 0.56, yc + 0.56, 2.95, 3.16)     # door head
            lathe(p, 2, [(0.0, 1.12), (0.035, 1.12), (0.045, 1.15), (0.03, 1.19), (0.0, 1.19)],
                  sx(s, 0.10 - 0.06), yc + 0.40 * (1 if bi % 2 else -1), 6)
            xbox(p, 0, s, -0.02, 0.25, ya, yb, 3.16, 3.33, 0.03)                 # transom rail
            xquad(p, 3, s, 0.12, ya, yb, 3.32, 3.86)                                 # lit transom lights
            for k in range(1, 4):
                yy = ya + (yb - ya) * k / 4
                xbox(p, 0, s, 0.08, 0.16, yy - 0.03, yy + 0.03, 3.32, 3.86)
            xbox(p, 0, s, -0.02, 0.33, ya, yb, 3.85, 4.34, 0.04)                 # fascia
            xbox(p, 0, s, -0.02, 0.42, ya, yb, 4.33, 4.42, 0.03)                 # fascia cornice
            xbox(p, 2, s, 0.32, 0.345, yc - 1.45, yc + 1.45, 3.97, 4.22)      # gilt nameboard
    return p


def build_upper_windows():
    p = Part("UpperArchedWindows", ["stone", "glass", "iron"], [2.0, 1.0, 1.0])
    wr, ws, wz = 1.1, 1.34, 6.7
    for s in (-1, 1):
        for yc in BAYS:
            xbox(p, 0, s, -0.02, 0.30, yc - ws - 0.16, yc + ws + 0.16, 4.86, 5.05, 0.04)   # sill
            for side in (-1, 1):                                                              # jambs
                xbox(p, 0, s, -0.02, 0.18, yc + side * wr, yc + side * ws, 5.04, wz + 0.01, 0.03)
            arc(p, 0, (sx(s, 0.0), yc, wz), (0, 1, 0), (0, 0, 1), (s, 0, 0), wr, ws, 0.02, -0.18,
                0.0, math.pi, 12)                                                             # arched head
            prism(p, 0, [(-0.16, wz + wr - 0.05), (0.16, wz + wr - 0.05), (0.22, wz + ws + 0.14),
                         (-0.22, wz + ws + 0.14)], (0, yc, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0),
                  sx(s, -0.02), sx(s, 0.24))                                                  # keystone
            g = [(-(wr + 0.02), 5.03), (wr + 0.02, 5.03)] + [
                ((wr + 0.02) * math.cos(math.pi * i / 12), wz + (wr + 0.02) * math.sin(math.pi * i / 12))
                for i in range(13)]
            xpoly(p, 1, s, 0.015, yc, g)
            xbox(p, 2, s, 0.03, 0.07, yc - 0.03, yc + 0.03, 5.03, wz + wr + 0.01)            # glazing bars
            xbox(p, 2, s, 0.03, 0.07, yc - wr - 0.01, yc + wr + 0.01, 5.95, 6.01)
            arc(p, 2, (sx(s, 0.0), yc, wz), (0, 1, 0), (0, 0, 1), (s, 0, 0), 0.50, 0.56, -0.03, -0.07,
                0.0, math.pi, 8)
    return p


def build_vault():
    p = Part("IronGlassVault", ["iron", "roofglass"], [1.0, 1.0])
    U, V, T = (1, 0, 0), (0, 0, 1), (0, 1, 0)
    ribs = sorted(PIERS + BAYS)
    for yr in ribs:
        primary = yr in PIERS
        hw = 0.075 if primary else 0.045
        arc(p, 0, (0, yr, ZC), U, V, T, 3.48, 3.76, -hw, hw, 0.0, math.pi, 18)
        if primary:  # trussed inner chord with radial struts and roundels
            arc(p, 0, (0, yr, ZC), U, V, T, 3.08, 3.16, -0.04, 0.04, math.radians(10), math.radians(170), 14)
            for k in range(9):
                a = math.radians(10 + 160 * k / 8)
                radial_bar(p, 0, 0.0, ZC, a, 3.10, 3.52, 0.025, yr - 0.03, yr + 0.03)
            for k in range(8):  # Warren diagonals between the chords
                a0 = math.radians(10 + 160 * k / 8)
                a1 = math.radians(10 + 160 * (k + 1) / 8)
                if k % 2:
                    a0, a1 = a1, a0
                pa = Vector((3.12 * math.cos(a0), 0.0, ZC + 3.12 * math.sin(a0)))
                pb = Vector((3.52 * math.cos(a1), 0.0, ZC + 3.52 * math.sin(a1)))
                d = (pb - pa).normalized()
                n = Vector((-d.z, 0.0, d.x))
                L = (pb - pa).length
                prism(p, 0, [(0.0, -0.02), (L, -0.02), (L, 0.02), (0.0, 0.02)], pa, d, n, (0, 1, 0),
                      yr - 0.022, yr + 0.022)
    for k in range(1, 12):  # purlins
        a = math.pi * k / 12
        c, sn = math.cos(a), math.sin(a)
        r0, r1, h = 3.62, 3.70, 0.035
        poly = [(r0 * c - h * sn, ZC + r0 * sn + h * c), (r1 * c - h * sn, ZC + r1 * sn + h * c),
                (r1 * c + h * sn, ZC + r1 * sn - h * c), (r0 * c + h * sn, ZC + r0 * sn - h * c)]
        prism(p, 0, poly, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), -YE, YE)
    # ridge roll
    oct_ = [(0.10 * math.cos(TAU * i / 8), ZC + 3.80 + 0.10 * math.sin(TAU * i / 8)) for i in range(8)]
    prism(p, 0, oct_, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), -YE, YE)
    # glazing skin between the ribs (single sheet, double sided)
    na = 24
    ys = [-YE] + ribs + [YE]
    verts, faces = [], []
    for y in ys:
        for i in range(na + 1):
            a = math.pi * i / na
            verts.append((3.71 * math.cos(a), y, ZC + 3.71 * math.sin(a)))
    for j in range(len(ys) - 1):
        for i in range(na):
            a = j * (na + 1) + i
            faces.append([a, a + na + 1, a + na + 2, a + 1])
    p.add(verts, faces, 1, closed=False)
    return p


def build_portals():
    p = Part("RusticatedPortals", ["stone", "iron", "roofglass", "brass"], [2.0, 1.0, 1.0, 1.0])
    for e in (-1, 1):
        yi, yo = e * YB, e * YP

        def yr(a_in, a_out):
            """y-range from the inner face (pushed outward by -a_in) to the street face (+a_out)."""
            u, v = yi - e * a_in, yo + e * a_out
            return min(u, v), max(u, v)

        ylo, yhi = yr(0.0, 0.0)
        for s in (-1, 1):
            box(p, 0, s * 3.6, s * 7.65, ylo, yhi, ZP - 0.004, 13.02, 0.03, cull=DOWN)
            for k in range(6):  # banded rustication on the street face
                z0 = ZP + (9.0 - ZP) * k / 6
                z1 = ZP + (9.0 - ZP) * (k + 1) / 6
                box(p, 0, s * 3.75, s * 7.55, yo - e * 0.02, yo + e * 0.13, z0 + 0.003, z1, 0.06)
            box(p, 0, s * 3.5, s * 4.35, yo - e * 0.1, yo + e * 0.2, 8.72, 9.06, 0.04, 2)  # impost
        # arch spandrel
        sp = [(3.65, 9.0), (3.6, 9.0)] + [(3.6 * math.cos(math.pi * i / 20), 9.0 + 3.6 * math.sin(math.pi * i / 20))
                                          for i in range(1, 20)] + [(-3.6, 9.0), (-3.65, 9.0), (-3.65, 13.02), (3.65, 13.02)]
        prism(p, 0, sp, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), ylo, yhi)
        arc(p, 0, (0, 0, 9.0), (1, 0, 0), (0, 0, 1), (0, 1, 0), 3.6, 4.15, yo - e * 0.02, yo + e * 0.16,
            0.0, math.pi, 24)                                                       # archivolt
        prism(p, 0, [(-0.3, 12.45), (0.3, 12.45), (0.42, 13.4), (-0.42, 13.4)], (0, 0, 0), (1, 0, 0), (0, 0, 1),
              (0, 1, 0), yo - e * 0.03, yo + e * 0.26)                              # keystone
        # entablature, attic and stepped crest with clock
        box(p, 0, -7.8, 7.8, *yr(0.05, 0.12), 13.0, 13.26, 0.03)
        box(p, 0, -8.05, 8.05, *yr(0.08, 0.35), 13.25, 13.6, 0.08, 2)
        box(p, 0, -6.0, 6.0, *yr(-0.10, -0.05), 13.58, 14.62, 0.04)
        box(p, 0, -6.15, 6.15, *yr(-0.02, 0.06), 14.6, 14.78, 0.05, 2)
        box(p, 0, -2.4, 2.4, *yr(-0.15, -0.10), 14.76, 16.05, 0.04)
        box(p, 0, -2.55, 2.55, *yr(-0.08, 0.0), 16.02, 16.2, 0.05, 2)
        box(p, 0, -1.2, 1.2, *yr(-0.30, -0.25), 16.18, 16.75, 0.04)
        lathe(p, 3, [(0.0, 16.73), (0.16, 16.73), (0.10, 16.9), (0.04, 17.3), (0.09, 17.42), (0.0, 17.55)],
              0.0, 0.5 * (yi + yo), 10)
        for yface, d in ((yo - e * 0.10, e),):
            arc(p, 3, (0, yface, 15.4), (1, 0, 0), (0, 0, 1), (0, 1, 0), 0.52, 0.66, -d * 0.02, d * 0.08,
                0.0, TAU, 24, caps=False)
            dial = [(0.53 * math.cos(TAU * i / 24), 15.4 + 0.53 * math.sin(TAU * i / 24)) for i in range(24)]
            prism(p, 0, dial, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), yface - d * 0.02, yface + d * 0.02)
            radial_bar(p, 1, 0.0, 15.4, math.radians(62), -0.05, 0.42, 0.018, yface + d * 0.01, yface + d * 0.04)
            radial_bar(p, 1, 0.0, 15.4, math.radians(154), -0.05, 0.30, 0.025, yface + d * 0.01, yface + d * 0.045)
        # sunburst fan light in the lunette
        ym = 0.5 * (yi + yo)
        box(p, 1, -3.66, 3.66, ym - 0.12, ym + 0.12, 8.84, 9.06, 0.02)
        fan = [(3.62 * math.cos(math.pi * i / 24), 9.0 + 3.62 * math.sin(math.pi * i / 24)) for i in range(25)]
        prism(p, 2, fan, (0, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), ym - 0.01, ym + 0.01)
        arc(p, 1, (0, ym, 9.0), (1, 0, 0), (0, 0, 1), (0, 1, 0), 0.42, 0.62, -0.07, 0.07, 0.0, math.pi, 8)
        for rr in (1.30, 2.45):
            arc(p, 1, (0, ym, 9.0), (1, 0, 0), (0, 0, 1), (0, 1, 0), rr, rr + 0.07, -0.05, 0.05, 0.0, math.pi, 16)
        for k in range(1, 8):
            radial_bar(p, 1, 0.0, 9.0, math.pi * k / 8, 0.55, 3.66, 0.035, ym - 0.05, ym + 0.05)
    return p


def lamp_standard(p, x, y, z0, tall=1.0):
    h = tall
    prof = [(0.0, z0), (0.30, z0), (0.30, z0 + 0.10), (0.25, z0 + 0.15), (0.25, z0 + 0.38),
            (0.13, z0 + 0.58), (0.095, z0 + 0.72), (0.08, z0 + 2.55 * h), (0.12, z0 + 2.62 * h),
            (0.12, z0 + 2.70 * h), (0.07, z0 + 2.78 * h), (0.065, z0 + 3.55 * h), (0.10, z0 + 3.62 * h),
            (0.10, z0 + 3.70 * h), (0.0, z0 + 3.70 * h)]
    lathe(p, 0, prof, x, y, 8, phase=math.pi / 8)
    zt = z0 + 3.68 * h
    lathe(p, 0, [(0.0, zt), (0.13, zt), (0.16, zt + 0.07), (0.25, zt + 0.12), (0.25, zt + 0.16), (0.0, zt + 0.16)],
          x, y, 6)
    lathe(p, 1, [(0.22, zt + 0.14), (0.30, zt + 0.62)], x, y, 6, closed=False)
    lathe(p, 0, [(0.0, zt + 0.60), (0.36, zt + 0.60), (0.36, zt + 0.66), (0.13, zt + 0.90), (0.05, zt + 1.0),
                 (0.07, zt + 1.07), (0.0, zt + 1.16)], x, y, 6)
    for side in (-1, 1):  # wrought scroll brackets
        arc(p, 0, (x + side * 0.24, y, z0 + 2.95 * h), (side, 0, 0), (0, 0, 1), (0, 1, 0), 0.17, 0.20,
            -0.016, 0.016, math.radians(-80), math.radians(180), 9)


def build_lamps():
    p = Part("CastIronLampStandards", ["iron", "glow"], [1.0, 1.0])
    for s in (-1, 1):
        for i, yk in enumerate(PIERS[1:-1]):
            if (i + (s > 0)) % 2 == 0:
                lamp_standard(p, s * 3.0, yk, 0.19)
        for e in (-1, 1):
            lamp_standard(p, s * 4.7, e * 13.95, -0.002, 1.08)
    return p


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    make_materials()
    for builder in (build_ground, build_brick, build_stone, build_shopfronts, build_upper_windows,
                    build_vault, build_portals, build_lamps):
        builder().build()


# ---------------------------------------------------------------- export
ALLOWED_EXT = {"KHR_texture_transform", "KHR_materials_emissive_strength", "KHR_materials_clearcoat"}


def export(out_path):
    with tempfile.TemporaryDirectory() as tmp:
        glb = pathlib.Path(tmp) / "p006.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(glb), export_format="GLB", export_yup=True, export_apply=True,
            export_texcoords=True, export_normals=True, export_tangents=False,
            export_materials="EXPORT", export_image_format="JPEG", export_image_quality=72,
            export_cameras=False, export_lights=False, export_animations=False, export_skins=False,
            export_morph=False, export_extras=False)
        raw = glb.read_bytes()
    jlen, _ = struct.unpack_from("<II", raw, 12)
    doc = json.loads(raw[20:20 + jlen].decode("utf-8"))
    boff = 20 + jlen
    blen, _ = struct.unpack_from("<II", raw, boff)
    data = raw[boff + 8:boff + 8 + blen][: int(doc["buffers"][0]["byteLength"])]
    doc["buffers"][0] = {"byteLength": len(data),
                         "uri": "data:application/octet-stream;base64," + base64.b64encode(data).decode("ascii")}
    for k in ("cameras", "lights", "skins", "animations", "extras"):
        doc.pop(k, None)
    doc.get("asset", {}).pop("extras", None)
    for mat in doc.get("materials", []):
        ext = mat.get("extensions", {})
        for k in list(ext):
            if k not in ALLOWED_EXT:
                del ext[k]
        if not ext:
            mat.pop("extensions", None)
        mat.pop("extras", None)
    for coll in ("nodes", "meshes", "images", "textures", "scenes"):
        for item in doc.get(coll, []):
            item.pop("extras", None)
    used = sorted({k for m in doc.get("materials", []) for k in m.get("extensions", {})})
    if used:
        doc["extensionsUsed"] = used
    else:
        doc.pop("extensionsUsed", None)
    doc.pop("extensionsRequired", None)
    out_path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"EXPORTED {out_path} {out_path.stat().st_size} bytes")


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = pathlib.Path(__file__).resolve().parent / "part.gltf"
    if "--out" in argv:
        out = pathlib.Path(argv[argv.index("--out") + 1])
    build()
    if "--blend" in argv:
        bpy.ops.wm.save_as_mainfile(filepath=argv[argv.index("--blend") + 1])
    out.parent.mkdir(parents=True, exist_ok=True)
    export(out)
