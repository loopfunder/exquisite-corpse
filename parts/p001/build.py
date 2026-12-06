"""Procedural generator for p001: Clockwork Observatory Vault."""
import math
import bpy
import bmesh
from mathutils import Matrix, Vector


def _hash2(ix, iy, seed):
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _vnoise(x, y, seed):
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def _fbm(u, v, freq, seed):
    val = 0.0
    amp = 0.5
    f = freq
    for k in range(3):
        val += amp * _vnoise(u * f, v * f, seed + k * 31)
        f *= 2.03
        amp *= 0.5
    return val


def _make_pbr_tex_mat(name, base_rgb, rough, metal, pat, seed, coat=(0.0, 0.25), sz=256):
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
            h = n
            r_v = rough + (n - 0.5) * 0.14
            m_v = metal
            cr, cg, cb = base_rgb

            if pat == "ashlar":
                row = math.floor(v * 8.0)
                col = math.floor((u * 4.0) + (0.5 if row % 2 else 0.0))
                fu = ((u * 4.0) + (0.5 if row % 2 else 0.0)) % 1.0
                fv = (v * 8.0) % 1.0
                seam = min(fu, 1.0 - fu, fv, 1.0 - fv)
                stone_var = (_hash2(col, row, seed) - 0.5) * 0.05
                if seam < 0.045:
                    h *= 0.2
                    cr *= 0.65
                    cg *= 0.65
                    cb *= 0.68
                    r_v = min(0.95, r_v + 0.18)
                else:
                    cr += stone_var
                    cg += stone_var
                    cb += stone_var * 1.1
            elif pat == "brass":
                streak = _fbm(u * 2.5, v * 14.0, 4.0, seed + 7)
                h = 0.6 * n + 0.4 * streak
                cr += (streak - 0.5) * 0.10
                cg += (streak - 0.5) * 0.08
                cb += (streak - 0.5) * 0.04
                r_v = rough + (streak - 0.5) * 0.18
            elif pat == "copper":
                patina = _fbm(u, v, 6.0, seed + 13)
                rib = 0.08 if (i % 32 < 2) else 0.0
                h = patina + rib
                cr = base_rgb[0] + (patina - 0.5) * 0.06
                cg = base_rgb[1] + (patina - 0.5) * 0.11
                cb = base_rgb[2] + (patina - 0.5) * 0.09
                m_v = metal - max(0.0, patina - 0.55) * 0.25
            elif pat == "oak":
                grain = 0.5 + 0.5 * math.sin((u * 26.0 + n * 4.5) * math.pi)
                plank = 0.0 if (j % 32 > 1) else -0.02
                h = 0.5 * grain + 0.5 * n + plank
                cr = max(0.01, base_rgb[0] + (grain - 0.5) * 0.04 + plank)
                cg = max(0.005, base_rgb[1] + (grain - 0.5) * 0.02 + plank * 0.5)
                cb = max(0.002, base_rgb[2] + (grain - 0.5) * 0.01)

            hmap[j * sz + i] = h
            alb[idx] = min(1.0, max(0.0, cr))
            alb[idx + 1] = min(1.0, max(0.0, cg))
            alb[idx + 2] = min(1.0, max(0.0, cb))
            alb[idx + 3] = 1.0
            orm[idx] = 1.0
            orm[idx + 1] = min(1.0, max(0.05, r_v))
            orm[idx + 2] = min(1.0, max(0.0, m_v))
            orm[idx + 3] = 1.0

    nrm = [0.0] * (sz * sz * 4)
    strength = 2.6 if pat in ("ashlar", "oak") else 1.8
    for j in range(sz):
        jm = (j - 1) % sz
        jp = (j + 1) % sz
        for i in range(sz):
            im = (i - 1) % sz
            ip = (i + 1) % sz
            dx = (hmap[j * sz + ip] - hmap[j * sz + im]) * strength
            dy = (hmap[jp * sz + i] - hmap[jm * sz + i]) * strength
            nx, ny, nz = -dx, -dy, 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            idx = (j * sz + i) * 4
            nrm[idx] = 0.5 + 0.5 * nx * inv
            nrm[idx + 1] = 0.5 + 0.5 * ny * inv
            nrm[idx + 2] = 0.5 + 0.5 * nz * inv
            nrm[idx + 3] = 1.0

    def _pack_img(img_name, data, srgb):
        im = bpy.data.images.new(img_name, sz, sz, alpha=False)
        im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
        im.pixels.foreach_set(data)
        im.pack()
        return im

    t_nrm = nt.nodes.new("ShaderNodeTexImage")
    t_nrm.image = _pack_img(f"{name}_normal", nrm, False)
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(t_nrm.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    t_alb = nt.nodes.new("ShaderNodeTexImage")
    t_alb.image = _pack_img(f"{name}_albedo", alb, True)
    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    t_orm = nt.nodes.new("ShaderNodeTexImage")
    t_orm.image = _pack_img(f"{name}_orm", orm, False)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    return mat


def _make_scalar_mat(name, rgba, rough, metal, emissive=None, em_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_backface_culling = False
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emissive is not None:
        bsdf.inputs["Emission Color"].default_value = (*emissive, 1.0)
        bsdf.inputs["Emission Strength"].default_value = em_strength
    return mat


def _pt(x, y, z):
    return Vector((x, -z, y))


def _add_box(bm, x0, x1, y0, y1, z0, z1, mat_idx):
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    cz = 0.5 * (z0 + z1)
    sx = max(1e-4, abs(x1 - x0))
    sy = max(1e-4, abs(y1 - y0))
    sz = max(1e-4, abs(z1 - z0))
    m = Matrix.Translation(_pt(cx, cy, cz)) @ Matrix.Diagonal((sx, sz, sy, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    verts = set(ret["verts"])
    for f in bm.faces:
        if all(v in verts for v in f.verts):
            f.material_index = mat_idx


def _add_cyl(bm, cx, y0, y1, cz, r0, r1, segs, mat_idx, axis="y"):
    h = abs(y1 - y0)
    if h < 1e-4:
        return
    cy = 0.5 * (y0 + y1)
    if axis == "y":
        rot = Matrix.Identity(4)
        center = _pt(cx, cy, cz)
    elif axis == "z":
        rot = Matrix.Rotation(math.pi * 0.5, 4, "X")
        center = _pt(cx, y0, cz)
    else:
        rot = Matrix.Rotation(math.pi * 0.5, 4, "Y")
        center = _pt(cx, y0, cz)
    m = Matrix.Translation(center) @ rot
    ret = bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r0, radius2=r1, depth=h, matrix=m
    )
    verts = set(ret["verts"])
    for f in bm.faces:
        if all(v in verts for v in f.verts):
            f.material_index = mat_idx


def _add_tube_ring(bm, cx, cy, cz, R, r, su, sv, mat_idx, rot_euler=(0.0, 0.0, 0.0), arc=(0.0, 2.0 * math.pi)):
    a0, a1 = arc
    closed = abs((a1 - a0) - 2.0 * math.pi) < 1e-4
    rot_m = Matrix.Rotation(rot_euler[2], 3, "Z") @ Matrix.Rotation(rot_euler[1], 3, "Y") @ Matrix.Rotation(rot_euler[0], 3, "X")
    c_pt = _pt(cx, cy, cz)
    rings = []
    steps = su if closed else su + 1
    for i in range(steps):
        u = a0 + (a1 - a0) * (i / su)
        cu, su_v = math.cos(u), math.sin(u)
        ring = []
        for j in range(sv):
            v = 2.0 * math.pi * (j / sv)
            cv, sv_v = math.cos(v), math.sin(v)
            lx = (R + r * cv) * cu
            ly = (R + r * cv) * su_v
            lz = r * sv_v
            wp = c_pt + rot_m @ Vector((lx, ly, lz))
            ring.append(bm.verts.new(wp))
        rings.append(ring)
    for i in range(su):
        rA = rings[i]
        rB = rings[(i + 1) % su] if closed else rings[i + 1]
        for j in range(sv):
            jn = (j + 1) % sv
            f = bm.faces.new((rA[j], rB[j], rB[jn], rA[jn]))
            f.material_index = mat_idx
    if not closed:
        for cap_ring, rev in ((rings[0], True), (rings[-1], False)):
            verts = list(reversed(cap_ring)) if rev else cap_ring
            f = bm.faces.new(verts)
            f.material_index = mat_idx


def _add_arch(bm, cx, cy_base, cz, r_in, r_out, depth, segs, mat_idx, axis="z"):
    # Thick semicircular arch spanning X around cx (axis='z') or Z around cz (axis='x')
    rings = []
    for i in range(segs + 1):
        th = math.pi * (i / segs)
        ct, st = math.cos(th), math.sin(th)
        if axis == "z":
            p0 = _pt(cx + r_in * ct, cy_base + r_in * st, cz - 0.5 * depth)
            p1 = _pt(cx + r_out * ct, cy_base + r_out * st, cz - 0.5 * depth)
            p2 = _pt(cx + r_out * ct, cy_base + r_out * st, cz + 0.5 * depth)
            p3 = _pt(cx + r_in * ct, cy_base + r_in * st, cz + 0.5 * depth)
        else:
            p0 = _pt(cx - 0.5 * depth, cy_base + r_in * st, cz + r_in * ct)
            p1 = _pt(cx - 0.5 * depth, cy_base + r_out * st, cz + r_out * ct)
            p2 = _pt(cx + 0.5 * depth, cy_base + r_out * st, cz + r_out * ct)
            p3 = _pt(cx + 0.5 * depth, cy_base + r_in * st, cz + r_in * ct)
        rings.append([bm.verts.new(p) for p in (p0, p1, p2, p3)])
    for i in range(segs):
        a, b = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm.faces.new((a[k], a[kn], b[kn], b[k]))
            f.material_index = mat_idx
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mat_idx
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mat_idx


def _add_gear(bm, cx, cy, cz, r_out, r_in, thick, teeth, spokes, mat_idx):
    r_mid = 0.5 * (r_out + r_in)
    r_tube = max(0.08, 0.55 * (r_out - r_in))
    _add_tube_ring(bm, cx, cy, cz, r_mid, r_tube, 24, 6, mat_idx, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    m = Matrix.Translation(_pt(cx, cy, cz)) @ Matrix.Rotation(math.pi * 0.5, 4, "X")
    ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=12, radius1=r_in * 0.35, radius2=r_in * 0.35, depth=thick, matrix=m)
    verts = set(ret["verts"])
    for f in bm.faces:
        if all(v in verts for v in f.verts):
            f.material_index = mat_idx
    for k in range(teeth):
        a = 2.0 * math.pi * k / teeth
        tw = (r_out * 2.0 * math.pi / teeth) * 0.42
        th = (r_out - r_mid) + r_out * 0.16
        r_c = r_mid + 0.5 * th
        rm = Matrix.Translation(_pt(cx, cy, cz)) @ Matrix.Rotation(a, 4, "Y") @ Matrix.Translation((r_c, 0.0, 0.0)) @ Matrix.Diagonal((th, thick * 0.85, tw, 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=rm)
        vs = set(ret["verts"])
        for f in bm.faces:
            if all(v in vs for v in f.verts):
                f.material_index = mat_idx
    for k in range(spokes):
        a = 2.0 * math.pi * k / spokes
        slen = r_mid + 0.5 * r_tube
        rm = Matrix.Translation(_pt(cx, cy, cz)) @ Matrix.Rotation(a, 4, "Y") @ Matrix.Translation((0.5 * slen, 0.0, 0.0)) @ Matrix.Diagonal((slen, thick * 0.65, max(0.08, r_in * 0.14), 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=rm)
        vs = set(ret["verts"])
        for f in bm.faces:
            if all(v in vs for v in f.verts):
                f.material_index = mat_idx


def _finalize(name, bm, mats, uv_scale=0.18):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * uv_scale, co.y * uv_scale
            elif ax >= ay:
                u, v = co.y * uv_scale, co.z * uv_scale
            else:
                u, v = co.x * uv_scale, co.z * uv_scale
            loop[uv_layer].uv = (u, v)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)

    m_slate = _make_pbr_tex_mat("DarkSlateAshlar", (0.149, 0.177, 0.215), 0.66, 0.33, "ashlar", 101)
    m_brass = _make_pbr_tex_mat("AgedCelestialBrass", (0.590, 0.441, 0.185), 0.47, 0.71, "brass", 202)
    m_copper = _make_pbr_tex_mat("OxidizedCopperDome", (0.107, 0.219, 0.181), 0.49, 0.60, "copper", 303)
    m_oak = _make_pbr_tex_mat("OiledDarkOak", (0.087, 0.039, 0.013), 0.48, 0.21, "oak", 404, coat=(0.22, 0.28))
    m_leather = _make_scalar_mat("LeatherFolioBind", (0.240, 0.058, 0.048, 1.0), 0.68, 0.0)
    m_lamp = _make_scalar_mat("WarmAstronomerLamp", (0.98, 0.72, 0.34, 1.0), 0.22, 0.0, emissive=(1.0, 0.58, 0.18), em_strength=4.8)
    mats = [m_slate, m_brass, m_copper, m_oak, m_leather, m_lamp]
    SLATE, BRASS, COPPER, OAK, LEATHER, LAMP = 0, 1, 2, 3, 4, 5

    # 1. Slate_Plinth_Meridian: X=[-13.80,13.80], Y=[0.00,1.02], Z=[-14.10,14.10]
    bm = bmesh.new()
    _add_box(bm, -13.80, 13.80, 0.00, 0.48, -14.10, 14.10, SLATE)
    _add_box(bm, -13.45, 13.45, 0.46, 0.94, -13.80, 13.80, SLATE)
    for sx in (-1, 1):
        _add_box(bm, sx * 5.75, sx * 12.10, 0.90, 1.01, -13.40, 13.40, OAK)
    _add_box(bm, -5.64, 5.64, 0.91, 0.98, -13.90, 13.90, BRASS)
    _add_box(bm, -0.22, 0.22, 0.95, 1.02, -13.95, 13.95, BRASS)
    for iz in range(-12, 13, 2):
        _add_box(bm, -0.85, 0.85, 0.96, 1.015, iz - 0.08, iz + 0.08, BRASS)
    _finalize("Slate_Plinth_Meridian", bm, mats)

    # 2. Stone_Portals_Turrets: X=[-13.41,13.41], Y=[0.00,20.025], Z=[-14.31,14.31]
    bm = bmesh.new()
    for sz in (-1, 1):
        z_in, z_out = sz * 12.55, sz * 13.85
        z0, z1 = min(z_in, z_out), max(z_in, z_out)
        _add_box(bm, -12.30, -5.05, 0.00, 13.60, z0, z1, SLATE)
        _add_box(bm, 5.05, 12.30, 0.00, 13.60, z0, z1, SLATE)
        _add_box(bm, -5.50, 5.50, 9.60, 14.50, z0, z1, SLATE)
        _add_box(bm, -8.80, 8.80, 13.55, 14.55, z0 - 0.08, z1 + 0.08, SLATE)
        _add_box(bm, -5.20, 5.20, 14.50, 15.65, z0 - 0.05, z1 + 0.05, SLATE)
        _add_box(bm, -5.35, 5.35, 15.60, 16.05, z0 - 0.14, z1 + 0.14, BRASS)
        _add_box(bm, -12.35, -5.15, 13.55, 13.95, z0 - 0.10, z1 + 0.10, BRASS)
        _add_box(bm, 5.15, 12.35, 13.55, 13.95, z0 - 0.10, z1 + 0.10, BRASS)
        _add_arch(bm, 0.0, 4.95, sz * 13.20, 4.95, 5.65, 1.50, 20, BRASS, axis="z")
        for sx in (-1, 1):
            _add_cyl(bm, sx * 5.25, 0.00, 5.05, sz * 13.78, 0.42, 0.42, 12, BRASS)
            _add_box(bm, sx * 6.20, sx * 6.50, 5.05, 5.45, sz * 13.70, sz * 14.12, BRASS)
            _add_cyl(bm, sx * 6.35, 5.15, 5.65, sz * 14.02, 0.24, 0.20, 10, LAMP)
            _add_gear(bm, sx * 3.15, 12.35, sz * 13.88, 1.12, 0.85, 0.26, 12, 6, BRASS)
        # Central glowing clockface + bezel + hands
        _add_cyl(bm, 0.0, 11.40, 13.40, sz * 13.86, 0.10, 0.10, 8, BRASS)
        m_clk = Matrix.Translation(_pt(0.0, 12.35, sz * 13.88)) @ Matrix.Rotation(math.pi * 0.5, 4, "X")
        ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=20, radius1=1.18, radius2=1.18, depth=0.22, matrix=m_clk)
        vs = set(ret["verts"])
        for f in bm.faces:
            if all(v in vs for v in f.verts):
                f.material_index = LAMP
        _add_tube_ring(bm, 0.0, 12.35, sz * 13.92, 1.22, 0.14, 24, 6, BRASS, rot_euler=(math.pi * 0.5, 0.0, 0.0))
        _add_box(bm, -0.06, 0.06, 12.25, 13.20, sz * 13.95, sz * 14.08, SLATE)
        _add_box(bm, -0.05, 0.72, 12.29, 12.41, sz * 13.95, sz * 14.08, SLATE)

    for sx in (-1, 1):
        for sz in (-1, 1):
            tx, tz = sx * 12.13, sz * 13.03
            _add_cyl(bm, tx, 0.00, 14.85, tz, 1.22, 1.19, 18, SLATE)
            for by in (4.80, 9.60, 14.65):
                _add_cyl(bm, tx, by - 0.18, by + 0.18, tz, 1.28, 1.28, 18, BRASS)
            _add_cyl(bm, tx, 14.80, 19.05, tz, 1.21, 0.14, 18, COPPER)
            _add_cyl(bm, tx, 18.95, 20.025, tz, 0.16, 0.03, 10, BRASS)
    _finalize("Stone_Portals_Turrets", bm, mats)

    # 3. Vault_Arches_Colonnade: X=[-13.575,13.575], Y=[0.00,14.44], Z=[-12.70,12.70]
    bm = bmesh.new()
    for sx in (-1, 1):
        # Side buttress piers and recessed slit bays
        for iz in (-10.8, -6.5, -2.2, 2.2, 6.5, 10.8):
            _add_box(bm, sx * 11.45, sx * 13.575, 0.00, 11.40, iz - 0.65, iz + 0.65, SLATE)
            _add_box(bm, sx * 11.40, sx * 13.52, 10.60, 11.45, iz - 0.72, iz + 0.72, BRASS)
        _add_box(bm, sx * 11.65, sx * 12.95, 0.00, 2.80, -12.70, 12.70, SLATE)
        _add_box(bm, sx * 11.65, sx * 12.95, 8.60, 10.85, -12.70, 12.70, SLATE)
        _add_box(bm, sx * 11.55, sx * 13.45, 10.80, 11.35, -12.70, 12.70, BRASS)
        for wz in (-8.65, -4.35, 0.0, 4.35, 8.65):
            _add_box(bm, sx * 11.80, sx * 12.75, 2.75, 3.15, wz - 1.55, wz + 1.55, BRASS)
            _add_box(bm, sx * 12.10, sx * 12.50, 3.10, 8.65, wz - 0.85, wz + 0.85, SLATE)
            _add_box(bm, sx * 11.35, sx * 12.25, 5.10, 5.45, wz - 0.20, wz + 0.20, BRASS)
            _add_cyl(bm, sx * 11.45, 5.20, 5.85, wz, 0.24, 0.18, 10, LAMP)
        # Pitched copper side-aisle roof connecting side wall to central drum zone
        x_lo, x_hi = sx * 13.45, sx * 7.45
        y_lo, y_hi = 11.15, 14.05
        t_r = 0.36
        pts_r = [
            _pt(x_lo, y_lo, -12.60), _pt(x_hi, y_hi, -12.60),
            _pt(x_hi, y_hi + t_r, -12.60), _pt(x_lo, y_lo + t_r, -12.60),
            _pt(x_lo, y_lo, 12.60), _pt(x_hi, y_hi, 12.60),
            _pt(x_hi, y_hi + t_r, 12.60), _pt(x_lo, y_lo + t_r, 12.60),
        ]
        rv = [bm.verts.new(p) for p in pts_r]
        for q in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            f = bm.faces.new([rv[idx] for idx in q])
            f.material_index = COPPER
        _add_box(bm, sx * 7.20, sx * 8.10, 13.85, 14.44, -12.65, 12.65, BRASS)
        _add_box(bm, sx * 7.35, sx * 8.05, 11.80, 13.95, -12.55, 12.55, SLATE)
    for rz in (-9.0, -4.5, 0.0, 4.5, 9.0):
        for sx in (-1, 1):
            _add_box(bm, sx * 7.32, sx * 8.18, 0.00, 6.10, rz - 0.44, rz + 0.44, SLATE)
            _add_box(bm, sx * 7.22, sx * 8.28, 5.65, 6.05, rz - 0.50, rz + 0.50, BRASS)
        _add_arch(bm, 0.0, 5.80, rz, 7.35, 8.15, 0.65, 18, SLATE, axis="z")
        _add_arch(bm, 0.0, 5.80, rz, 7.18, 7.42, 0.72, 18, BRASS, axis="z")
    _finalize("Vault_Arches_Colonnade", bm, mats)

    # 4. Dark_Oak_Library_Shelves: X=[-10.525,10.525], Y=[0.865,7.86], Z=[-9.875,9.875]
    bm = bmesh.new()
    for sx in (-1, 1):
        _add_box(bm, sx * 8.95, sx * 10.525, 0.865, 7.86, -9.875, 9.875, OAK)
        _add_box(bm, sx * 8.85, sx * 10.45, 7.55, 7.86, -9.875, 9.875, BRASS)
        for sy in (1.50, 2.90, 4.30, 5.70, 7.05):
            _add_box(bm, sx * 8.75, sx * 9.05, sy, sy + 0.16, -9.60, 9.60, OAK)
            if sy < 6.5:
                for bz in range(-8, 9, 2):
                    _add_box(bm, sx * 8.72, sx * 8.98, sy + 0.14, sy + 1.08, bz - 0.68, bz + 0.68, LEATHER)
        for pz in (-9.6, -4.8, 0.0, 4.8, 9.6):
            _add_box(bm, sx * 8.65, sx * 8.96, 0.88, 7.65, pz - 0.14, pz + 0.14, BRASS)
        _add_box(bm, sx * 8.30, sx * 8.70, 4.25, 4.42, -9.60, 9.60, BRASS)
    _finalize("Dark_Oak_Library_Shelves", bm, mats)

    # 5. Brass_Armillary_Clockwork: X=[-9.671,9.671], Y=[0.40,14.90], Z=[-3.494,3.494]
    bm = bmesh.new()
    _add_box(bm, -2.60, 2.60, 0.40, 1.35, -2.60, 2.60, SLATE)
    _add_cyl(bm, 0.0, 1.30, 2.95, 0.0, 1.95, 1.55, 16, BRASS)
    for sx in (-1, 1):
        _add_box(bm, sx * 1.45, sx * 2.15, 2.40, 8.60, -0.35, 0.35, BRASS)
        _add_gear(bm, sx * 6.10, 7.20, 0.0, 2.95, 2.35, 0.42, 18, 6, BRASS)
        _add_box(bm, sx * 1.55, sx * 6.35, 7.00, 7.40, -0.22, 0.22, BRASS)
    _add_box(bm, -6.30, 6.30, 8.30, 8.60, -0.20, 0.20, BRASS)
    _add_box(bm, -0.20, 0.20, 8.30, 8.60, -3.35, 3.35, BRASS)
    _add_tube_ring(bm, 0.0, 8.45, 0.0, 6.20, 0.24, 36, 8, BRASS, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    _add_tube_ring(bm, 0.0, 8.45, 0.0, 5.45, 0.20, 32, 8, BRASS, rot_euler=(0.45, 0.55, 0.2))
    _add_tube_ring(bm, 0.0, 8.45, 0.0, 4.65, 0.18, 28, 8, BRASS, rot_euler=(-0.55, 0.35, 0.4))
    _add_tube_ring(bm, 0.0, 8.45, 0.0, 3.25, 0.20, 24, 8, BRASS, rot_euler=(0.0, 0.0, 0.0))
    _add_cyl(bm, 0.0, 2.85, 14.88, 0.0, 0.16, 0.16, 10, BRASS)
    _finalize("Brass_Armillary_Clockwork", bm, mats)

    # 6. Copper_Observatory_Dome: X=[-8.13,8.13], Y=[11.904,22.588], Z=[-8.13,8.13]
    bm = bmesh.new()
    _add_cyl(bm, 0.0, 11.904, 14.05, 0.0, 7.85, 7.75, 28, SLATE)
    _add_tube_ring(bm, 0.0, 13.95, 0.0, 7.85, 0.28, 32, 8, BRASS, rot_euler=(0.0, 0.0, 0.0))
    # Ribbed hemispherical dome with telescope viewing slit (open sector around +Z)
    r_dome = 7.45
    y_base = 13.95
    u_segs, v_segs = 20, 10
    a_start, a_end = 0.26, 2.0 * math.pi - 0.26
    verts_grid = []
    for j in range(v_segs + 1):
        phi = (math.pi * 0.44) * (j / v_segs)
        cp, sp = math.cos(phi), math.sin(phi)
        row = []
        for i in range(u_segs + 1):
            th = a_start + (a_end - a_start) * (i / u_segs)
            row.append(bm.verts.new(_pt(r_dome * cp * math.sin(th), y_base + r_dome * sp, r_dome * cp * math.cos(th))))
        verts_grid.append(row)
    # Inner shell for closed solid dome wall
    verts_in = []
    for j in range(v_segs + 1):
        phi = (math.pi * 0.44) * (j / v_segs)
        cp, sp = math.cos(phi), math.sin(phi)
        row = []
        for i in range(u_segs + 1):
            th = a_start + (a_end - a_start) * (i / u_segs)
            row.append(bm.verts.new(_pt((r_dome - 0.35) * cp * math.sin(th), y_base + (r_dome - 0.35) * sp, (r_dome - 0.35) * cp * math.cos(th))))
        verts_in.append(row)
    for j in range(v_segs):
        for i in range(u_segs):
            f1 = bm.faces.new((verts_grid[j][i], verts_grid[j][i + 1], verts_grid[j + 1][i + 1], verts_grid[j + 1][i]))
            f1.material_index = COPPER
            f2 = bm.faces.new((verts_in[j][i], verts_in[j + 1][i], verts_in[j + 1][i + 1], verts_in[j][i + 1]))
            f2.material_index = COPPER
    for j in range(v_segs):
        for idx in (0, u_segs):
            f = bm.faces.new((verts_grid[j][idx], verts_in[j][idx], verts_in[j + 1][idx], verts_grid[j + 1][idx]))
            f.material_index = BRASS
    for i in range(u_segs):
        f_bot = bm.faces.new((verts_grid[0][i], verts_in[0][i], verts_in[0][i + 1], verts_grid[0][i + 1]))
        f_bot.material_index = BRASS
        f_top = bm.faces.new((verts_grid[-1][i], verts_grid[-1][i + 1], verts_in[-1][i + 1], verts_in[-1][i]))
        f_top.material_index = BRASS

    for k in range(12):
        th = a_start + (a_end - a_start) * (k / 11.0)
        _add_tube_ring(bm, 0.0, y_base, 0.0, r_dome + 0.02, 0.11, 14, 6, BRASS, rot_euler=(math.pi * 0.5, 0.0, math.pi * 0.5 - th), arc=(0.0, math.pi * 0.44))

    _add_tube_ring(bm, 0.0, y_base + r_dome * math.sin(math.pi * 0.44), 0.0, r_dome * math.cos(math.pi * 0.44), 0.20, 24, 6, BRASS, rot_euler=(0.0, 0.0, 0.0))
    _add_cyl(bm, 0.0, 20.90, 21.55, 0.0, 1.55, 1.35, 16, BRASS)
    _add_cyl(bm, 0.0, 21.45, 22.588, 0.0, 0.22, 0.04, 10, BRASS)
    _finalize("Copper_Observatory_Dome", bm, mats)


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
