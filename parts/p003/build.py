"""Procedural generator for p003: Brutalist Botanical Conservatory."""
import math
import bpy
import bmesh
from mathutils import Matrix, Vector


def _h2(ix, iy, seed):
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _vn(x, y, seed):
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
    a, b = _h2(ix, iy, seed), _h2(ix + 1, iy, seed)
    c, d = _h2(ix, iy + 1, seed), _h2(ix + 1, iy + 1, seed)
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def _fbm(u, v, freq, seed):
    val, amp, f = 0.0, 0.5, freq
    for k in range(3):
        val += amp * _vn(u * f, v * f, seed + k * 37)
        f *= 2.03
        amp *= 0.5
    return val


def _pbr_mat(name, rgb, rough, metal, pat, seed, coat=(0.0, 0.2), sz=256):
    mat = bpy.data.materials.new(name)
    mat.use_backface_culling = False
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if coat[0] > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat[0]
        bsdf.inputs["Coat Roughness"].default_value = coat[1]

    alb = [0.0] * (sz * sz * 4)
    orm = [0.0] * (sz * sz * 4)
    hmap = [0.0] * (sz * sz)

    for j in range(sz):
        v = j / sz
        for i in range(sz):
            u = i / sz
            idx = (j * sz + i) * 4
            n = _fbm(u, v, 8.0, seed)
            h, rv, mv = n, rough + (n - 0.5) * 0.14, metal
            cr, cg, cb = rgb
            if pat == "concrete":
                plank = math.floor(v * 14.0)
                fv = (v * 14.0) % 1.0
                seam = min(fv, 1.0 - fv)
                grain = _fbm(u * 6.0, v * 1.5, 4.0, seed + int(plank))
                pv = (_h2(int(plank), 3, seed) - 0.5) * 0.04 + (grain - 0.5) * 0.04
                if seam < 0.055:
                    h *= 0.2
                    cr *= 0.72
                    cg *= 0.72
                    cb *= 0.72
                else:
                    cr += pv
                    cg += pv
                    cb += pv
            elif pat == "iron":
                st = _fbm(u, v, 14.0, seed + 5)
                h = 0.5 * n + 0.5 * st
                cr += (st - 0.5) * 0.03
                cg += (st - 0.5) * 0.03
                cb += (st - 0.5) * 0.03
            elif pat == "foliage":
                vein = abs(math.sin((u * 10.0 + v * 4.0 + n * 1.6) * math.pi))
                h = 0.6 * vein + 0.4 * n
                cr += (vein - 0.5) * 0.02
                cg += (vein - 0.5) * 0.07
                cb += (vein - 0.5) * 0.02
            elif pat == "skylight":
                streak = _fbm(u * 18.0, v * 2.0, 6.0, seed + 9)
                h = 0.4 * n + 0.6 * streak
                cb += (streak - 0.5) * 0.04
                cg += (streak - 0.5) * 0.03
                rv = max(0.08, rough - streak * 0.15)

            hmap[j * sz + i] = h
            alb[idx] = min(1.0, max(0.0, cr))
            alb[idx + 1] = min(1.0, max(0.0, cg))
            alb[idx + 2] = min(1.0, max(0.0, cb))
            alb[idx + 3] = 1.0
            orm[idx] = 1.0
            orm[idx + 1] = min(1.0, max(0.05, rv))
            orm[idx + 2] = min(1.0, max(0.0, mv))
            orm[idx + 3] = 1.0

    nrm = [0.0] * (sz * sz * 4)
    stren = 2.8 if pat == "concrete" else 1.8
    for j in range(sz):
        jm, jp = (j - 1) % sz, (j + 1) % sz
        for i in range(sz):
            im, ip = (i - 1) % sz, (i + 1) % sz
            dx = (hmap[j * sz + ip] - hmap[j * sz + im]) * stren
            dy = (hmap[jp * sz + i] - hmap[jm * sz + i]) * stren
            nx, ny, nz = -dx, -dy, 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            idx = (j * sz + i) * 4
            nrm[idx], nrm[idx + 1], nrm[idx + 2], nrm[idx + 3] = 0.5 + 0.5 * nx * inv, 0.5 + 0.5 * ny * inv, 0.5 + 0.5 * nz * inv, 1.0

    def _pk(iname, data, srgb):
        im = bpy.data.images.new(iname, sz, sz, alpha=False)
        im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
        im.pixels.foreach_set(data)
        im.pack()
        return im

    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = _pk(f"{name}_normal", nrm, False)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = _pk(f"{name}_albedo", alb, True)
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])

    to = nt.nodes.new("ShaderNodeTexImage")
    to.image = _pk(f"{name}_orm", orm, False)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(to.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    return mat


def _scalar_mat(name, rgba, rough, metal, em=None, em_str=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_backface_culling = False
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if em is not None:
        bsdf.inputs["Emission Color"].default_value = (*em, 1.0)
        bsdf.inputs["Emission Strength"].default_value = em_str
    return mat


def _pt(x, y, z):
    return Vector((x, -z, y))


def _box(bm, x0, x1, y0, y1, z0, z1, mi):
    m = Matrix.Translation(_pt(0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1))) @ Matrix.Diagonal(
        (max(1e-4, abs(x1 - x0)), max(1e-4, abs(z1 - z0)), max(1e-4, abs(y1 - y0)), 1.0)
    )
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    vs = set(ret["verts"])
    for f in bm.faces:
        if all(v in vs for v in f.verts):
            f.material_index = mi


def _cyl(bm, cx, y0, y1, cz, r0, r1, segs, mi):
    h = abs(y1 - y0)
    m = Matrix.Translation(_pt(cx, 0.5 * (y0 + y1), cz))
    ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r0, radius2=r1, depth=h, matrix=m)
    vs = set(ret["verts"])
    for f in bm.faces:
        if all(v in vs for v in f.verts):
            f.material_index = mi


