"""Procedural generator for p004: Alchemist Glassworks Foundry."""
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
        val += amp * _vn(u * f, v * f, seed + k * 41)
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
            if pat == "brick":
                row = math.floor(v * 14.0)
                col = math.floor(u * 7.0 + (0.5 if row % 2 else 0.0))
                fu = (u * 7.0 + (0.5 if row % 2 else 0.0)) % 1.0
                fv = (v * 14.0) % 1.0
                seam = min(fu, 1.0 - fu, fv, 1.0 - fv)
                bv = (_h2(col, row, seed) - 0.5) * 0.09
                if seam < 0.065:
                    h *= 0.18
                    cr, cg, cb = 0.13, 0.11, 0.10
                    rv = 0.90
                else:
                    cr += bv + (n - 0.5) * 0.06
                    cg += bv * 0.5 + (n - 0.5) * 0.03
                    cb += bv * 0.4 + (n - 0.5) * 0.02
            elif pat == "basalt":
                row = math.floor(v * 8.0)
                col = math.floor(u * 4.0 + (0.5 if row % 2 else 0.0))
                fu = (u * 4.0 + (0.5 if row % 2 else 0.0)) % 1.0
                fv = (v * 8.0) % 1.0
                seam = min(fu, 1.0 - fu, fv, 1.0 - fv)
                sv = (_h2(col, row, seed) - 0.5) * 0.05
                if seam < 0.045:
                    h *= 0.22
                    cr *= 0.65
                    cg *= 0.65
                    cb *= 0.68
                else:
                    cr += sv
                    cg += sv
                    cb += sv * 1.05
            elif pat == "copper":
                soot = _fbm(u, v, 5.0, seed + 13)
                h = 0.5 * n + 0.5 * soot
                f = max(0.0, soot - 0.45) * 1.3
                cr = cr * (1.0 - f * 0.55)
                cg = cg * (1.0 - f * 0.52) + (soot - 0.5) * 0.04
                cb = cb * (1.0 - f * 0.45)
                rv = rough + f * 0.35
                mv = max(0.25, metal - f * 0.45)
            elif pat == "amber":
                sw = 0.5 + 0.5 * math.sin((v * 6.0 + n * 3.0) * math.pi)
                h = 0.4 * n + 0.6 * sw
                cr += (sw - 0.5) * 0.14
                cg += (sw - 0.5) * 0.08
                cb += (sw - 0.5) * 0.03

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
    stren = 2.6 if pat in ("brick", "basalt") else 1.5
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


def _pipe_path(bm, pts_3d, rad, segs, mi):
    # Sweep closed octagonal pipe along polyline pts_3d in glTF coords
    rings = []
    for idx, p in enumerate(pts_3d):
        if idx == 0:
            t = Vector(pts_3d[1]) - Vector(p)
        elif idx == len(pts_3d) - 1:
            t = Vector(p) - Vector(pts_3d[-2])
        else:
            t = Vector(pts_3d[idx + 1]) - Vector(pts_3d[idx - 1])
        t.normalize()
        up = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.8 else Vector((1.0, 0.0, 0.0))
        u_ax = t.cross(up).normalized()
        v_ax = t.cross(u_ax).normalized()
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            off = (u_ax * math.cos(a) + v_ax * math.sin(a)) * rad
            gp = Vector(p) + off
            ring.append(bm.verts.new(_pt(gp.x, gp.y, gp.z)))
        rings.append(ring)
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((a[s], b[s], b[sn], a[sn]))
            f.material_index = mi
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mi
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mi


