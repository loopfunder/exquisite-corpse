"""p011 - Library of Endless Iron Stacks. Procedural Blender build (Z up, metres).

A nave of books: eight bays, four cast-iron tiers a side, two spiral stairs, reading desks with
brass lamps and a worn marble aisle under an iron-and-glass vault. Every surface map is baked in
Cycles; the book spines are baked from a modelled row of bound volumes, and the low-poly shelves
are cut to that same layout, so a tall group of books in the map is a tall block in the mesh.
Repeated bays are linked meshes, so the glTF stores each module once.

  blender -b --factory-startup --python-exit-code 1 -P build.py -- [--out part.gltf]
"""
import base64
import json
import math
import pathlib
import random
import struct
import sys
import tempfile

import bmesh
import bpy
from mathutils import Matrix, Vector

TAU = math.tau
rnd = random.Random(1101)

# ------------------------------------------------------------------ layout
NB, BAY = 8, 3.25
LINES = [(-NB / 2 + i) * BAY for i in range(NB + 1)]
CENTRES = [0.5 * (a + b) for a, b in zip(LINES, LINES[1:])]
PL, FL = 0.25, 0.30                 # plinth top, finished floor
TH = 2.8                            # tier height
TIERS = [FL + TH * i for i in range(4)]
TT = FL + 4 * TH                    # top of the fourth tier (11.5)
XC, XS, XB = 3.5, 5.76, 6.12        # column line, shelf edge, shelf back
XI, XO = 6.10, 6.75                 # side wall faces
YI, YO = 13.0, 13.8                 # end wall faces
EAVE = 12.0
VR, VX = 7.44, 6.25                 # vault radius and half span
VC = EAVE - math.sqrt(VR * VR - VX * VX)
STAIR = {1: 2, -1: 5}               # side -> bay with the spiral stair

MATS = {}
TILE = {"marble": 2.4, "brick": 1.5, "sand": 2.4, "iron": 1.2, "walnut": 1.1, "deck": 0.8, "copper": 2.5}


# ------------------------------------------------------------------ mesh builder
class Mesh:
    def __init__(self, name):
        self.name, self.v, self.f = name, [], []

    def add(self, verts, faces, mat, closed=True, drop=None, uvs=None, soft=False):
        """Add one primitive (soft: round, so shade it smooth). closed: orient outward. drop(normal, centre): skip hidden faces."""
        vs = [Vector(p) for p in verts]
        if closed:
            bm = bmesh.new()
            bv = [bm.verts.new(p) for p in vs]
            idx = {}
            for k, fc in enumerate(faces):
                idx[bm.faces.new([bv[i] for i in fc])] = k
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bm.verts.index_update()
            out = []
            for f, k in idx.items():
                loop = [v.index for v in f.verts]
                if drop and drop(f.normal, f.calc_center_median()):
                    continue
                u = None
                if uvs:
                    look = dict(zip(faces[k], uvs[k]))
                    u = [look[i] for i in loop]
                out.append((loop, u))
            bm.free()
        else:
            out = [(list(fc), uvs[k] if uvs else None) for k, fc in enumerate(faces)]
        off = len(self.v)
        self.v += vs
        self.f += [([off + i for i in loop], mat, u, soft) for loop, u in out]

    def quad(self, pts, mat, n, uv=None):
        a, b, c = (Vector(p) for p in pts[:3])
        if (b - a).cross(c - a).dot(Vector(n)) < 0:
            pts = pts[::-1]
            uv = uv[::-1] if uv else None
        self.add(pts, [range(len(pts))], mat, False, None, [uv] if uv else None)

    def data(self):
        used = sorted({i for f in self.f for i in f[0]})
        re = {o: k for k, o in enumerate(used)}
        names = sorted({f[1] for f in self.f})
        me = bpy.data.meshes.new(self.name)
        me.from_pydata([self.v[i] for i in used], [], [[re[i] for i in f[0]] for f in self.f])
        for n in names:
            me.materials.append(MATS[n])
        me.polygons.foreach_set("material_index", [names.index(f[1]) for f in self.f])
        me.polygons.foreach_set("use_smooth", [True] * len(self.f))
        me.update()
        bm = bmesh.new()
        bm.from_mesh(me)
        soft = [f[3] for f in self.f]
        for e in bm.edges:
            lf = e.link_faces
            e.smooth = len(lf) == 2 and e.calc_face_angle(4.0) < math.radians(62 if soft[lf[0].index] and soft[lf[1].index] else 33)
        bm.to_mesh(me)
        bm.free()
        uv = me.uv_layers.new(name="UVMap").data
        for poly, (_, mat, given, _s) in zip(me.polygons, self.f):
            t = TILE.get(mat, 1.0)
            ax = max(range(3), key=lambda k: abs(poly.normal[k]) + (0.001 if k == 2 else 0))
            for j, li in enumerate(poly.loop_indices):
                if given:
                    uv[li].uv = given[j]
                else:
                    co = me.vertices[me.loops[li].vertex_index].co
                    uv[li].uv = ((co.y, co.x, co.x)[ax] / t, (co.z, co.z, co.y)[ax] / t)
        return me


def place(me, name, loc=(0, 0, 0), side=1):
    """Link a module; side -1 turns it half round for the other flank of the nave."""
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    if side < 0:
        ob.rotation_euler = (0, 0, math.pi)
    bpy.context.scene.collection.objects.link(ob)
    return ob


# ------------------------------------------------------------------ primitives
def prism(m, mat, poly, o, U, V, T, t0, t1, drop=None):
    o, U, V, T = Vector(o), Vector(U), Vector(V), Vector(T)
    n = len(poly)
    vs = [o + U * a + V * b + T * t for t in (t0, t1) for a, b in poly]
    m.add(vs, [list(range(n))[::-1], list(range(n, 2 * n))] +
          [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)], mat, True, drop)


X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def box(m, mat, x0, x1, y0, y1, z0, z1, c=0.0, along=None, drop=None):
    """Block; c chamfers the four edges that run along `along` (default: longest side)."""
    lo, hi = (x0, y0, z0), (x1, y1, z1)
    k = "xyz".index(along) if along else max(range(3), key=lambda i: hi[i] - lo[i])
    a, b = [i for i in range(3) if i != k]
    p = [(lo[a], lo[b]), (hi[a], lo[b]), (hi[a], hi[b]), (lo[a], hi[b])]
    if c:
        (u0, v0), (u1, v1) = p[0], p[2]
        p = [(u0 + c, v0), (u1 - c, v0), (u1, v0 + c), (u1, v1 - c), (u1 - c, v1), (u0 + c, v1), (u0, v1 - c), (u0, v0 + c)]
    ax = (X, Y, Z)
    prism(m, mat, p, (0, 0, 0), ax[a], ax[b], ax[k], lo[k], hi[k], drop)


def lathe(m, mat, prof, x, y, seg, z=0.0, phase=0.0, drop=None, soft=True):
    """Revolve (r, z) points; ends close on the axis when r is 0."""
    t = TILE.get(mat, 1.0)
    rm = max(r for r, _ in prof)
    turns = max(1, round(TAU * rm / t))
    vs, rows, run, dist = [], [], 0.0, []
    for i, (r, h) in enumerate(prof):
        if i:
            run += math.hypot(r - prof[i - 1][0], h - prof[i - 1][1])
        dist.append(run / t)
        rows.append([len(vs) + j for j in range(seg if r else 1)])
        vs += [(x + r * math.cos(phase + TAU * j / seg), y + r * math.sin(phase + TAU * j / seg), z + h)
               for j in range(seg if r else 1)]
    fs, us = [], []
    for a, b, va, vb in zip(rows, rows[1:], dist, dist[1:]):
        for j in range(seg):
            k = (j + 1) % seg
            u0, u1 = turns * j / seg, turns * (j + 1) / seg
            if len(a) == 1:
                fs.append([a[0], b[k], b[j]]); us.append([(u0, va), (u1, vb), (u0, vb)])
            elif len(b) == 1:
                fs.append([a[j], a[k], b[0]]); us.append([(u0, va), (u1, va), (u0, vb)])
            else:
                fs.append([a[j], a[k], b[k], b[j]]); us.append([(u0, va), (u1, va), (u1, vb), (u0, vb)])
    m.add(vs, fs, mat, True, drop, us, soft)


def sweep(m, mat, pts, sect, drop=None):
    """Loft a list of cross-sections: sect(point, i) -> ring of 3D points."""
    rings = [sect(p, i) for i, p in enumerate(pts)]
    n = len(rings[0])
    vs = [q for r in rings for q in r]
    fs = [[i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k]
          for i in range(len(rings) - 1) for k in range(n)]
    last = (len(rings) - 1) * n
    m.add(vs, fs + [list(range(n))[::-1], list(range(last, last + n))], mat, True, drop)


def arch(m, mat, cx, cz, r0, r1, y0, y1, a0, a1, seg, drop=None):
    """Curved bar in the XZ plane between two radii."""
    pts = [a0 + (a1 - a0) * i / seg for i in range(seg + 1)]
    sweep(m, mat, pts, lambda a, i: [(cx + r * math.cos(a), y, cz + r * math.sin(a))
                                     for r, y in ((r0, y0), (r1, y0), (r1, y1), (r0, y1))], drop)


def rod(m, mat, p, q, r, n=4, caps=False):
    p, q = Vector(p), Vector(q)
    d = (q - p).normalized()
    u = d.cross(Vector(Z) if abs(d.z) < 0.9 else Vector(X)).normalized()
    ring = [(r * math.cos(TAU * (i + 0.5) / n), r * math.sin(TAU * (i + 0.5) / n)) for i in range(n)]
    prism(m, mat, ring, p, u, d.cross(u), d, 0, (q - p).length, None if caps else (lambda nn, c: abs(nn.dot(d)) > 0.9))