def _parabolic_rib(bm, zc, depth, span_x, y_base, y_peak, thick_x, thick_y, segs, mi):
    rings = []
    for i in range(segs + 1):
        t = -1.0 + 2.0 * (i / segs)
        x = span_x * t
        y = y_base + (y_peak - y_base) * (1.0 - t * t)
        # Normal offset roughly outward
        nx = 2.0 * (y_peak - y_base) * t / span_x
        ny = 1.0
        ln = math.sqrt(nx * nx + ny * ny)
        ox = (nx / ln) * thick_x
        oy = (ny / ln) * thick_y
        pts = [
            _pt(x, y, zc - 0.5 * depth),
            _pt(x + ox, y + oy, zc - 0.5 * depth),
            _pt(x + ox, y + oy, zc + 0.5 * depth),
            _pt(x, y, zc + 0.5 * depth),
        ]
        rings.append([bm.verts.new(p) for p in pts])
    for i in range(segs):
        a, b = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm.faces.new((a[k], a[kn], b[kn], b[k]))
            f.material_index = mi
    for ring, rev in ((rings[0], True), (rings[-1], False)):
        f = bm.faces.new(list(reversed(ring)) if rev else ring)
        f.material_index = mi


def _arch(bm, cx, cy, cz, r_in, r_out, depth, segs, mi):
    rings = []
    for i in range(segs + 1):
        th = math.pi * (i / segs)
        ct, st = math.cos(th), math.sin(th)
        pts = [
            _pt(cx + r_in * ct, cy + r_in * st, cz - 0.5 * depth),
            _pt(cx + r_out * ct, cy + r_out * st, cz - 0.5 * depth),
            _pt(cx + r_out * ct, cy + r_out * st, cz + 0.5 * depth),
            _pt(cx + r_in * ct, cy + r_in * st, cz + 0.5 * depth),
        ]
        rings.append([bm.verts.new(p) for p in pts])
    for i in range(segs):
        a, b = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm.faces.new((a[k], a[kn], b[kn], b[k]))
            f.material_index = mi
    for ring, rev in ((rings[0], True), (rings[-1], False)):
        f = bm.faces.new(list(reversed(ring)) if rev else ring)
        f.material_index = mi