def _lathe(bm, cx, cy, cz, prof, segs, mi):
    rings = []
    for r, y in prof:
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ring.append(bm.verts.new(_pt(cx + r * math.cos(a), cy + y, cz + r * math.sin(a))))
        rings.append(ring)
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((a[s], a[sn], b[sn], b[s]))
            f.material_index = mi
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mi
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mi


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
    m_brick = _pbr_mat("FoundryKilnBrick", (0.334, 0.158, 0.110), 0.76, 0.01, "brick", 701)
    m_basalt = _pbr_mat("DarkBasaltAshlar", (0.188, 0.188, 0.196), 0.70, 0.05, "basalt", 702)
    m_iron = _scalar_mat("RivetedWroughtIron", (0.10, 0.11, 0.13, 1.0), 0.35, 0.90)
    m_glow = _scalar_mat("MoltenKilnGlow", (1.0, 0.72, 0.30, 1.0), 0.18, 0.0, em=(1.0, 0.44, 0.08), em_str=5.2)
    m_copper = _pbr_mat("SootPatinatedCopper", (0.556, 0.288, 0.161), 0.28, 0.88, "copper", 703)
    m_glass = _pbr_mat("BlownAmberGlass", (0.409, 0.189, 0.054), 0.11, 0.08, "amber", 704, coat=(0.92, 0.06))
    mats = [m_brick, m_basalt, m_iron, m_glow, m_copper, m_glass]
    BRICK, BASALT, IRON, GLOW, COPPER, GLASS = 0, 1, 2, 3, 4, 5

    # 1. Basalt_Floor_Kiln_Plinth: X=[-13.825,13.825], Y=[0.00,2.025], Z=[-14.30,14.30]
    bm = bmesh.new()
    _box(bm, -13.825, 13.825, 0.00, 1.05, -14.30, 14.30, BASALT)
    for sx in (-1, 1):
        _box(bm, sx * 5.30, sx * 13.80, 1.00, 2.025, -14.25, 14.25, BASALT)
    _box(bm, -5.35, 5.35, 1.02, 1.18, -14.20, 14.20, IRON)
    _fin("Basalt_Floor_Kiln_Plinth", bm, mats)

    # 2. Brick_Portals_Chimneys: X=[-13.70,13.70], Y=[0.04,20.60], Z=[-14.46,14.46]
    bm = bmesh.new()
    for sz in (-1, 1):
        z0, z1 = min(sz * 13.00, sz * 14.35), max(sz * 13.00, sz * 14.35)
        _box(bm, -13.65, -4.80, 0.04, 4.65, z0, z1, BASALT)
        _box(bm, 4.80, 13.65, 0.04, 4.65, z0, z1, BASALT)
        _box(bm, -13.65, -4.80, 4.60, 15.10, z0, z1, BRICK)
        _box(bm, 4.80, 13.65, 4.60, 15.10, z0, z1, BRICK)
        _box(bm, -5.20, 5.20, 9.60, 15.40, z0, z1, BRICK)
        _box(bm, -8.80, 8.80, 15.05, 16.40, z0 - 0.06, z1 + 0.06, BRICK)
        _box(bm, -8.95, 8.95, 16.32, 16.75, z0 - 0.11, z1 + 0.11, COPPER)
        _arch(bm, 0.0, 4.85, sz * 13.68, 4.75, 5.35, 1.50, 20, IRON)
        # Glowing multi-pane transom window above portal arch
        _box(bm, -4.60, 4.60, 10.65, 13.45, sz * 14.15, sz * 14.40, GLOW)
        for mx in range(-4, 5):
            _box(bm, mx * 1.12 - 0.08, mx * 1.12 + 0.08, 10.60, 13.50, sz * 14.10, sz * 14.46, IRON)
        for my in (10.65, 12.05, 13.45):
            _box(bm, -4.68, 4.68, my - 0.10, my + 0.10, sz * 14.10, sz * 14.46, IRON)
        for sx in (-1, 1):
            _box(bm, sx * 4.70, sx * 5.25, 0.04, 4.95, z0 - 0.06, z1 + 0.06, IRON)
            _box(bm, sx * 6.05, sx * 6.45, 4.95, 5.35, sz * 14.10, sz * 14.42, IRON)
            _cyl(bm, sx * 6.25, 4.90, 5.65, sz * 14.22, 0.24, 0.20, 10, GLOW)
            _cyl(bm, sx * 6.25, 5.60, 5.90, sz * 14.22, 0.28, 0.05, 10, COPPER)
    for sx in (-1, 1):
        for sz in (-1, 1):
            cx, cz = sx * 12.25, sz * 13.05
            _cyl(bm, cx, 0.04, 4.65, cz, 1.45, 1.40, 16, BASALT)
            _cyl(bm, cx, 4.60, 16.30, cz, 1.38, 1.18, 16, BRICK)
            for by in (8.2, 12.4, 16.1):
                _cyl(bm, cx, by - 0.20, by + 0.20, cz, 1.36, 1.36, 16, IRON)
            _cyl(bm, cx, 16.25, 18.60, cz, 0.96, 0.96, 8, GLOW)
            for k in range(4):
                a = math.pi * 0.25 + k * math.pi * 0.5
                _box(bm, cx + 0.92 * math.cos(a) - 0.10, cx + 0.92 * math.cos(a) + 0.10, 16.20, 18.65, cz + 0.92 * math.sin(a) - 0.10, cz + 0.92 * math.sin(a) + 0.10, IRON)
            _cyl(bm, cx, 18.50, 20.60, cz, 1.42, 0.12, 8, COPPER)
    _fin("Brick_Portals_Chimneys", bm, mats)

    # 3. Vault_Arches_Monitor: X=[-13.675,13.675], Y=[0.10,21.86], Z=[-13.45,13.45]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 11.40, sx * 13.675, 0.10, 4.70, -13.45, 13.45, BASALT)
        _box(bm, sx * 11.45, sx * 13.55, 4.65, 10.60, -13.45, 13.45, BRICK)
        for pz in (-10.8, -6.5, -2.2, 2.2, 6.5, 10.8):
            _box(bm, sx * 11.20, sx * 13.675, 0.10, 10.75, pz - 0.65, pz + 0.65, BASALT)
        for wz in (-8.65, -4.35, 0.0, 4.35, 8.65):
            _box(bm, sx * 11.35, sx * 11.90, 5.10, 9.60, wz - 1.35, wz + 1.35, IRON)
        # Sloped soot-patinated copper side roof
        pts_r = [
            _pt(sx * 13.55, 10.40, -13.45), _pt(sx * 4.50, 15.40, -13.45),
            _pt(sx * 4.50, 15.85, -13.45), _pt(sx * 13.55, 10.85, -13.45),
            _pt(sx * 13.55, 10.40, 13.45), _pt(sx * 4.50, 15.40, 13.45),
            _pt(sx * 4.50, 15.85, 13.45), _pt(sx * 13.55, 10.85, 13.45),
        ]
        rv = [bm.verts.new(p) for p in pts_r]
        for q in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            f = bm.faces.new([rv[idx] for idx in q])
            f.material_index = COPPER
        _box(bm, sx * 4.20, sx * 4.90, 14.80, 16.40, -13.20, 13.20, IRON)
    # Longitudinal glowing clerestory ridge monitors
    _box(bm, -4.35, 4.35, 15.20, 17.10, -13.10, 13.10, GLOW)
    for sx in (-1, 1):
        pts_m = [
            _pt(sx * 4.65, 16.80, -13.20), _pt(0.0, 18.25, -13.20),
            _pt(0.0, 18.60, -13.20), _pt(sx * 4.65, 17.15, -13.20),
            _pt(sx * 4.65, 16.80, 13.20), _pt(0.0, 18.25, 13.20),
            _pt(0.0, 18.60, 13.20), _pt(sx * 4.65, 17.15, 13.20),
        ]
        mv = [bm.verts.new(p) for p in pts_m]
        for q in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            f = bm.faces.new([mv[idx] for idx in q])
            f.material_index = COPPER
    # Central stepped conical cupola furnace dome
    _cyl(bm, 0.0, 14.50, 17.40, 0.0, 4.75, 4.20, 20, BRICK)
    _cyl(bm, 0.0, 17.30, 19.60, 0.0, 4.10, 2.50, 20, BRICK)
    _cyl(bm, 0.0, 17.15, 17.50, 0.0, 4.32, 4.32, 20, IRON)
    _cyl(bm, 0.0, 19.50, 20.65, 0.0, 1.85, 1.85, 12, GLOW)
    _cyl(bm, 0.0, 20.55, 21.86, 0.0, 2.35, 0.16, 12, COPPER)
    _fin("Vault_Arches_Monitor", bm, mats)

    # 4. Annealing_Kilns_Hearths: X=[-11.80,11.80], Y=[0.45,7.275], Z=[-11.61,11.61]
    bm = bmesh.new()
    for sx in (-1, 1):
        for kz in (-6.5, 0.0, 6.5):
            _box(bm, sx * 9.00, sx * 11.80, 0.45, 7.275, kz - 2.30, kz + 2.30, BRICK)
            _box(bm, sx * 8.85, sx * 9.35, 1.45, 3.25, kz - 1.15, kz + 1.15, GLOW)
            _box(bm, sx * 8.80, sx * 9.40, 3.20, 3.60, kz - 1.35, kz + 1.35, IRON)
    _fin("Annealing_Kilns_Hearths", bm, mats)

    # 5. Wrought_Iron_Catwalks: X=[-10.00,10.00], Y=[0.15,6.47], Z=[-13.60,13.60]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 7.25, sx * 10.00, 4.15, 4.45, -13.60, 13.60, IRON)
        _box(bm, sx * 7.20, sx * 7.45, 5.25, 5.48, -13.60, 13.60, IRON)
        for cz in (-12.0, -7.2, -2.4, 2.4, 7.2, 12.0):
            _box(bm, sx * 7.35, sx * 7.75, 0.15, 4.30, cz - 0.18, cz + 0.18, IRON)
            _box(bm, sx * 7.22, sx * 7.44, 4.40, 5.45, cz - 0.10, cz + 0.10, IRON)
            _cyl(bm, sx * 8.20, 3.65, 4.20, cz, 0.24, 0.20, 10, GLOW)
        _box(bm, sx * 7.20, sx * 10.00, 6.20, 6.47, -13.60, 13.60, COPPER)
        for sz in (-1, 1):
            _box(bm, sx * 7.25, sx * 7.55, 4.40, 6.30, sz * 13.25 - 0.14, sz * 13.25 + 0.14, IRON)
    _fin("Wrought_Iron_Catwalks", bm, mats)

    # 6. Copper_Alembic_Piping: X=[-10.37,10.37], Y=[6.95,16.45], Z=[-13.60,13.60]
    bm = bmesh.new()
    for sx in (-1, 1):
        for pz in (-8.5, 0.0, 8.5):
            _pipe_path(bm, [(sx * 10.37, 6.95, pz), (sx * 10.0, 10.8, pz), (sx * 6.5, 14.5, pz), (sx * 2.8, 16.45, pz * 0.4)], 0.34, 10, COPPER)
            _cyl(bm, sx * 10.20, 6.95, 7.30, pz, 0.48, 0.48, 10, IRON)
        _pipe_path(bm, [(sx * 9.8, 9.6, -13.60), (sx * 9.8, 9.6, 13.60)], 0.28, 10, COPPER)
    _fin("Copper_Alembic_Piping", bm, mats)

    # 7. Blown_Glass_Retorts: X=[-7.383,7.383], Y=[1.19,6.80], Z=[-10.843,10.841]
    bm = bmesh.new()
    for sx in (-1, 1):
        for bz in (-7.2, 0.0, 7.2):
            _box(bm, sx * 5.20, sx * 7.383, 1.19, 2.25, bz - 2.60, bz + 2.60, IRON)
            for dz in (-1.4, 0.0, 1.4):
                fz = bz + dz
                fx = sx * 6.25
                _cyl(bm, fx, 2.20, 2.65, fz, 0.42, 0.36, 12, GLOW)
                prof = [(0.38, 0.0), (0.88, 0.55), (0.94, 1.15), (0.58, 1.75), (0.24, 2.35), (0.20, 3.25), (0.34, 3.65), (0.26, 3.85)]
                _lathe(bm, fx, 2.55, fz, prof, 14, GLASS)
                _cyl(bm, fx, 2.50, 2.75, fz, 0.52, 0.52, 12, COPPER)
        _pipe_path(bm, [(sx * 6.25, 6.25, -8.6), (sx * 6.25, 6.80, 0.0), (sx * 6.25, 6.25, 8.6)], 0.16, 8, COPPER)
    _fin("Blown_Glass_Retorts", bm, mats)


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
