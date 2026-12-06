"""Procedural generator for p002: Submerged Art Deco Metro Hall."""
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
        val += amp * _vn(u * f, v * f, seed + k * 29)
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
            if pat == "granite":
                row = math.floor(v * 8.0)
                col = math.floor(u * 4.0 + (0.5 if row % 2 else 0.0))
                fu = (u * 4.0 + (0.5 if row % 2 else 0.0)) % 1.0
                fv = (v * 8.0) % 1.0
                seam = min(fu, 1.0 - fu, fv, 1.0 - fv)
                sp = _fbm(u, v, 24.0, seed + 17)
                sv = (_h2(col, row, seed) - 0.5) * 0.04 + (sp - 0.5) * 0.04
                if seam < 0.04:
                    h *= 0.25
                    cr *= 0.65
                    cg *= 0.65
                    cb *= 0.68
                else:
                    cr += sv
                    cg += sv
                    cb += sv * 1.05
            elif pat == "tile":
                row = math.floor(v * 12.0)
                fu = (u * 6.0 + (0.5 if row % 2 else 0.0)) % 1.0
                fv = (v * 12.0) % 1.0
                seam = min(fu, 1.0 - fu, fv, 1.0 - fv)
                if seam < 0.06:
                    h = 0.15
                    cr, cg, cb = 0.02, 0.04, 0.045
                    rv = 0.78
                else:
                    cr += (n - 0.5) * 0.03
                    cg += (n - 0.5) * 0.06
                    cb += (n - 0.5) * 0.06
            elif pat == "brass":
                st = _fbm(u * 2.0, v * 12.0, 5.0, seed + 11)
                h = 0.55 * n + 0.45 * st
                cr += (st - 0.5) * 0.10
                cg += (st - 0.5) * 0.08
                cb += (st - 0.5) * 0.04
            elif pat == "water":
                w1 = math.sin((u * 14.0 + n * 2.5) * math.pi)
                w2 = math.cos((v * 10.0 + n * 2.0) * math.pi)
                h = 0.5 + 0.18 * (w1 + w2)
                cg += 0.008 * w1
                cb += 0.012 * w2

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
    stren = 2.4 if pat in ("granite", "tile") else 1.4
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
    m_gran = _pbr_mat("WetDarkGranite", (0.120, 0.131, 0.147), 0.48, 0.22, "granite", 501, coat=(0.32, 0.18))
    m_tile = _pbr_mat("ArtDecoSubwayTile", (0.040, 0.121, 0.124), 0.38, 0.19, "tile", 502, coat=(0.45, 0.14))
    m_brass = _pbr_mat("TarnishedBrass", (0.556, 0.403, 0.175), 0.47, 0.71, "brass", 503)
    m_water = _pbr_mat("FloodedWater", (0.007, 0.028, 0.035), 0.24, 0.16, "water", 504, coat=(0.90, 0.05))
    m_iron = _scalar_mat("DarkCastIron", (0.080, 0.086, 0.095, 1.0), 0.50, 0.82)
    m_lamp = _scalar_mat("WarmTungstenGlass", (0.98, 0.72, 0.34, 1.0), 0.22, 0.0, em=(1.0, 0.58, 0.18), em_str=4.8)
    mats = [m_gran, m_tile, m_brass, m_water, m_iron, m_lamp]
    GRAN, TILE, BRASS, WATER, IRON, LAMP = 0, 1, 2, 3, 4, 5

    # 1. Foundation_Platforms: X=[-13.90,13.90], Y=[0.00,1.33], Z=[-14.34,14.34]
    bm = bmesh.new()
    _box(bm, -13.90, 13.90, 0.00, 0.44, -14.34, 14.34, GRAN)
    for sx in (-1, 1):
        _box(bm, sx * 5.20, sx * 13.85, 0.40, 1.24, -14.30, 14.30, GRAN)
        _box(bm, sx * 5.10, sx * 5.55, 1.18, 1.33, -14.28, 14.28, BRASS)
        _box(bm, sx * 5.55, sx * 12.20, 1.20, 1.31, -14.20, 14.20, TILE)
        _box(bm, sx * 2.52, sx * 2.72, 0.42, 0.62, -14.20, 14.20, IRON)
    _box(bm, -5.25, 5.25, 0.40, 0.52, -14.28, 14.28, WATER)
    for tz in range(-13, 14, 2):
        _box(bm, -4.60, 4.60, 0.40, 0.54, tz - 0.16, tz + 0.16, IRON)
    _fin("Foundation_Platforms", bm, mats)

    # 2. Side_Colonnade_Walls: X=[-13.025,13.025], Y=[0.00,9.36], Z=[-13.25,13.25]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 11.45, sx * 13.025, 0.00, 3.60, -13.25, 13.25, GRAN)
        _box(bm, sx * 11.35, sx * 11.58, 1.15, 3.55, -13.10, 13.10, TILE)
        _box(bm, sx * 11.45, sx * 12.95, 7.80, 9.05, -13.25, 13.25, GRAN)
        _box(bm, sx * 11.40, sx * 13.025, 8.98, 9.36, -13.25, 13.25, BRASS)
        for pz in (-12.5, -7.5, -2.5, 2.5, 7.5, 12.5):
            _box(bm, sx * 11.30, sx * 13.025, 0.00, 8.40, pz - 0.65, pz + 0.65, GRAN)
            _cyl(bm, sx * 12.16, 8.20, 9.36, pz, 0.90, 0.55, 8, GRAN)
        for wz in (-10.0, -5.0, 0.0, 5.0, 10.0):
            _box(bm, sx * 11.75, sx * 12.65, 3.50, 3.85, wz - 1.85, wz + 1.85, BRASS)
            _box(bm, sx * 12.05, sx * 12.35, 3.70, 7.90, wz - 0.12, wz + 0.12, IRON)
            _box(bm, sx * 12.05, sx * 12.35, 5.60, 5.85, wz - 1.85, wz + 1.85, IRON)
    _fin("Side_Colonnade_Walls", bm, mats)

    # 3. Tunnel_Portals: X=[-13.40,13.40], Y=[0.00,16.53], Z=[-14.33,14.33]
    bm = bmesh.new()
    for sz in (-1, 1):
        z0, z1 = min(sz * 12.75, sz * 14.15), max(sz * 12.75, sz * 14.15)
        _box(bm, -13.40, -5.10, 0.00, 12.90, z0, z1, GRAN)
        _box(bm, 5.10, 13.40, 0.00, 12.90, z0, z1, GRAN)
        _box(bm, -5.40, 5.40, 9.60, 14.40, z0, z1, GRAN)
        _box(bm, -9.20, 9.20, 12.85, 14.45, z0 - 0.06, z1 + 0.06, GRAN)
        _box(bm, -6.40, 6.40, 14.35, 15.65, z0 - 0.08, z1 + 0.08, TILE)
        _box(bm, -6.55, 6.55, 15.55, 16.53, z0 - 0.10, z1 + 0.10, BRASS)
        _box(bm, -9.35, 9.35, 12.80, 13.20, z0 - 0.12, z1 + 0.12, BRASS)
        _arch(bm, 0.0, 4.95, sz * 13.45, 4.95, 5.55, 1.50, 20, TILE)
        _arch(bm, 0.0, 4.95, sz * 13.48, 4.72, 5.02, 1.62, 20, BRASS)
        # Radial sunburst brass spokes inside upper arch tympanum
        _cyl(bm, 0.0, 8.70, 9.65, sz * 13.45, 0.72, 0.72, 14, BRASS)
        for k in range(7):
            a = math.pi * (0.12 + 0.76 * k / 6.0)
            cx_s = 2.65 * math.cos(a)
            cy_s = 7.45 + 2.35 * math.sin(a)
            m_sp = Matrix.Translation(_pt(cx_s, cy_s, sz * 13.45)) @ Matrix.Rotation(a - math.pi * 0.5, 4, "Y") @ Matrix.Diagonal((0.18, 0.32, 3.60, 1.0))
            ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m_sp)
            vs = set(ret["verts"])
            for f in bm.faces:
                if all(v in vs for v in f.verts):
                    f.material_index = BRASS
        # Glowing segmented SUBWAY marquee
        _box(bm, -4.90, 4.90, 10.95, 12.45, sz * 13.95, sz * 14.28, BRASS)
        for mx in range(-4, 5):
            _box(bm, mx * 1.02 - 0.42, mx * 1.02 + 0.42, 11.15, 12.25, sz * 14.08, sz * 14.33, LAMP)
        # Chamfered fluted corner pylons + 3 vertical brass flutes + stepped turret cap
        for sx in (-1, 1):
            _box(bm, sx * 10.60, sx * 13.40, 0.00, 14.20, z0 - 0.14, z1 + 0.14, GRAN)
            for fk in (-0.75, 0.0, 0.75):
                _box(bm, sx * (12.0 + fk) - 0.14, sx * (12.0 + fk) + 0.14, 0.25, 13.70, sz * 14.10, sz * 14.32, BRASS)
            _box(bm, sx * 11.10, sx * 12.90, 14.10, 15.10, z0, z1, TILE)
            _cyl(bm, sx * 12.0, 15.00, 15.75, sz * 13.45, 0.58, 0.58, 12, LAMP)
            _cyl(bm, sx * 12.0, 15.65, 16.30, sz * 13.45, 0.68, 0.12, 12, BRASS)
    _fin("Tunnel_Portals", bm, mats)

    # 4. Tiled_Vault_Ribs: X=[-13.40,13.40], Y=[0.00,15.25], Z=[-13.10,13.10]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 10.80, sx * 13.40, 8.80, 9.80, -13.10, 13.10, GRAN)
        _box(bm, sx * 10.75, sx * 11.20, 8.85, 10.20, -13.10, 13.10, BRASS)
        # Sloped granite/tile haunch along the sides
        pts_h = [
            _pt(sx * 13.35, 9.40, -13.10), _pt(sx * 10.10, 11.65, -13.10),
            _pt(sx * 10.10, 12.25, -13.10), _pt(sx * 13.35, 10.10, -13.10),
            _pt(sx * 13.35, 9.40, 13.10), _pt(sx * 10.10, 11.65, 13.10),
            _pt(sx * 10.10, 12.25, 13.10), _pt(sx * 13.35, 10.10, 13.10),
        ]
        hv = [bm.verts.new(p) for p in pts_h]
        for q in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            f = bm.faces.new([hv[idx] for idx in q])
            f.material_index = GRAN
    for rz in (-9.6, -4.8, 0.0, 4.8, 9.6):
        for sx in (-1, 1):
            _box(bm, sx * 10.60, sx * 12.90, 0.00, 9.20, rz - 0.85, rz + 0.85, GRAN)
            _box(bm, sx * 10.45, sx * 11.05, 8.60, 9.45, rz - 0.92, rz + 0.92, TILE)
        _arch(bm, 0.0, 4.45, rz, 9.85, 10.80, 2.70, 24, TILE)
        _arch(bm, 0.0, 4.45, rz, 9.55, 9.95, 2.80, 24, BRASS)
    for sx in (-1, 1):
        for bx in (4.5, 7.5):
            by = 4.45 + math.sqrt(max(1.0, 10.3 * 10.3 - bx * bx))
            _box(bm, sx * (bx - 0.45), sx * (bx + 0.45), by - 0.50, by + 0.50, -13.10, 13.10, TILE)
    _box(bm, -2.60, 2.60, 14.05, 14.85, -13.10, 13.10, GRAN)
    _fin("Tiled_Vault_Ribs", bm, mats)

    # 5. Turnstiles_Kiosks: X=[-11.10,11.10], Y=[1.175,5.39], Z=[-11.80,11.80]
    bm = bmesh.new()
    for sx in (-1, 1):
        for kz in (-6.0, 6.0):
            _box(bm, sx * 8.95, sx * 11.10, 1.175, 4.85, kz - 1.50, kz + 1.50, GRAN)
            _box(bm, sx * 8.85, sx * 9.15, 1.20, 3.00, kz - 1.40, kz + 1.40, TILE)
            _box(bm, sx * 8.82, sx * 9.12, 4.60, 5.10, kz - 1.45, kz + 1.45, LAMP)
            _box(bm, sx * 8.80, sx * 11.05, 5.05, 5.39, kz - 1.55, kz + 1.55, BRASS)
        for tz in (-10.8, -8.8, -2.5, 0.0, 2.5, 8.8, 10.8):
            _box(bm, sx * 6.95, sx * 7.85, 1.175, 2.32, tz - 0.24, tz + 0.24, BRASS)
            _box(bm, sx * 7.05, sx * 7.75, 1.18, 2.40, tz - 0.14, tz + 0.14, IRON)
            _box(bm, sx * 6.60, sx * 7.15, 1.88, 2.02, tz - 0.06, tz + 0.06, IRON)
            _cyl(bm, sx * 6.65, 1.75, 2.15, tz, 0.12, 0.06, 8, IRON)
    _fin("Turnstiles_Kiosks", bm, mats)

    # 6. Sconces_Lantern_Crown: X=[-10.76,10.76], Y=[4.575,16.41], Z=[-14.26,14.26]
    bm = bmesh.new()
    _box(bm, -2.35, 2.35, 14.05, 14.55, -13.10, 13.10, BRASS)
    _arch(bm, 0.0, 14.15, 0.0, 1.40, 2.15, 25.80, 16, LAMP)
    for lz in range(-12, 13, 4):
        _arch(bm, 0.0, 14.15, lz, 2.05, 2.26, 0.48, 16, BRASS)
    for sz in (-1, 1):
        for sx in (-1, 1):
            for sy in (5.05, 8.15):
                _box(bm, sx * 6.65, sx * 7.15, sy - 0.18, sy + 0.18, sz * 13.90, sz * 14.22, BRASS)
                _cyl(bm, sx * 6.90, sy - 0.48, sy + 0.42, sz * 14.08, 0.24, 0.24, 10, LAMP)
                _cyl(bm, sx * 6.90, sy + 0.36, sy + 0.56, sz * 14.08, 0.28, 0.08, 10, BRASS)
    for sx in (-1, 1):
        for wz in (-10.0, -5.0, 0.0, 5.0, 10.0):
            _box(bm, sx * 10.35, sx * 11.55, 5.10, 5.45, wz - 0.18, wz + 0.18, BRASS)
            _cyl(bm, sx * 10.52, 4.95, 5.75, wz, 0.24, 0.24, 10, LAMP)
    _fin("Sconces_Lantern_Crown", bm, mats)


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