def curtain(m, mat, xs, lo, hi, y0, y1, edges=False):
    """Wall in the XZ plane whose lower and upper edges follow lo(x) and hi(x)."""
    vs = [(x, y, z) for x in xs for y, z in ((y0, lo(x)), (y1, lo(x)), (y1, hi(x)), (y0, hi(x)))]
    fs = [[i * 4 + k, i * 4 + (k + 1) % 4, i * 4 + 4 + (k + 1) % 4, i * 4 + 4 + k] for i in range(len(xs) - 1) for k in range(4)]
    e = (len(xs) - 1) * 4
    m.add(vs, fs + [[3, 2, 1, 0], [e, e + 1, e + 2, e + 3]], mat, True, None if edges else (lambda n, c: abs(n.x) > 0.999))


def lin(a, b, n):
    return [a + (b - a) * i / n for i in range(n + 1)]


# ------------------------------------------------------------------ shader maths and baking
class S:
    """Socket wrapper: arithmetic on shader values reads like arithmetic."""
    nt = None

    def __init__(self, s):
        self.s = s

    @staticmethod
    def put(sock, v):
        if isinstance(v, S):
            S.nt.links.new(v.s, sock)
        else:
            sock.default_value = v

    @staticmethod
    def op(kind, *a, clamp=False):
        n = S.nt.nodes.new("ShaderNodeMath")
        n.operation, n.use_clamp = kind, clamp
        for i, v in enumerate(a):
            S.put(n.inputs[i], v)
        return S(n.outputs[0])

    def __add__(self, o): return S.op("ADD", self, o)
    def __sub__(self, o): return S.op("SUBTRACT", self, o)
    def __mul__(self, o): return S.op("MULTIPLY", self, o)
    __radd__, __rmul__ = __add__, __mul__
    def __rsub__(self, o): return S.op("SUBTRACT", o, self)
    def frac(self): return S.op("FRACT", self)
    def floor(self): return S.op("FLOOR", self)
    def abs(self): return S.op("ABSOLUTE", self)

    def step(self, a, b, lo=0.0, hi=1.0):
        n = S.nt.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        for k, v in zip(("Value", "From Min", "From Max", "To Min", "To Max"), (self, a, b, lo, hi)):
            S.put(n.inputs[k], v)
        return S(n.outputs[0])


def mix(f, a, b):
    n = S.nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    for sock, v in ((n.inputs["Factor"], f), (n.inputs[6], a), (n.inputs[7], b)):
        S.put(sock, (*v, 1.0) if isinstance(v, tuple) else v)
    return S(n.outputs[2])


def combine(x, y, z=0.0, kind="ShaderNodeCombineXYZ"):
    n = S.nt.nodes.new(kind)
    for i, v in enumerate((x, y, z)):
        S.put(n.inputs[i], v)
    return S(n.outputs[0])


class UV:
    def __init__(self):
        sep = S.nt.nodes.new("ShaderNodeSeparateXYZ")
        S.nt.links.new(S.nt.nodes.new("ShaderNodeTexCoord").outputs["UV"], sep.inputs[0])
        self.u, self.v = S(sep.outputs[0]), S(sep.outputs[1])

    def noise(self, scale, detail=5.0, su=1.0, sv=1.0, seed=0.0, rough=0.58):
        """Noise on a 4D torus, so the tile repeats without a seam."""
        cu, cv = self.u * TAU, self.v * TAU
        n = S.nt.nodes.new("ShaderNodeTexNoise")
        n.noise_dimensions = "4D"
        S.put(n.inputs["Vector"], combine(S.op("COSINE", cu) * su, S.op("SINE", cu) * su, S.op("COSINE", cv) * sv))
        S.put(n.inputs["W"], S.op("SINE", cv) * sv + seed)
        for k, v in (("Scale", scale), ("Detail", detail), ("Roughness", rough)):
            n.inputs[k].default_value = v
        return S(n.outputs[0])

    def courses(self, cols, rows, jx, jy):
        """Running bond: (0..1 joint mask, random value per block)."""
        row = (self.v * rows).floor()
        c = self.u * cols + S.op("MODULO", row, 2.0) * 0.5
        fu, fv = c.frac(), (self.v * rows).frac()
        eu, ev = 0.5 - (fu - 0.5).abs(), 0.5 - (fv - 0.5).abs()
        joint = S.op("MAXIMUM", eu.step(jx * 0.5, jx, 1.0, 0.0), ev.step(jy * 0.5, jy, 1.0, 0.0))
        w = S.nt.nodes.new("ShaderNodeTexWhiteNoise")
        w.noise_dimensions = "2D"
        S.put(w.inputs["Vector"], combine(S.op("MODULO", c.floor(), float(cols)), row))
        return joint, S(w.outputs[0])


def t_marble(c):
    warp = c.noise(1.3, 4, seed=2.0)
    vein = (c.noise(1.1, 10, seed=7.0, rough=0.62) - 0.5 + (warp - 0.5) * 0.3).abs()
    fine = (c.noise(2.6, 8, seed=12.0, rough=0.6) - 0.5).abs()
    wear, grit = c.noise(1.8, 3, seed=4.0), c.noise(30, 5, seed=9.0)
    col = mix(warp.step(0.35, 0.68), (0.365, 0.315, 0.240), (0.285, 0.245, 0.188))
    col = mix(fine.step(0.0, 0.020, 0.45, 0.0), col, (0.120, 0.088, 0.058))
    col = mix(vein.step(0.0, 0.026, 0.85, 0.0), col, (0.060, 0.054, 0.048))
    col = mix(grit.step(0.45, 0.8, 0.0, 0.25), col, (0.15, 0.125, 0.09))
    col = mix(wear.step(0.50, 0.75, 0.0, 0.30), col, (0.17, 0.145, 0.108))
    return col, 0.27 + wear.step(0.42, 0.66) * 0.28 + grit * 0.08, 0.0, wear * 0.75 + grit * 0.25 - vein.step(0.0, 0.03, 0.12, 0.0), 0.35


def t_brick(c):
    j, r = c.courses(6, 18, 0.045, 0.13)
    g, soot = c.noise(26, 6, seed=1.0), c.noise(1.5, 4, seed=5.0)
    col = mix(r, (0.150, 0.052, 0.032), (0.078, 0.032, 0.024))
    col = mix(g.step(0.45, 0.75, 0.0, 0.5), col, (0.19, 0.085, 0.05))
    col = mix(j, col, (0.115, 0.100, 0.082))
    col = mix(soot.step(0.44, 0.70, 0.0, 0.62), col, (0.030, 0.023, 0.020))
    return col, 0.74 + g * 0.2, 0.0, (1.0 - j) * 0.75 + g * 0.25 + r * 0.12, 1.2


def t_sand(c):
    j, r = c.courses(3, 6, 0.018, 0.035)
    g, big = c.noise(20, 7, seed=3.0), c.noise(1.8, 4, seed=8.0)
    run = c.noise(5, 3, su=1.0, sv=0.06, seed=6.0)
    col = mix(r, (0.300, 0.238, 0.158), (0.235, 0.186, 0.126))
    col = mix(g.step(0.40, 0.75, 0.0, 0.45), col, (0.36, 0.295, 0.205))
    col = mix(big.step(0.42, 0.70, 0.0, 0.5), col, (0.115, 0.094, 0.070))
    col = mix(run.step(0.52, 0.72, 0.0, 0.55), col, (0.055, 0.050, 0.043))
    col = mix(j * 0.8, col, (0.060, 0.050, 0.040))
    return col, 0.70 + g * 0.22, 0.0, (1.0 - j) * 0.6 + g * 0.4, 0.9


def t_iron(c):
    pit, worn = c.noise(24, 6, seed=2.0), c.noise(4.5, 7, seed=6.0, rough=0.66)
    rust = worn.step(0.60, 0.70)
    col = mix(pit.step(0.35, 0.7), (0.028, 0.043, 0.038), (0.058, 0.076, 0.067))
    col = mix(rust, col, (0.115, 0.048, 0.022))
    return col, 0.36 + pit * 0.12 + rust * 0.38, 0.75 - rust * 0.6, pit * 0.6 + rust * 0.4, 0.5


def t_walnut(c):
    w = c.noise(2.0, 4, su=0.35, sv=1.0, seed=1.0)
    g = S.op("SINE", c.v * (TAU * 11) + w * 9.0) * 0.5 + 0.5
    f = c.noise(34, 4, su=0.12, sv=1.0, seed=5.0)
    col = mix(g, (0.112, 0.052, 0.024), (0.052, 0.024, 0.012))
    col = mix(f.step(0.45, 0.75, 0.0, 0.55), col, (0.030, 0.014, 0.008))
    return col, 0.30 + g * 0.12 + f * 0.12, 0.0, g * 0.4 + f * 0.6, 0.35


def t_deck(c):
    """Cast floor plate set with round glass lights."""
    fu, fv = (c.u * 5.0).frac() - 0.5, (c.v * 5.0).frac() - 0.5
    d = S.op("SQRT", fu * fu + fv * fv)
    lens, rim = d.step(0.29, 0.31, 1.0, 0.0), d.step(0.30, 0.42, 1.0, 0.0)
    g = c.noise(18, 6, seed=3.0)
    col = mix(g.step(0.4, 0.7), (0.026, 0.034, 0.031), (0.070, 0.066, 0.056))
    col = mix(lens, col, (0.085, 0.125, 0.105))
    return col, mix(lens, 0.45 + g * 0.25, 0.16 + g * 0.1), (1.0 - lens) * 0.7, rim * 0.7 - lens * 0.35 + g * 0.15, 0.7