def _add_fern_cluster(bm, cx, cy, cz, scale, seed, mat_soil, mat_leaf):
    # Grounded soil mound overlapping planter bed
    m = Matrix.Translation(_pt(cx, cy + 0.14 * scale, cz)) @ Matrix.Diagonal((0.75 * scale, 0.75 * scale, 0.36 * scale, 1.0))
    ret = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0, matrix=m)
    vs = set(ret["verts"])
    for f in bm.faces:
        if all(v in vs for v in f.verts):
            f.material_index = mat_soil

    n_fronds = 9
    for k in range(n_fronds):
        ang = 2.0 * math.pi * (k / n_fronds) + (_h2(k, seed, 11) - 0.5) * 0.35
        ca, sa = math.cos(ang), math.sin(ang)
        length = (1.15 + 0.45 * _h2(k, seed, 23)) * scale
        arch_h = (0.85 + 0.35 * _h2(k, seed, 31)) * scale
        segs = 5
        rings = []
        for s in range(segs + 1):
            t = s / segs
            r = t * length
            y = cy + 0.08 * scale + arch_h * math.sin(t * math.pi * 0.78) - 0.18 * scale * (t * t)
            w = (0.20 * math.sin(t * math.pi * 0.85) + 0.06) * scale
            thk = 0.035 * scale
            px, pz = cx + ca * r, cz + sa * r
            nx, nz = -sa * w, ca * w
            p0 = _pt(px - nx, y, pz - nz)
            p1 = _pt(px + nx, y, pz + nz)
            p2 = _pt(px + nx * 0.5, y + thk, pz + nz * 0.5)
            p3 = _pt(px - nx * 0.5, y + thk, pz - nz * 0.5)
            rings.append([bm.verts.new(p) for p in (p0, p1, p2, p3)])
        for s in range(segs):
            a, b = rings[s], rings[s + 1]
            for j in range(4):
                jn = (j + 1) % 4
                f = bm.faces.new((a[j], a[jn], b[jn], b[j]))
                f.material_index = mat_leaf
        f0 = bm.faces.new(list(reversed(rings[0])))
        f0.material_index = mat_leaf
        f1 = bm.faces.new(rings[-1])
        f1.material_index = mat_leaf