def t_copper(c):
    a, b = c.noise(1.1, 7, seed=2.0, rough=0.55), c.noise(14, 5, seed=7.0)
    run = c.noise(6, 4, su=1.0, sv=0.06, seed=4.0)
    pat = (a * 0.6 + run * 0.4).step(0.30, 0.62)
    col = mix(b, (0.092, 0.074, 0.050), (0.060, 0.056, 0.042))
    col = mix(pat, col, mix(b, (0.072, 0.140, 0.112), (0.100, 0.180, 0.145)))
    return col, 0.42 + pat * 0.36, 0.8 - pat * 0.7, a * 0.6 + b * 0.4, 0.5


def new_tree(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    S.nt = mat.node_tree
    return mat, mat.node_tree.nodes.new("ShaderNodeOutputMaterial")


def bake_maps(name, col, orm, bsdf, out, img_tree, sizes, **kw):
    """Bake emission (albedo, ORM) and tangent normals into packed images."""
    em = S.nt.nodes.new("ShaderNodeEmission")
    src = S.nt
    img_node = img_tree.nodes.new("ShaderNodeTexImage")
    img_tree.nodes.active = img_node
    res = {}
    for kind, size in zip(("albedo", "orm", "normal"), sizes):
        im = bpy.data.images.new(f"{name}_{kind}", size, size)
        im.colorspace_settings.name = "sRGB" if kind == "albedo" else "Non-Color"
        img_node.image = im
        if kind == "normal":
            src.links.new(bsdf.outputs[0], out.inputs[0])
            bpy.ops.object.bake(type="NORMAL", margin=0, **kw)
        else:
            src.links.new((col if kind == "albedo" else orm).s, em.inputs[0])
            src.links.new(em.outputs[0], out.inputs[0])
            bpy.ops.object.bake(type="EMIT", margin=0, **kw)
        im.pack()
        res[kind] = im
    return res


def plane(name, w, h):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(0, 0, 0), (w, 0, 0), (w, h, 0), (0, h, 0)], [], [(0, 1, 2, 3)])
    for d, uv in zip(me.uv_layers.new(name="UVMap").data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        d.uv = uv
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def select(*obs):
    for o in bpy.context.scene.objects:
        o.select_set(o in obs)
    bpy.context.view_layer.objects.active = obs[-1]


def bake_tile(name, recipe, sizes):
    ob = plane("bake", 1, 1)
    mat, out = new_tree("bake")
    ob.data.materials.append(mat)
    col, rough, metal, height, strength = recipe(UV())
    bsdf, bump = S.nt.nodes.new("ShaderNodeBsdfPrincipled"), S.nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.02
    S.put(bump.inputs["Height"], height)
    S.nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    select(ob)
    maps = bake_maps(name, col, combine(1.0, rough, metal, "ShaderNodeCombineColor"), bsdf, out, S.nt, sizes)
    bpy.data.objects.remove(ob)
    return maps


# ------------------------------------------------------------------ books: one layout for map and mesh
BW, BH, CELL, ROWS = 1.6, 2.1, 0.42, 4      # tile size in metres, shelf cell, rows of spines
LAYOUT = []                                 # per row: (x0, x1, height)
for _r in range(ROWS):
    cuts = [0.0] + [BW * (k + rnd.uniform(-0.18, 0.18)) / 3 for k in (1, 2)] + [BW]
    hs = [rnd.uniform(0.26, 0.31), rnd.uniform(0.36, 0.40), rnd.uniform(0.31, 0.36)]
    rnd.shuffle(hs)
    LAYOUT.append([(a, b, h) for a, b, h in zip(cuts, cuts[1:], hs)])
LEATHER = [(0.190, 0.040, 0.026), (0.125, 0.062, 0.032), (0.042, 0.082, 0.056), (0.040, 0.060, 0.105),
           (0.260, 0.145, 0.066), (0.068, 0.046, 0.036), (0.330, 0.235, 0.130), (0.150, 0.080, 0.056)]
GILT = (0.55, 0.36, 0.12)


def book_source():
    """High-detail bound volumes: rounded spines, raised bands, labels and gilt rules."""
    vs, fs, cs, ps = [], [], [], []

    def ring_strip(x0, x1, ys, lift, bulge, col, rough, metal=0.0):
        n, base = 8, len(vs)
        for y in ys:
            for i in range(n + 1):
                t = 2 * i / n - 1
                vs.append((0.5 * (x0 + x1) + 0.5 * (x1 - x0) * t, y, lift + bulge * math.sqrt(max(0.0, 1 - t * t * 0.96))))
        for j in range(len(ys) - 1):
            for i in range(n):
                a = base + j * (n + 1) + i
                fs.append((a, a + 1, a + n + 2, a + n + 1)); cs.append(col); ps.append((rough, metal))

    def slab(x0, x1, y0, y1, z, col, rough):
        b = len(vs)
        vs.extend([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)])
        fs.append((b, b + 1, b + 2, b + 3)); cs.append(col); ps.append((rough, 0.0))

    slab(-0.2, BW + 0.2, -0.2, BH + 0.2, -0.07, (0.012, 0.009, 0.007), 0.9)
    for r, groups in enumerate(LAYOUT):
        y0 = r * CELL
        for x0, x1, h in groups:
            n = max(3, round((x1 - x0) / rnd.uniform(0.040, 0.056)))
            ws = [rnd.uniform(0.65, 1.4) for _ in range(n)]
            k = (x1 - x0) / sum(ws)
            series = rnd.choice(LEATHER) if rnd.random() < 0.45 else None
            x = x0
            for w in ws:
                w *= k
                a, b = x + 0.0012, x + w - 0.0012
                x += w
                bh = h - (0.004 if series else rnd.uniform(0.0, 0.035))
                shade = rnd.uniform(0.7, 1.25)
                col = tuple(q * shade for q in (series or rnd.choice(LEATHER)))
                ro, z, bul = rnd.uniform(0.42, 0.66), rnd.uniform(-0.022, -0.006), min(0.014, w * 0.28)
                ring_strip(a, b, [y0, y0 + 0.004, y0 + bh - 0.004, y0 + bh], z, bul, col, ro)
                for q in (0.12, 0.30, 0.50, 0.70, 0.88) if rnd.random() < 0.7 else (0.10, 0.90):
                    c = y0 + bh * q
                    ring_strip(a, b, [c - 0.005, c - 0.003, c + 0.003, c + 0.005], z + 0.0028, bul, tuple(v * 0.85 for v in col), ro)
                    for e in (-0.009, 0.007):
                        ring_strip(a, b, [c + e, c + e + 0.0022], z + 0.0008, bul, GILT, 0.32, 0.9)
                if rnd.random() < 0.6 and w > 0.03:
                    lc = rnd.choice([(0.10, 0.018, 0.012), (0.014, 0.020, 0.016), (0.30, 0.22, 0.13)])
                    ring_strip(a + 0.003, b - 0.003, [y0 + bh * 0.72, y0 + bh * 0.865], z + 0.0012, bul, lc, 0.5)
                    for q in (0.755, 0.79, 0.825):
                        s = (b - a) * rnd.uniform(0.22, 0.34)
                        ring_strip(a + s, b - s, [y0 + bh * q, y0 + bh * q + 0.004], z + 0.0065, bul * 0.4, GILT, 0.32, 0.9)
    x, y0 = 0.0, ROWS * CELL                # the last cell holds page blocks seen from above
    while x < BW:
        w = rnd.uniform(0.03, 0.06)
        slab(x, x + w, y0, y0 + CELL, -0.004, rnd.choice(LEATHER), 0.6)
        g = rnd.uniform(0.75, 1.1)
        for k in range(5):
            q = g * rnd.uniform(0.85, 1.1)
            slab(x + 0.003 + (w - 0.006) * k / 5, x + 0.003 + (w - 0.006) * (k + 1) / 5, y0, y0 + CELL, 0.0005 * (k % 2),
                 (0.235 * q, 0.180 * q, 0.115 * q), 0.85)
        x += w
    me = bpy.data.meshes.new("volumes")
    me.from_pydata(vs, [], fs)
    at = me.attributes.new("Col", "FLOAT_COLOR", "FACE")
    at.data.foreach_set("color", [q for c in cs for q in (*c, 1.0)])
    at = me.attributes.new("Prm", "FLOAT_COLOR", "FACE")
    at.data.foreach_set("color", [q for r, mt in ps for q in (1.0, r, mt, 1.0)])
    me.polygons.foreach_set("use_smooth", [True] * len(fs))
    ob = bpy.data.objects.new("volumes", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def bake_books(sizes):
    hi, lo = book_source(), plane("books_low", BW, BH)
    mat, out = new_tree("volumes")
    hi.data.materials.append(mat)

    def attr(n):
        a = S.nt.nodes.new("ShaderNodeAttribute")
        a.attribute_name = n
        return S(a.outputs["Color"])
    ao = S.nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.05
    ao.samples = 16
    dust = S.nt.nodes.new("ShaderNodeTexNoise")
    dust.inputs["Scale"].default_value = 45.0
    dust.inputs["Detail"].default_value = 6.0
    S.nt.links.new(S.nt.nodes.new("ShaderNodeTexCoord").outputs["Object"], dust.inputs["Vector"])
    col = mix(S(dust.outputs[0]).step(0.45, 0.75, 0.0, 0.5), attr("Col"), (0.115, 0.085, 0.058))
    col = mix(S(ao.outputs["AO"]).step(0.1, 0.95), (0.006, 0.005, 0.004), col)
    bsdf = S.nt.nodes.new("ShaderNodeBsdfPrincipled")
    lm = bpy.data.materials.new("books_low")
    lm.use_nodes = True
    lo.data.materials.append(lm)
    select(hi, lo)
    maps = bake_maps("books", col, attr("Prm"), bsdf, out, lm.node_tree, sizes,
                     use_selected_to_active=True, cage_extrusion=0.05, max_ray_distance=0.2)
    bpy.data.objects.remove(hi)
    bpy.data.objects.remove(lo)
    return maps


def surface(name, maps, strength=1.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tex = {}
    for k, im in maps.items():
        tex[k] = nt.nodes.new("ShaderNodeTexImage")
        tex[k].image = im
    sep, nm = nt.nodes.new("ShaderNodeSeparateColor"), nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = strength
    for a, z in ((tex["albedo"].outputs[0], b.inputs["Base Color"]), (tex["orm"].outputs[0], sep.inputs[0]),
                 (sep.outputs[1], b.inputs["Roughness"]), (sep.outputs[2], b.inputs["Metallic"]),
                 (tex["normal"].outputs[0], nm.inputs["Color"]), (nm.outputs[0], b.inputs["Normal"])):
        nt.links.new(a, z)
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = 0.12
    return mat


def plain(name, rgb, rough, metal=0.0, alpha=1.0, glow=0.0, light=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    for k, v in (("Base Color", (*rgb, 1.0)), ("Roughness", rough), ("Metallic", metal), ("Alpha", alpha)):
        b.inputs[k].default_value = v
    if glow:
        b.inputs["Emission Color"].default_value = (*(light or rgb), 1.0)
        b.inputs["Emission Strength"].default_value = glow
    if alpha < 1:
        mat.surface_render_method = "BLENDED"
    return mat


def make_materials():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 8
    for key, name, fn, sizes, st, coat in (
            ("marble", "WornMarble", t_marble, (512, 256, 256), 0.7, 0.25),
            ("brick", "SootedBrick", t_brick, (512, 256, 512), 1.0, 0),
            ("sand", "WeatheredSandstone", t_sand, (512, 256, 256), 0.9, 0),
            ("iron", "BottleGreenCastIron", t_iron, (256, 128, 256), 0.7, 0),
            ("walnut", "OiledWalnut", t_walnut, (256, 128, 256), 0.6, 0.35),
            ("deck", "GlassLightFloorPlate", t_deck, (256, 256, 256), 0.9, 0),
            ("copper", "VerdigrisCopper", t_copper, (256, 128, 256), 0.7, 0)):
        MATS[key] = surface(name, bake_tile(key, fn, sizes), st, coat)
    MATS["books"] = surface("LeatherSpines", bake_books((1024, 512, 512)), 1.0)
    MATS["brass"] = plain("BurnishedBrass", (0.50, 0.31, 0.105), 0.30, 1.0)     # gets the iron relief at export
    MATS["shade"] = plain("GreenLampGlass", (0.012, 0.085, 0.045), 0.10)
    MATS["globe"] = plain("OpalGlobe", (1.0, 0.62, 0.28), 0.35, glow=11.0)
    MATS["lit"] = plain("LampLitPane", (0.120, 0.060, 0.024), 0.16, glow=1.1, light=(0.85, 0.42, 0.13))
    MATS["pane"] = plain("SmokedPane", (0.018, 0.026, 0.028), 0.08)
    MATS["roof"] = plain("RoofGlass", (0.075, 0.095, 0.092), 0.06, alpha=0.15)


# ------------------------------------------------------------------ interior modules (x > 0 flank)
def m_shelf(seed):
    """One tier of one bay: five shelves cut to the baked book layout."""
    r = random.Random(seed)
    m = Mesh(f"Stack bay {seed}")
    h = BAY / 2 - 0.07
    m.quad([(XB, -h, 0), (XB, h, 0), (XB, h, TH), (XB, -h, TH)], "walnut", (-1, 0, 0))
    for k in range(6):
        z = 0.10 + 0.48 * k
        box(m, "iron", XS, XB + 0.01, -h, h, z - 0.045, z, drop=lambda n, c: abs(n.y) > 0.9 or n.x > 0.9 or n.z < -0.9)
    prism(m, "iron", [(XS - 0.02, 2.55), (XS - 0.10, 2.66), (XS - 0.10, 2.72), (XB, 2.72), (XB, 2.55)], (0, 0, 0), X, Z, Y, -h, h,
          lambda n, c: abs(n.y) > 0.9 or n.x > 0.9)
    box(m, "iron", XS + 0.005, XB, -0.02, 0.02, 0.09, 2.56, drop=lambda n, c: abs(n.z) > 0.9 or n.x > 0.9)
    for k in range(5):
        z = 0.10 + 0.48 * k - 0.002
        for a, b in ((-h, -0.02), (0.02, h)):
            row = r.randrange(ROWS)
            g = r.randrange(3)
            y = a
            stop = b if r.random() < 0.72 else b - r.uniform(0.15, 0.45)
            while y < stop - 0.03:
                x0, x1, bh = LAYOUT[row][g % 3]
                w = x1 - x0
                last = y + w >= stop
                if last:
                    w = stop - y
                xf = XS + 0.03 + r.uniform(0, 0.03)
                u0, u1, v0, v1 = x0 / BW, (x0 + w) / BW, row * CELL / BH, (row * CELL + bh) / BH
                m.quad([(xf, y, z), (xf, y + w, z), (xf, y + w, z + bh), (xf, y, z + bh)], "books", (-1, 0, 0),
                       [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
                p0, p1 = ROWS * CELL / BH + 0.01, ROWS * CELL / BH + 0.13
                m.quad([(xf, y, z + bh), (xf, y + w, z + bh), (XB, y + w, z + bh), (XB, y, z + bh)], "books", (0, 0, 1),
                       [(u0, p0), (u1, p0), (u1, p1), (u0, p1)])
                if last and stop < b:       # the last volume shows its board
                    uu = (x0 + 0.02) / BW
                    m.quad([(xf, stop, z), (XB, stop, z), (XB, stop, z + bh), (xf, stop, z + bh)], "books", (0, 1, 0),
                           [(uu, v0 + 0.07), (uu + 0.004, v0 + 0.07), (uu + 0.004, v0 + 0.09), (uu, v0 + 0.09)])
                y += w
                g += 1
    return m


def m_upright():
    m = Mesh("Stack upright")
    box(m, "iron", XS - 0.07, XB, -0.085, 0.085, -0.01, TH, drop=lambda n, c: n.x > 0.9 or abs(n.z) > 0.9)
    box(m, "brass", XS - 0.095, XS, -0.105, 0.105, 2.34, 2.42, drop=lambda n, c: n.x > 0.9)
    return m


def m_column():
    m = Mesh("Tier column")
    lathe(m, "iron", [(0.17, -0.01), (0.17, 0.10), (0.095, 0.26), (0.072, 2.05), (0.105, 2.11), (0.085, 2.17), (0.17, 2.46)], XC, 0, 8, phase=TAU / 16)
    return m


def m_beam():
    """Moulded girder with a flat iron arch under it, column to column."""
    m = Mesh("Gallery girder")
    p = [(-0.10, 2.44), (0.10, 2.44), (0.10, 2.735), (-0.17, 2.735), (-0.17, 2.68), (-0.10, 2.60)]
    prism(m, "iron", p, (XC, 0, 0), X, Z, Y, -BAY / 2, BAY / 2, lambda n, c: abs(n.y) > 0.9)
    h = BAY / 2 - 0.07
    ys = lin(-h, h, 10)
    low = [2.40 - 0.62 * abs(y / h) ** 2.6 for y in ys]
    sweep(m, "iron", list(zip(ys, low)), lambda q, i: [(XC - 0.035, q[0], q[1]), (XC + 0.035, q[0], q[1]), (XC + 0.035, q[0], 2.45), (XC - 0.035, q[0], 2.45)],
          lambda n, c: abs(n.y) > 0.99 or n.z > 0.9)
    lathe(m, "brass", [(0, -0.05), (0.075, -0.045), (0.075, 0.03)], 0, 0, 8, drop=lambda n, c: n.z > 0.9)
    k = len(m.v)                            # turn the rosette to face the aisle
    used = [i for i in range(k) if abs(m.v[i].x) < 0.2]
    for i in used:
        v = m.v[i]
        m.v[i] = Vector((XC + v.z * 1.9 - 0.03, v.x, 2.52 + v.y))
    return m


def m_deck(stair):
    m = Mesh("Stair landing" if stair else "Gallery floor")
    h = BAY / 2
    spans = [(-h, -1.03), (1.03, h)] if stair else [(-h, h)]
    skip = lambda n, c: n.x > 0.9 or abs(abs(c.y) - h) < 1e-3
    for a, b in spans:
        box(m, "deck", XC - 0.15, XS + 0.02, a, b, -0.07, 0.0, drop=skip)
        for y in ([0.5 * (a + b)] if stair else [-h * 0.5, h * 0.5]):
            box(m, "iron", XC, XS + 0.02, y - 0.03, y + 0.03, -0.20, -0.06, drop=lambda n, c: abs(n.x) > 0.9 or n.z > 0.9)
    if stair:
        box(m, "deck", XC - 0.15, XC + 0.08, -1.04, 1.04, -0.07, 0.0, drop=lambda n, c: abs(n.y) > 0.9)
        rail(m, (XC + 0.05, -1.07), (XS - 0.08, -1.07), 5)
    return m


def rail(m, p, q, n):
    """Balustrade between two plan points: brass hand rail, lattice panels."""
    (x0, y0), (x1, y1) = p, q
    at = lambda t, z: (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z)
    rod(m, "brass", at(0, 1.02), at(1, 1.02), 0.032, 6)
    rod(m, "iron", at(0, 0.10), at(1, 0.10), 0.022)
    rod(m, "iron", at(0, 0.88), at(1, 0.88), 0.016)
    for i in range(n + 1):
        t = min(max(i / n, 0.005), 0.995)
        rod(m, "iron", at(t, -0.01), at(t, 1.0), 0.018, 3)
    nrm = Vector((y1 - y0, x0 - x1, 0)).normalized()
    for i in range(n):
        for a, b in ((0.10, 0.88), (0.88, 0.10)):
            u, v = Vector(at(i / n, a)), Vector(at((i + 1) / n, b))
            w = (v - u).normalized().cross(nrm) * 0.011
            m.quad([u - w, v - w, v + w, u + w], "iron", nrm)


def m_rail():
    m = Mesh("Gallery balustrade")
    rail(m, (XC - 0.08, -BAY / 2), (XC - 0.08, BAY / 2), 6)
    return m


def m_globe():
    m = Mesh("Column lamp")
    rod(m, "brass", (XC - 0.05, 0, 2.00), (XC - 0.36, 0, 2.12), 0.016, 4)
    lathe(m, "brass", [(0, 2.05), (0.05, 2.06), (0.09, 2.13), (0, 2.16)], XC - 0.36, 0, 8)
    lathe(m, "globe", [(0.0, 1.80), (0.07, 1.812), (0.115, 1.86), (0.13, 1.93), (0.11, 2.00), (0.045, 2.07)], XC - 0.36, 0, 10)
    return m


def m_stair():
    """Three full turns, fourteen wedge treads to a storey."""
    m = Mesh("Spiral stair")
    x, n, r = 4.60, 42, 0.98
    lathe(m, "iron", [(0.15, FL - 0.01), (0.15, FL + 0.08), (0.065, FL + 0.16), (0.065, TIERS[3] + 1.0), (0.09, TIERS[3] + 1.03),
                      (0.09, TIERS[3] + 1.09), (0, TIERS[3] + 1.18)], x, 0, 8)
    ang = lambda i: math.pi / 2 + TAU * (i - n) / 14
    pt = lambda a, rr, z: (x + rr * math.cos(a), rr * math.sin(a), z)
    top = lambda i: FL + 3 * TH * i / n
    for i in range(1, n + 1):
        a, z, da = ang(i), top(i), TAU / 28 * 1.12
        ring = [(0.05, a - 0.5), (r, a - da), (r + 0.012, a), (r, a + da), (0.05, a + 0.5)]
        vs = [pt(b, rr, zz) for zz in (z - 0.045, z) for rr, b in ring]
        m.add(vs, [[4, 3, 2, 1, 0], [5, 6, 7, 8, 9]] + [[k, k + 1, k + 6, k + 5] for k in range(4)], "iron")
        rod(m, "iron", pt(a, r - 0.03, z - 0.01), pt(a, r - 0.03, z + 0.95), 0.012, 3)
    helix = lambda i, *q: [pt(ang(i), rr, top(i) + dz) for rr, dz in q]
    sweep(m, "brass", [1 + 0.5 * k for k in range(2 * n - 1)], lambda i, _: helix(i, (r - 0.055, 0.93), (r - 0.005, 0.93), (r - 0.005, 0.98), (r - 0.055, 0.98)))
    sweep(m, "iron", range(0, n + 1), lambda i, _: helix(i, (r - 0.012, -0.22), (r + 0.012, -0.22), (r + 0.012, 0.015), (r - 0.012, 0.015)),
          lambda nn, c: abs(nn.z) > 0.93)
    return m


def m_desk(seed):
    r = random.Random(seed)
    m = Mesh(f"Reading desk {seed}")
    x0, x1, h = 2.42, 3.12, 1.0
    cx = 0.5 * (x0 + x1)
    box(m, "walnut", x0, x1, -h, h, 0.74, 0.79, 0.015)
    box(m, "walnut", x0 + 0.07, x1 - 0.07, -h + 0.08, h - 0.08, 0.64, 0.745, drop=lambda n, c: n.z > 0.9)
    for y in (-h + 0.22, h - 0.22):
        prism(m, "iron", [(-0.29, -0.01), (-0.20, -0.01), (-0.06, 0.32), (0.06, 0.32), (0.20, -0.01), (0.29, -0.01), (0.29, 0.05),
                          (0.12, 0.40), (0.26, 0.65), (-0.26, 0.65), (-0.12, 0.40), (-0.29, 0.05)], (cx, 0, 0), X, Z, Y, y - 0.025, y + 0.025)
    rod(m, "brass", (cx, -h + 0.22, 0.36), (cx, h - 0.22, 0.36), 0.018, 4)
    lathe(m, "brass", [(0.11, 0.785), (0.11, 0.80), (0.035, 0.835), (0.016, 0.90), (0.016, 1.20), (0, 1.21)], cx + 0.12, 0, 8)
    arc = [math.pi * k / 6 for k in range(7)]       # long banker's shade
    sect = lambda y, _: [(cx + 0.06 + 0.10 * math.cos(a), y, 1.13 + 0.10 * math.sin(a)) for a in arc]
    sweep(m, "shade", (-0.21, 0.21), sect, lambda n, c: n.z < -0.9)
    box(m, "brass", cx - 0.043, cx + 0.163, -0.213, 0.213, 1.112, 1.136, drop=lambda n, c: abs(n.z) > 0.9)
    m.quad([(cx - 0.04, -0.21, 1.128), (cx + 0.16, -0.21, 1.128), (cx + 0.16, 0.21, 1.128), (cx - 0.04, 0.21, 1.128)], "globe", (0, 0, -1))
    pv = ROWS * CELL / BH + 0.03
    y = r.choice((-0.62, 0.62))
    for s in (-1, 1):                               # an open folio
        pts = [(0, 0.80), (0.05 * s, 0.822), (0.17 * s, 0.812), (0.20 * s, 0.788)]
        for (a, za), (b, zb) in zip(pts, pts[1:]):
            m.quad([(cx - 0.14, y + a, za), (cx + 0.14, y + a, za), (cx + 0.14, y + b, zb), (cx - 0.14, y + b, zb)], "books", (0, 0, 1),
                   [(0.10, pv), (0.10, pv + 0.1), (0.104, pv + 0.1), (0.104, pv)])
    z = 0.788
    for k in range(3):                              # and a short pile
        g = LAYOUT[k][k % 3]
        t, w, d = r.uniform(0.035, 0.055), r.uniform(0.11, 0.14), r.uniform(0.15, 0.18)
        a = r.uniform(-0.3, 0.3)
        U, V = (math.cos(a), math.sin(a), 0), (-math.sin(a), math.cos(a), 0)
        c = (cx + 0.02, -y, z)
        P = lambda i, j, q: [c[n] + U[n] * i * w + V[n] * j * d + (q if n == 2 else 0) for n in range(3)]
        uu, vv = (g[0] + 0.02) / BW, k * CELL / BH
        cs = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        for i in range(4):
            p, q = cs[i], cs[(i + 1) % 4]
            spine = i == 0
            uv = [(uu, vv + 0.01), (uu, vv + 0.12), (uu + 0.02, vv + 0.12), (uu + 0.02, vv + 0.01)] if spine else \
                [(0.3, pv), (0.3, pv + 0.1), (0.32, pv + 0.1), (0.32, pv)]
            m.quad([P(*p, -0.003), P(*q, -0.003), P(*q, t), P(*p, t)], "books", [U[n] * (p[0] + q[0]) + V[n] * (p[1] + q[1]) for n in range(3)], uv)
        m.quad([P(*p, t) for p in cs], "books", (0, 0, 1), [(uu, vv + 0.06), (uu + 0.012, vv + 0.06), (uu + 0.012, vv + 0.075), (uu, vv + 0.075)])
        z += t
    sy = r.uniform(-0.25, 0.25)                     # stool on the gallery side
    lathe(m, "iron", [(0.17, -0.01), (0.16, 0.03), (0.035, 0.08), (0.028, 0.42)], x1 + 0.30, sy, 8)
    lathe(m, "walnut", [(0, 0.41), (0.17, 0.42), (0.19, 0.445), (0.17, 0.47), (0, 0.475)], x1 + 0.30, sy, 10)
    return m


def m_flag(k):
    """Marble flagstone with eased edges; four cuts of the same slab."""
    m = Mesh(f"Flagstone {k}")
    hx, hy, c = 0.594, 0.644, 0.014
    lo = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    vs = [(x, y, -0.055) for x, y in lo] + [(x - math.copysign(c, x), y - math.copysign(c, y), 0) for x, y in lo]
    fs = [[4, 5, 6, 7]] + [[i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)]
    ro = Matrix.Rotation(k * math.pi / 2, 2)
    uvs = [[tuple(ro @ Vector((vs[i][0] + 0.5 * vs[i][2], vs[i][1])) / TILE["marble"] + Vector((0.27 * k, 0.61 * k))) for i in f] for f in fs]
    m.add(vs, fs, "marble", False, None, uvs)
    return m


# ------------------------------------------------------------------ shell
def m_wall(kind):
    """Side bay: brick pier, tall iron window with a spandrel at each gallery."""
    m = Mesh(f"Window bay {kind}")
    h, w, s, t = BAY / 2, 0.86, 1.35, 9.75
    seam = lambda n, c: abs(abs(c.y) - h) < 1e-3 or abs(n.z) > 0.9
    for a, b in ((-h, -w), (w, h)):
        box(m, "brick", XI, XO, a, b, PL - 0.01, 11.5, drop=lambda n, c: seam(n, c) or n.x < -0.9)
    box(m, "brick", XI, XO, -w, w, PL - 0.01, s, drop=lambda n, c: abs(n.y) > 0.9 or n.x < -0.9)
    crown = lambda y: t + math.sqrt(max(0, w * w - y * y))
    ys = [w * -math.cos(math.pi * i / 8) for i in range(9)]
    for a, b in zip(ys, ys[1:]):
        m.quad([(XO, a, crown(a)), (XO, b, crown(b)), (XO, b, 11.5), (XO, a, 11.5)], "brick", X)
        m.quad([(XI, a, crown(a)), (XI, b, crown(b)), (XO, b, crown(b)), (XO, a, crown(a))], "brick", (0, -(a + b), -1))
        k, hi = 1.24, lambda y: t + (crown(y) - t) * 1.24
        ring = [(XO - 0.03, a, crown(a)), (XO - 0.03, b, crown(b)), (XO - 0.03, b * k, hi(b)), (XO - 0.03, a * k, hi(a))]
        m.add(ring + [(XO + 0.07, q[1], q[2]) for q in ring], [[4, 5, 6, 7], [0, 1, 5, 4], [3, 2, 6, 7]], "sand", False)
    box(m, "sand", XO - 0.12, XO + 0.16, -w - 0.16, w + 0.16, s - 0.16, s + 0.02, 0.03, "y", lambda n, c: n.x < -0.9)
    gx = XO - 0.30
    zs = [s] + [TIERS[1] - 0.35, TIERS[1] + 0.15, TIERS[2] - 0.35, TIERS[2] + 0.15, TIERS[3] - 0.35, TIERS[3] + 0.15, t]
    face = lambda y0, y1, z0, z1, mat: m.quad([(gx, y0, z0), (gx, y1, z0), (gx, y1, z1), (gx, y0, z1)], mat, X)
    r = random.Random(40 + kind)
    cols = lin(-w, w, 3)
    for i in range(0, 8, 2):
        z0, z1 = zs[i], zs[i + 1]
        for j in range(3):
            zz = lin(z0, z1, 2)
            for p in range(2):
                face(cols[j], cols[j + 1], zz[p], zz[p + 1], "lit" if r.random() < 0.42 else "pane")
        rod(m, "iron", (gx, -w, 0.5 * (z0 + z1)), (gx, w, 0.5 * (z0 + z1)), 0.028)
    m.add([(gx, y, crown(y)) for y in ys], [range(9)], "lit" if kind else "pane", False)
    for i in range(1, 7, 2):                # iron spandrels with a raised lozenge
        z0, z1 = zs[i], zs[i + 1]
        box(m, "iron", gx - 0.02, gx + 0.07, -w, w, z0, z1, 0.02, "y", lambda n, c: n.x < -0.9 or abs(n.y) > 0.9)
        for y in (-w * 2 / 3, 0, w * 2 / 3):
            c = 0.5 * (z0 + z1)
            q = [(gx + 0.065, y - 0.22, c), (gx + 0.065, y, c - 0.18), (gx + 0.065, y + 0.22, c), (gx + 0.065, y, c + 0.18), (gx + 0.12, y, c)]
            m.add(q, [[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]], "brass", False)
    for y in (-w / 3, w / 3):
        box(m, "iron", gx - 0.03, gx + 0.09, y - 0.03, y + 0.03, s - 0.01, t + 0.80, drop=lambda n, c: n.x < -0.9 or abs(n.z) > 0.9)
    box(m, "iron", gx - 0.03, gx + 0.09, -w, w, t - 0.04, t + 0.04, drop=lambda n, c: n.x < -0.9 or abs(n.y) > 0.9)
    return m


def m_buttress():
    m = Mesh("Buttress")
    back = lambda n, c: n.x < -0.9 or n.z < -0.9
    p = [(XO - 0.03, PL - 0.01), (7.42, PL - 0.01), (7.42, 4.1), (7.22, 4.5), (7.22, 8.4), (7.04, 8.8), (7.04, 11.35), (XO - 0.03, 11.35)]
    prism(m, "brick", p, (0, 0, 0), X, Z, Y, -0.36, 0.36, back)
    box(m, "sand", XO - 0.03, 7.50, -0.42, 0.42, PL - 0.01, 0.95, 0.04, "y", back)
    for x, z in ((7.22, 4.5), (7.04, 8.8)):
        q = [(x - 0.03, z + 0.06), (x + 0.25, z - 0.42), (x + 0.25, z - 0.55), (x - 0.03, z - 0.55)]
        prism(m, "sand", q, (0, 0, 0), X, Z, Y, -0.41, 0.41, lambda n, c: n.x < -0.9)
    return m


def m_eaves():
    m = Mesh("Eaves and gutter")
    p = [(XI, 11.45), (6.80, 11.45), (6.84, 11.62), (6.98, 11.72), (7.16, 11.92), (7.20, 12.02), (7.20, 12.14), (XI, 12.14)]
    prism(m, "sand", p, (0, 0, 0), X, Z, Y, -YI - 0.02, YI + 0.02)
    prism(m, "copper", [(6.02, 12.12), (7.14, 12.12), (7.24, 12.34), (7.10, 12.34), (7.02, 12.20), (6.40, 12.24), (6.02, 12.42)], (0, 0, 0), X, Z, Y,
          -YI - 0.02, YI + 0.02)
    for i in range(NB * 4):
        y = LINES[0] + BAY / 4 * (i + 0.5)
        box(m, "sand", XO - 0.02, 7.02, y - 0.13, y + 0.13, 11.38, 11.70, drop=lambda n, c: n.x < -0.9 or n.z > 0.9)
    box(m, "iron", XC - 0.16, XC + 0.16, -YI - 0.02, YI + 0.02, TT - 0.07, TT + 0.12, 0.04, "y")    # crown of the stacks
    box(m, "walnut", XC - 0.1, XI + 0.01, -YI - 0.02, YI + 0.02, PL - 0.01, FL - 0.004, drop=lambda n, c: n.z < -0.9)
    box(m, "marble", 3.02, XC - 0.08, -YI - 0.02, YI + 0.02, PL - 0.01, FL + 0.004, 0.012, "y", lambda n, c: n.z < -0.9)
    return m


vault_z = lambda x, d=0.0: VC + math.sqrt((VR + d) ** 2 - x * x)
A0 = math.acos(VX / VR)                     # springing angle


def m_rib(main):
    m = Mesh("Vault rib" if main else "Glazing bar")
    w, dpt = (0.075, 0.34) if main else (0.022, 0.10)
    a1 = math.acos(1.12 / VR)
    for s in (0, 1):
        a, b = (A0 - 0.02, a1) if not s else (math.pi - a1, math.pi - A0 + 0.02)
        arch(m, "iron", 0, VC, VR - dpt, VR + 0.03, -w, w, a, b, 9 if main else 6, lambda n, c: False)
    if not main:
        return m
    arch(m, "iron", 0, VC, VR - 0.40, VR - 0.33, -0.13, 0.13, A0, math.pi - A0, 16)
    for s in (-1, 1):                       # posts rise from the stacks and branch to the rib
        box(m, "iron", min(s * XC, s * XI) - 0.0, max(s * XC, s * XI), -0.06, 0.06, TT - 0.18, TT + 0.04, drop=lambda n, c: abs(n.x) > 0.9)
        x = s * XC
        lathe(m, "iron", [(0.11, TT + 0.10), (0.11, TT + 0.20), (0.055, TT + 0.32), (0.05, 13.2), (0.09, 13.26), (0.05, 13.34),
                          (0.045, vault_z(XC, -0.36))], x, 0, 6)
        for d, z1 in ((-1.25, 0), (1.25, 0)):
            q = [(x + d * t, 0, 13.3 + (vault_z(x + d, -0.36) - 13.3) * (1 - math.sqrt(1 - t * t * 0.98))) for t in (0, 0.45, 0.8, 1.0)]
            sweep(m, "iron", q, lambda p, i: [(p[0] + a * 0.028, b * 0.028, p[2] + c * 0.028) for a, b, c in ((-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0))])
    lathe(m, "brass", [(0, vault_z(0) - 1.15), (0.07, vault_z(0) - 1.05), (0.03, vault_z(0) - 0.90), (0.03, vault_z(0) - 0.36)], 0, 0, 8)
    return m


def m_roof():
    m = Mesh("Glass vault and lantern")
    a1 = math.acos(1.15 / VR)
    L = YI + 0.02
    for s in (1, -1):
        an = lin(A0, a1, 7)
        for a, b in zip(an, an[1:]):
            P = lambda q, y: (s * VR * math.cos(q), y, VC + VR * math.sin(q))
            m.quad([P(a, -L), P(b, -L), P(b, L), P(a, L)], "roof", (s * math.cos(a), 0, math.sin(a)))
        for a in an[1:-1]:
            c, z = s * math.cos(a), math.sin(a)
            rod(m, "iron", (c * (VR - 0.03), -L, VC + z * (VR - 0.03)), (c * (VR - 0.03), L, VC + z * (VR - 0.03)), 0.045)
        z0 = vault_z(1.15)
        box(m, "copper", s * 1.15 - 0.09, s * 1.15 + 0.09, -L, L, z0 - 0.16, z0 + 0.22, 0.02, "y")
        box(m, "iron", s * 1.15 - 0.06, s * 1.15 + 0.06, -11.4, 11.4, z0 + 1.02, z0 + 1.14)
        m.quad([(s * 1.15, -11.4, z0 + 0.2), (s * 1.15, 11.4, z0 + 0.2), (s * 1.15, 11.4, z0 + 1.04), (s * 1.15, -11.4, z0 + 1.04)], "roof", (s, 0, 0))
        for i in range(29):
            y = -11.34 + 22.68 * i / 28
            box(m, "iron", s * 1.15 - 0.03, s * 1.15 + 0.03, y - 0.03, y + 0.03, z0 + 0.2, z0 + 1.04, drop=lambda n, c: abs(n.z) > 0.9)
        zr = z0 + 1.10
        m.quad([(s * 1.40, -11.6, zr + 0.055), (s * 1.40, 11.6, zr + 0.055), (0, 11.6, zr + 0.69), (0, -11.6, zr + 0.69)], "roof", (s, 0, 2))
        box(m, "copper", s * 1.40 - 0.05, s * 1.40 + 0.05, -11.66, 11.66, zr - 0.02, zr + 0.09, 0.02, "y")
        box(m, "iron", min(s * 1.1, s * 1.4), max(s * 1.1, s * 1.4), -11.4, 11.4, zr - 0.03, zr + 0.01)
        for i in range(16):                 # glazing bars
            y = -11.6 + 23.2 * i / 15
            rod(m, "copper", (s * 1.42, y, zr + 0.065), (0, y, zr + 0.70), 0.030)
        for e in (-1, 1):                   # flat copper between the lantern and the end wall
            box(m, "copper", min(0, s * 1.1), max(0, s * 1.1), min(e * 11.4, e * L), max(e * 11.4, e * L), z0 + 0.02, z0 + 0.16, drop=lambda n, c: abs(n.x) > 0.9)
    zr = vault_z(1.15) + 1.10
    rod(m, "copper", (0, -11.75, zr + 0.70), (0, 11.75, zr + 0.70), 0.075, 6, True)
    for e in (-1, 1):
        prism(m, "copper", [(-1.18, zr - 0.95), (1.18, zr - 0.95), (1.18, zr), (0, zr + 0.62), (-1.18, zr)], (0, 0, 0), X, Z, Y,
              min(e * 11.36, e * 11.44), max(e * 11.36, e * 11.44))
        lathe(m, "brass", [(0.10, zr + 0.70), (0.05, zr + 0.86), (0.13, zr + 1.0), (0.05, zr + 1.13), (0, zr + 1.42)], 0, e * 11.6, 8)
    return m


def m_front():
    """End wall: deep arched portal, open-book relief, fan light under a curved gable."""
    m = Mesh("Portal front")
    R, SP, LR, LZ = 2.9, 5.6, 2.35, 11.55
    for s in (-1, 1):
        box(m, "brick", min(s * R, s * 7.1), max(s * R, s * 7.1), YI, YO, PL - 0.01, LZ, drop=lambda n, c: abs(n.z) > 0.9)
        # splayed door jamb with nook shafts
        box(m, "sand", s * 3.16 - 0.29, s * 3.16 + 0.29, YI - 0.07, YO + 0.08, PL - 0.01, SP, 0.05, "z", lambda n, c: abs(n.z) > 0.9)
        lathe(m, "sand", [(0.30, PL - 0.01), (0.30, 0.62), (0.25, 0.70), (0.19, 0.82), (0.16, 0.90), (0.15, 4.92), (0.19, 4.97), (0.17, 5.04),
                          (0.30, 5.36)], s * 3.45, YO + 0.17, 12)
        box(m, "sand", s * 3.36 - 0.52, s * 3.36 + 0.52, YI - 0.12, YO + 0.50, 5.34, SP + 0.04, 0.05, "x")
        # wall lamp
        rod(m, "iron", (s * 4.85, YO - 0.02, 4.1), (s * 4.85, YO + 0.34, 4.28), 0.025)
        lathe(m, "iron", [(0, 3.42), (0.10, 3.50), (0.14, 3.55), (0, 3.56)], s * 4.85, YO + 0.34, 6)
        lathe(m, "globe", [(0.11, 3.55), (0.17, 4.02)], s * 4.85, YO + 0.34, 6)
        lathe(m, "iron", [(0, 4.01), (0.23, 4.02), (0.12, 4.18), (0.04, 4.26), (0, 4.40)], s * 4.85, YO + 0.34, 6)
        # recessed sandstone panel beside the arch
        for z0, z1 in ((1.3, 3.0), (6.4, 10.2)):
            for a, b, c, d in ((4.25, 5.55, z0, z0 + 0.14), (4.25, 5.55, z1 - 0.14, z1), (4.25, 4.39, z0 + 0.1, z1 - 0.1), (5.41, 5.55, z0 + 0.1, z1 - 0.1)):
                box(m, "sand", min(s * a, s * b), max(s * a, s * b), YO - 0.02, YO + 0.07, c, d, drop=lambda n, c: n.y < -0.9)
            m.quad([(s * 4.35, YO + 0.012, z0 + 0.1), (s * 5.45, YO + 0.012, z0 + 0.1), (s * 5.45, YO + 0.012, z1 - 0.1), (s * 4.35, YO + 0.012, z1 - 0.1)],
                   "walnut" if z0 < 5 else "books", Y, None if z0 < 5 else [(0.0, 0.001), (0.69, 0.001), (0.69, 0.79), (0.0, 0.79)])
        for z in (7.02, 7.86, 8.70, 9.36):  # the stacks, announced on the facade
            box(m, "iron", s * 4.90 - 0.53, s * 4.90 + 0.53, YO - 0.02, YO + 0.05, z - 0.03, z, drop=lambda n, c: n.y < -0.9)
    xs = [-R * math.cos(math.pi * i / 20) for i in range(21)]
    curtain(m, "brick", xs, lambda x: SP + math.sqrt(max(0, R * R - x * x)), lambda x: LZ, YI, YO)
    for i in range(17):                     # voussoirs, every other one proud
        a, g = math.pi * i / 17, 0.012
        k = i == 8
        out = 0.62 if k else (0.50 if i % 2 else 0.42)
        d = 0.20 if k else (0.13 if i % 2 else 0.08)
        arch(m, "sand", 0, SP, R - 0.03, R + out, YI - 0.06, YO + d, a + g, a + math.pi / 17 - g, 2 if not k else 1)
    top = lambda x: max(12.42, VC + math.sqrt(max(0, (VR + 0.42) ** 2 - x * x)))
    lx = [-LR * math.cos(math.pi * i / 14) for i in range(15)]
    gx = lin(LR, 7.1, 9)
    for s in (-1, 1):
        curtain(m, "brick", [s * x for x in (gx if s > 0 else gx[::-1])], lambda x: LZ - 0.01, top, YI, YO, True)
    curtain(m, "brick", lx, lambda x: LZ + math.sqrt(max(0, LR * LR - x * x)), top, YI, YO)
    cop = lin(-7.1, 7.1, 26)
    sweep(m, "sand", cop, lambda x, i: [(x, y, top(x) + z) for y, z in ((YI - 0.10, -0.04), (YO + 0.18, -0.04), (YO + 0.18, 0.12), (0.5 * (YI + YO), 0.24),
                                                                       (YI - 0.10, 0.12))])
    box(m, "sand", -7.2, 7.2, YI - 0.08, YO + 0.16, LZ - 0.34, LZ - 0.02, 0.06, "x")
    box(m, "sand", -7.15, 7.15, YO - 0.03, YO + 0.10, PL - 0.01, 0.95, 0.03, "x", lambda n, c: n.y < -0.9 or n.z < -0.9)
    arch(m, "sand", 0, LZ, LR - 0.02, LR + 0.26, YI - 0.05, YO + 0.10, 0, math.pi, 18)
    ym = YI + 0.42                          # fan light
    vs = [(0, ym, LZ)] + [(LR * math.cos(math.pi * i / 16), ym, LZ + LR * math.sin(math.pi * i / 16)) for i in range(17)]
    m.add(vs, [[0, i, i + 1] for i in range(1, 17)], "lit", False)
    for i in range(1, 8):
        a = math.pi * i / 8
        rod(m, "iron", (0.5 * math.cos(a), ym, LZ + 0.5 * math.sin(a)), (LR * math.cos(a), ym, LZ + LR * math.sin(a)), 0.045)
    for r0, r1 in ((0.42, 0.56), (1.38, 1.48)):
        arch(m, "iron", 0, LZ, r0, r1, ym - 0.06, ym + 0.06, 0, math.pi, 14)
    box(m, "iron", -LR, LR, ym - 0.07, ym + 0.07, LZ - 0.03, LZ + 0.07)
    for s in (-1, 1):                       # open book above the keystone
        page = lambda g, dz: [(0, 9.62 - g + dz), (s * (1.28 + g), 9.86 - g + dz), (s * (1.28 + g), 10.86 + g + dz), (s * 0.7, 10.90 + g + dz), (0, 10.68 + g + dz)]
        prism(m, "brass", page(0.09, 0), (0, 0, 0), X, Z, Y, YO - 0.03, YO + 0.10, lambda n, c: n.y < -0.9)
        prism(m, "sand", page(0.0, 0), (0, 0, 0), X, Z, Y, YO - 0.03, YO + 0.20, lambda n, c: n.y < -0.9)
        for k in range(5):
            z = 9.86 + 0.17 * k
            L2 = 1.12 if k % 2 else 0.98
            prism(m, "brass", [(s * 0.16, z), (s * L2, z + 0.19 * L2), (s * L2, z + 0.19 * L2 + 0.045), (s * 0.16, z + 0.045)], (0, 0, 0), X, Z, Y,
                  YO + 0.19, YO + 0.215, lambda n, c: n.y < -0.9)
    zt = top(0) + 0.2                       # gable finial
    lathe(m, "sand", [(0.36, zt - 0.04), (0.36, zt + 0.14), (0.20, zt + 0.24), (0.13, zt + 0.42), (0.24, zt + 0.50), (0, zt + 0.50)], 0, 0.5 * (YI + YO), 8, phase=TAU / 16, soft=False)
    lathe(m, "brass", [(0.10, zt + 0.48), (0.24, zt + 0.62), (0.30, zt + 0.80), (0.24, zt + 0.98), (0.06, zt + 1.10), (0.03, zt + 1.45), (0, zt + 1.5)],
          0, 0.5 * (YI + YO), 10)
    box(m, "marble", -2.88, 2.88, YI - 0.01, YO + 0.02, PL - 0.01, FL, 0.0, drop=lambda n, c: n.z < -0.9)
    return m


def m_turret():
    m = Mesh("Stair turret")
    x, y, p8 = 6.98, 13.42, TAU / 16
    lathe(m, "brick", [(0.86, PL - 0.01), (0.86, 13.3)], x, y, 8, phase=p8, soft=False)
    for z, r, h in ((PL - 0.01, 0.98, 0.95), (4.35, 0.92, 0.22), (8.05, 0.92, 0.22), (11.3, 0.94, 0.30)):
        lathe(m, "sand", [(r - 0.10, z), (r, z + 0.02), (r, z + h * 0.8), (r - 0.09, z + h)], x, y, 8, phase=p8, soft=False)
    lathe(m, "sand", [(0.84, 12.95), (0.96, 13.12), (1.04, 13.20), (1.04, 13.38), (0.60, 13.42)], x, y, 8, phase=p8, soft=False)
    lathe(m, "copper", [(0.98, 13.36), (0.90, 13.62), (0.76, 14.05), (0.66, 14.45), (0.46, 14.95), (0.20, 15.55), (0.07, 16.05), (0, 16.1)], x, y, 8, phase=p8, soft=False)
    lathe(m, "brass", [(0.08, 16.0), (0.14, 16.12), (0.05, 16.24), (0.02, 16.75), (0, 16.8)], x, y, 8)
    for ang in (0, math.pi / 2):            # slit lights on the open faces
        U = Vector((-math.sin(ang), math.cos(ang), 0))
        N = Vector((math.cos(ang), math.sin(ang), 0))
        o = Vector((x, y, 0)) + N * (0.86 * math.cos(p8))
        for z0, z1 in ((2.0, 3.6), (5.6, 7.2), (9.2, 10.6)):
            f = lambda a, z, d: tuple(o + U * a + N * d + Vector((0, 0, z)))
            m.quad([f(-0.12, z0, 0.012), f(0.12, z0, 0.012), f(0.12, z1, 0.012), f(-0.12, z1, 0.012)], "lit", N)
            for a0, a1, b0, b1 in ((-0.2, -0.11, z0, z1), (0.11, 0.2, z0, z1), (-0.24, 0.24, z1 - 0.01, z1 + 0.14), (-0.24, 0.24, z0 - 0.12, z0 + 0.01)):
                prism(m, "sand", [(a0, b0), (a1, b0), (a1, b1), (a0, b1)], o, U, Z, N, -0.02, 0.06, lambda n, c, N=N: n.dot(N) < -0.9)
    return m


def m_plinth():
    m = Mesh("Plinth and steps")
    down = lambda n, c: n.z < -0.9
    ring = lambda x, y, z: [(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    m.add(ring(7.72, 14.1, 0) + ring(7.72, 14.1, 0.12) + ring(7.60, 13.98, PL),
          [[3, 2, 1, 0], [8, 9, 10, 11]] + [[a + i, a + (i + 1) % 4, a + 4 + (i + 1) % 4, a + 4 + i] for a in (0, 4) for i in range(4)], "sand", True, down)
    for e in (-1, 1):
        for x in (-6.98, 6.98):
            lathe(m, "sand", [(1.10, 0.0), (1.10, PL), (0, PL + 0.002)], x, e * 13.38, 8, phase=TAU / 16)
        box(m, "marble", -3.7, 3.7, min(e * 14.0, e * 14.42), max(e * 14.0, e * 14.42), 0, 0.12, 0.02, "x", down)
    return m


# ------------------------------------------------------------------ assembly
def assemble():
    shelves = [m_shelf(s).data() for s in (3, 8, 21, 34, 55, 89)]
    up, col, beam, deck, land = (f.data() for f in (m_upright(), m_column(), m_beam(), m_deck(False), m_deck(True)))
    bal, globe, stair = m_rail().data(), m_globe().data(), m_stair().data()
    walls, butt = [m_wall(k).data() for k in (0, 1)], m_buttress().data()
    desks, flags = [m_desk(s).data() for s in (5, 6, 7)], [m_flag(k).data() for k in range(4)]
    for s in (1, -1):
        tag = "east" if s > 0 else "west"
        for i, y in enumerate(CENTRES):
            for t, z in enumerate(TIERS):
                place(shelves[(i * 5 + t * 3 + (s > 0) * 2) % 6], f"Stack {tag} {i + 1}-{t + 1}", (0, y, z), s)
                place(beam, f"Girder {tag} {i + 1}-{t + 1}", (0, y, z), s)
                if t:
                    place(land if i == STAIR[s] else deck, f"Floor {tag} {i + 1}-{t + 1}", (0, y, z), s)
                    place(bal, f"Balustrade {tag} {i + 1}-{t + 1}", (0, y, z), s)
            place(walls[(i + (s > 0)) % 2], f"Window bay {tag} {i + 1}", (0, y, 0), s)
            if i != STAIR[s] and i not in (0, NB - 1):
                place(desks[i % 3], f"Desk {tag} {i + 1}", (0, y, FL), s)
        for i, y in enumerate(LINES):
            for t, z in enumerate(TIERS):
                if 0 < i < NB:
                    place(col, f"Column {tag} {i}-{t + 1}", (0, y, z), s)
                    place(up, f"Upright {tag} {i}-{t + 1}", (0, y, z), s)
                    if t == 0 or (t == 2 and i % 2):
                        place(globe, f"Lamp {tag} {i}-{t + 1}", (0, y, z), s)
            if 0 < i < NB:
                place(butt, f"Buttress {tag} {i}", (0, y, 0), s)
        place(stair, f"Spiral stair {tag}", (0, CENTRES[STAIR[s]], 0), s)
    eaves, front, tur = m_eaves().data(), m_front().data(), m_turret().data()
    tur2 = tur.copy()                       # mirrored twin, faces turned back outward
    tur2.transform(Matrix.Scale(-1, 4, X))
    tur2.flip_normals()
    for s in (1, -1):
        place(eaves, f"Eaves {s}", side=s)
        place(front, f"Portal {s}", side=s)
        place(tur, f"Turret A{s}", side=s)
        place(tur2, f"Turret B{s}", side=s)
    rib, bar = m_rib(True).data(), m_rib(False).data()
    for i, y in enumerate(LINES[1:-1]):
        place(rib, f"Rib {i + 1}", (0, y, 0))
    for i, y in enumerate(CENTRES):
        for k in (-1, 1):
            place(bar, f"Glazing bar {i + 1}{k + 1}", (0, y + k * BAY / 6, 0))
    place(m_roof().data(), "Vault")
    place(m_plinth().data(), "Plinth")
    for i in range(5):
        for j in range(20):
            x, y = (i - 2) * 1.2, -13 + 1.3 * (j + 0.5)
            path = (0.007, 0.003, 0.0)[abs(i - 2)]       # the middle of the aisle is trodden down
            ob = place(flags[rnd.randrange(4)], f"Flag {i}-{j}", (x, y, FL - path - rnd.uniform(0, 0.003)))
            ob.rotation_euler = (rnd.uniform(-0.002, 0.002), rnd.uniform(-0.002, 0.002), math.pi * rnd.randrange(2))


def export(path):
    with tempfile.TemporaryDirectory() as tmp:
        glb = pathlib.Path(tmp) / "p011.glb"
        bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", export_yup=True, export_apply=False, export_animations=False,
                                  export_skins=False, export_morph=False, export_extras=False, export_cameras=False, export_lights=False,
                                  export_image_format="JPEG", export_image_quality=76)
        raw = glb.read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + n])
    size = doc["buffers"][0]["byteLength"]
    data = raw[28 + n:28 + n + size]
    doc["buffers"] = [{"byteLength": size, "uri": "data:application/octet-stream;base64," + base64.b64encode(data).decode()}]
    mats = {x["name"]: x for x in doc["materials"]}
    keep = {"KHR_materials_clearcoat", "KHR_materials_emissive_strength", "KHR_texture_transform"}
    for x in mats.values():
        ext = {k: v for k, v in x.pop("extensions", {}).items() if k in keep}
        if ext:
            x["extensions"] = ext
    iron, brass = mats["BottleGreenCastIron"], mats["BurnishedBrass"]       # brass shares the casting relief
    brass["normalTexture"] = dict(iron["normalTexture"], scale=0.35)
    doc.pop("extensionsRequired", None)
    doc["extensionsUsed"] = sorted({k for x in mats.values() for k in x.get("extensions", {})})
    path.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    print("EXPORTED", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = pathlib.Path(args[args.index("--out") + 1]) if "--out" in args else pathlib.Path(__file__).resolve().parent / "part.gltf"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    make_materials()
    assemble()
    export(out)