def _fin(name, bm, mats, uv_scale=0.18):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            co = lp.vert.co
            lp[uv].uv = (co.x * uv_scale, co.y * uv_scale) if az >= ax and az >= ay else ((co.y * uv_scale, co.z * uv_scale) if ax >= ay else (co.x * uv_scale, co.z * uv_scale))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    m_conc = _pbr_mat("BoardFormedConcrete", (0.281, 0.275, 0.258), 0.68, 0.35, "concrete", 601)
    m_iron = _pbr_mat("BlackenedCastIron", (0.087, 0.090, 0.094), 0.51, 0.68, "iron", 602)
    m_soil = _scalar_mat("DarkWetHumusSoil", (0.075, 0.052, 0.035, 1.0), 0.92, 0.0)
    m_lamp = _scalar_mat("WarmBotanicalSconce", (0.98, 0.72, 0.32, 1.0), 0.22, 0.0, em=(1.0, 0.58, 0.19), em_str=4.8)
    m_leaf = _pbr_mat("DeepEmeraldFoliage", (0.026, 0.182, 0.047), 0.39, 0.17, "foliage", 603, coat=(0.25, 0.22))
    m_sky = _pbr_mat("RainStreakedSkylight", (0.031, 0.072, 0.089), 0.32, 0.22, "skylight", 604, coat=(0.88, 0.08))
    mats = [m_conc, m_iron, m_soil, m_lamp, m_leaf, m_sky]
    CONC, IRON, SOIL, LAMP, LEAF, SKY = 0, 1, 2, 3, 4, 5

    # 1. Concrete_Podium_Walkway: X=[-13.95,13.95], Y=[0.00,0.98], Z=[-14.42,14.42]
    bm = bmesh.new()
    _box(bm, -13.95, 13.95, 0.00, 0.48, -14.42, 14.42, CONC)
    for sx in (-1, 1):
        _box(bm, sx * 4.55, sx * 13.90, 0.45, 0.98, -14.40, 14.40, CONC)
    _box(bm, -4.59, 4.59, 0.44, 0.61, -14.38, 14.38, IRON)
    for gz in range(-13, 14, 2):
        _box(bm, -4.50, 4.50, 0.48, 0.62, gz - 0.12, gz + 0.12, IRON)
    _fin("Concrete_Podium_Walkway", bm, mats)

    # 2. Brutalist_Portals: X=[-13.90,13.90], Y=[0.00,17.95], Z=[-14.495,14.495]
    bm = bmesh.new()
    for sz in (-1, 1):
        z0, z1 = min(sz * 13.30, sz * 14.45), max(sz * 13.30, sz * 14.45)
        _box(bm, -13.90, -5.85, 0.00, 14.20, z0, z1, CONC)
        _box(bm, 5.85, 13.90, 0.00, 14.20, z0, z1, CONC)
        _box(bm, -6.20, 6.20, 11.40, 15.80, z0, z1, CONC)
        _box(bm, -10.40, 10.40, 14.10, 16.00, z0 - 0.04, z1 + 0.04, CONC)
        _box(bm, -6.40, 6.40, 15.90, 17.95, z0 - 0.04, z1 + 0.04, CONC)
        _arch(bm, 0.0, 5.85, sz * 13.88, 5.65, 6.20, 1.22, 22, IRON)
        for sx in (-1, 1):
            _box(bm, sx * 5.55, sx * 6.05, 0.00, 5.95, z0 - 0.04, z1 + 0.04, IRON)
            # Battered corner buttresses
            _box(bm, sx * 11.50, sx * 13.90, 0.00, 13.10, z0 - 0.04, z1 + 0.04, CONC)
            # Cantilevered window planter boxes (upper + lower)
            for py0, py1 in ((2.05, 2.85), (7.10, 7.80)):
                _box(bm, sx * 7.60, sx * 11.30, py0, py1, sz * 13.55, sz * 14.45, CONC)
                _box(bm, sx * 7.80, sx * 11.10, py1 - 0.14, py1 + 0.12, sz * 13.60, sz * 14.35, SOIL)
            # Glowing sconces flanking portal arch
            _box(bm, sx * 6.80, sx * 7.20, 5.20, 5.55, sz * 14.00, sz * 14.32, IRON)
            _cyl(bm, sx * 7.00, 5.15, 5.95, sz * 14.22, 0.26, 0.26, 10, LAMP)
    _fin("Brutalist_Portals", bm, mats)

    # 3. Concrete_Vault_Ribs: X=[-13.825,13.825], Y=[0.00,18.24], Z=[-13.80,13.80]
    bm = bmesh.new()
    _box(bm, -2.55, 2.55, 16.40, 18.24, -13.80, 13.80, CONC)
    for sx in (-1, 1):
        _box(bm, sx * 11.50, sx * 13.825, 0.00, 7.60, -13.80, 13.80, CONC)
        _box(bm, sx * 11.15, sx * 11.75, 7.35, 8.20, -13.70, 13.70, IRON)
    for rz in (-11.5, -6.9, -2.3, 2.3, 6.9, 11.5):
        _parabolic_rib(bm, rz, 1.35, 12.20, 7.20, 16.65, 1.15, 1.30, 22, CONC)
        for sx in (-1, 1):
            _box(bm, sx * 11.20, sx * 13.80, 0.00, 7.80, rz - 0.72, rz + 0.72, CONC)
            _box(bm, sx * 10.60, sx * 11.55, 5.05, 5.35, rz - 0.18, rz + 0.18, IRON)
            _cyl(bm, sx * 10.72, 4.90, 5.52, rz, 0.22, 0.22, 10, LAMP)
    _fin("Concrete_Vault_Ribs", bm, mats)

    # 4. Rain_Skylight_Glazing: X=[-12.24,12.24], Y=[2.70,17.04], Z=[-13.30,13.30]
    bm = bmesh.new()
    for sx in (-1, 1):
        # Sloped skylight glass planes nested between concrete arch ribs
        pts_g = [
            _pt(sx * 12.10, 7.85, -13.30), _pt(sx * 2.25, 16.85, -13.30),
            _pt(sx * 2.25, 17.04, -13.30), _pt(sx * 12.10, 8.06, -13.30),
            _pt(sx * 12.10, 7.85, 13.30), _pt(sx * 2.25, 16.85, 13.30),
            _pt(sx * 2.25, 17.04, 13.30), _pt(sx * 12.10, 8.06, 13.30),
        ]
        gv = [bm.verts.new(p) for p in pts_g]
        for q in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            f = bm.faces.new([gv[idx] for idx in q])
            f.material_index = SKY
        # Iron mullion frames & side bay frames reaching Y=2.70
        _box(bm, sx * 11.95, sx * 12.24, 2.70, 8.20, -13.30, 13.30, IRON)
    for mz in (-9.2, -4.6, 0.0, 4.6, 9.2):
        _parabolic_rib(bm, mz, 0.22, 12.05, 7.60, 16.80, 0.22, 0.26, 18, IRON)
    _fin("Rain_Skylight_Glazing", bm, mats)

    # 5. Terraced_Iron_Planters: X=[-11.575,11.575], Y=[0.36,3.94], Z=[-12.60,12.60]
    bm = bmesh.new()
    for sx in (-1, 1):
        tiers = [(5.15, 7.35, 0.36, 1.55), (7.30, 9.50, 0.40, 2.75), (9.45, 11.575, 0.40, 3.94)]
        for x0, x1, y0, y1 in tiers:
            _box(bm, sx * x0, sx * x1, y0, y1, -12.60, 12.60, IRON)
            _box(bm, sx * (x0 + 0.14), sx * (x1 - 0.14), y1 - 0.24, y1 - 0.04, -12.40, 12.40, SOIL)
    _fin("Terraced_Iron_Planters", bm, mats)

    # 6. Emerald_Fern_Beds: X=[-13.534,13.699], Y=[1.441,8.76], Z=[-14.047,14.065]
    bm = bmesh.new()
    s_idx = 0
    for sx in (-1, 1):
        for fz in (-9.8, -5.0, 0.0, 5.0, 9.8):
            _add_fern_cluster(bm, sx * 6.25, 1.441, fz, 1.35, 10 + s_idx, SOIL, LEAF)
            _add_fern_cluster(bm, sx * 8.40, 2.65, fz, 1.65, 40 + s_idx, SOIL, LEAF)
            _add_fern_cluster(bm, sx * 10.50, 3.85, fz, 2.25, 70 + s_idx, SOIL, LEAF)
            s_idx += 1
        # Exterior portal window box ferns
        for sz in (-1, 1):
            _add_fern_cluster(bm, sx * 9.45, 2.82, sz * 13.82, 0.34, 110 + s_idx, SOIL, LEAF)
            _add_fern_cluster(bm, sx * 9.45, 7.75, sz * 13.82, 0.32, 140 + s_idx, SOIL, LEAF)
            s_idx += 1
    _fin("Emerald_Fern_Beds", bm, mats)


if __name__ == "__main__":
    import base64
    import json
    import pathlib
    import struct
    import sys
    import tempfile

    out_path = pathlib.Path(__file__).resolve().parent / "part.gltf"
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    for idx, arg in enumerate(args):
        if arg == "--out" and idx + 1 < len(args):
            out_path = pathlib.Path(args[idx + 1])

    build()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as tf:
        glb_path = pathlib.Path(tf.name)
    try:
        bpy.ops.export_scene.gltf(
            filepath=str(glb_path),
            export_format="GLB",
            export_image_format="JPEG",
            export_image_quality=85,
            export_yup=True,
            export_animations=False,
        )
        raw = glb_path.read_bytes()
    finally:
        if glb_path.exists():
            glb_path.unlink()

    off = 12
    doc = None
    bin_bytes = b""
    while off + 8 <= len(raw):
        clen, ctype = struct.unpack_from("<II", raw, off)
        payload = raw[off + 8 : off + 8 + clen]
        if ctype == 0x4E4F534A:
            doc = json.loads(payload.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_bytes = payload
        off += 8 + clen

    if doc and doc.get("buffers"):
        doc["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(bin_bytes).decode("ascii")
        doc["buffers"][0]["byteLength"] = len(bin_bytes)
    out_path.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
