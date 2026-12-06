"""Procedural generator for p005: Cathedral of Sunken Bells."""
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
        val += amp * _vn(u * f, v * f, seed + k * 43)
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
            if pat == "limestone":
                row = math.floor(v * 10.0)
                col = math.floor(u * 5.0 + (0.5 if row % 2 else 0.0))
                fu = (u * 5.0 + (0.5 if row % 2 else 0.0)) % 1.0
                fv = (v * 10.0) % 1.0
                seam = min(fu, 1.0 - fu, fv, 1.0 - fv)
                sv = (_h2(col, row, seed) - 0.5) * 0.06
                if seam < 0.05:
                    h *= 0.2
                    cr *= 0.62
                    cg *= 0.62
                    cb *= 0.62
                    rv = 0.90
                else:
                    cr += sv + (n - 0.5) * 0.05
                    cg += sv + (n - 0.5) * 0.05
                    cb += sv + (n - 0.5) * 0.04
            elif pat == "bronze":
                patina = _fbm(u, v, 5.5, seed + 17)
                verd = max(0.0, patina - 0.52) * 1.8
                h = 0.5 * n + 0.5 * patina
                cr = cr * (1.0 - verd * 0.65) + verd * 0.09
                cg = cg * (1.0 - verd * 0.35) + verd * 0.24
                cb = cb * (1.0 - verd * 0.25) + verd * 0.18
                mv = max(0.2, metal - verd * 0.55)
                rv = min(0.92, rough + verd * 0.38)
            elif pat == "water":
                w1 = math.sin((u * 12.0 + n * 2.5) * math.pi)
                w2 = math.cos((v * 10.0 + n * 2.0) * math.pi)
                h = 0.5 + 0.16 * (w1 + w2)
                cg += 0.012 * w1
                cb += 0.018 * w2
            elif pat == "oak":
                grain = 0.5 + 0.5 * math.sin((u * 24.0 + n * 4.5) * math.pi)
                h = 0.5 * grain + 0.5 * n
                cr += (grain - 0.5) * 0.06
                cg += (grain - 0.5) * 0.04
                cb += (grain - 0.5) * 0.02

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
    stren = 2.6 if pat in ("limestone", "oak") else 1.6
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


def _ring_z(bm, cx, cy, cz, R, r, su, sv, mi):
    rings = []
    for i in range(su):
        u = 2.0 * math.pi * i / su
        cu, su_v = math.cos(u), math.sin(u)
        ring = []
        for j in range(sv):
            v = 2.0 * math.pi * j / sv
            cv, sv_v = math.cos(v), math.sin(v)
            ring.append(bm.verts.new(_pt(cx + (R + r * cv) * cu, cy + (R + r * cv) * su_v, cz + r * sv_v)))
        rings.append(ring)
    for i in range(su):
        a, b = rings[i], rings[(i + 1) % su]
        for j in range(sv):
            jn = (j + 1) % sv
            f = bm.faces.new((a[j], b[j], b[jn], a[jn]))
            f.material_index = mi


def _bell(bm, cx, y_top, cz, scale, tilt_x, mi_bell, mi_iron):
    # Lathe church bell hanging down from y_top (if scale > 0) or standing (if tilt)
    prof = [
        (0.18 * scale, 0.0),
        (0.58 * scale, -0.35 * scale),
        (0.68 * scale, -1.05 * scale),
        (0.84 * scale, -1.65 * scale),
        (1.05 * scale, -2.05 * scale),
        (1.12 * scale, -2.22 * scale),
        (0.95 * scale, -2.22 * scale),
        (0.72 * scale, -1.55 * scale),
        (0.45 * scale, -0.55 * scale),
        (0.12 * scale, -0.30 * scale),
    ]
    rot = Matrix.Rotation(tilt_x, 3, "X")
    c_pt = _pt(cx, y_top, cz)
    segs = 18
    rings = []
    for r, dy in prof:
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            lp = rot @ Vector((r * math.cos(a), -r * math.sin(a), dy))
            ring.append(bm.verts.new(c_pt + lp))
        rings.append(ring)
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((a[s], a[sn], b[sn], b[s]))
            f.material_index = mi_bell
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mi_bell
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mi_bell
    # Clapper rod inside
    _cyl(bm, cx, y_top - 2.15 * scale, y_top - 0.15 * scale, cz, 0.10 * scale, 0.10 * scale, 8, mi_iron)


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
    m_bronze = _pbr_mat("PatinatedBronze", (0.421, 0.373, 0.236), 0.37, 0.80, "bronze", 801)
    m_water = _pbr_mat("FloodedCanalWater", (0.058, 0.092, 0.109), 0.08, 0.06, "water", 802, coat=(0.92, 0.05))
    m_iron = _scalar_mat("ForgedWroughtIron", (0.11, 0.12, 0.14, 1.0), 0.36, 0.88)
    m_glow = _scalar_mat("WarmSanctuaryGlow", (1.0, 0.78, 0.42, 1.0), 0.18, 0.0, em=(1.0, 0.56, 0.16), em_str=4.6)
    m_stone = _pbr_mat("WeatheredLimestone", (0.336, 0.311, 0.277), 0.76, 0.004, "limestone", 803)
    m_oak = _pbr_mat("OiledBelfryOak", (0.242, 0.149, 0.088), 0.62, 0.01, "oak", 804, coat=(0.18, 0.28))
    mats = [m_bronze, m_water, m_iron, m_glow, m_stone, m_oak]
    BRONZE, WATER, IRON, GLOW, STONE, OAK = 0, 1, 2, 3, 4, 5

    # 1. Limestone_Basin_Bridge: X=[-13.80,13.80], Y=[0.00,1.175], Z=[-14.30,14.30]
    bm = bmesh.new()
    _box(bm, -13.80, 13.80, 0.00, 0.24, -14.30, 14.30, STONE)
    _box(bm, -3.85, 3.85, 0.20, 1.175, -14.30, 14.30, STONE)
    for sx in (-1, 1):
        _box(bm, sx * 9.90, sx * 13.80, 0.20, 1.175, -14.25, 14.25, STONE)
        _box(bm, sx * 3.70, sx * 3.92, 1.08, 1.175, -14.25, 14.25, BRONZE)
    _fin("Limestone_Basin_Bridge", bm, mats)

    # 2. Flooded_Stone_Channels: X=[-9.925,9.925], Y=[0.22,0.36], Z=[-13.80,13.80]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 3.80, sx * 9.925, 0.22, 0.30, -13.80, 13.80, WATER)
        _box(bm, sx * 3.80, sx * 4.05, 0.22, 0.36, -13.80, 13.80, BRONZE)
        _box(bm, sx * 9.65, sx * 9.925, 0.22, 0.36, -13.80, 13.80, BRONZE)
    _fin("Flooded_Stone_Channels", bm, mats)

    # 3. Portal_Facades_Turrets: X=[-13.96,13.96], Y=[0.04,21.275], Z=[-14.40,14.40]
    bm = bmesh.new()
    for sz in (-1, 1):
        z0, z1 = min(sz * 12.80, sz * 14.25), max(sz * 12.80, sz * 14.25)
        _box(bm, -12.60, -5.05, 0.04, 15.60, z0, z1, STONE)
        _box(bm, 5.05, 12.60, 0.04, 15.60, z0, z1, STONE)
        _box(bm, -5.40, 5.40, 9.60, 16.50, z0, z1, STONE)
        _box(bm, -8.80, 8.80, 15.55, 17.30, z0 - 0.05, z1 + 0.05, STONE)
        _box(bm, -5.20, 5.20, 17.20, 18.60, z0 - 0.05, z1 + 0.05, STONE)
        _box(bm, -8.95, 8.95, 17.22, 17.55, z0 - 0.12, z1 + 0.12, BRONZE)
        _box(bm, -5.35, 5.35, 18.50, 18.85, z0 - 0.12, z1 + 0.12, BRONZE)
        # Bronze cross on gable
        _box(bm, -0.18, 0.18, 18.80, 21.15, sz * 13.40, sz * 13.70, BRONZE)
        _box(bm, -0.82, 0.82, 20.15, 20.48, sz * 13.40, sz * 13.70, BRONZE)
        _arch(bm, 0.0, 4.95, sz * 13.52, 4.85, 5.55, 1.50, 20, BRONZE)
        for sx in (-1, 1):
            _cyl(bm, sx * 5.05, 0.04, 5.05, sz * 13.52, 0.42, 0.42, 10, BRONZE)
        # Glowing circular rose window
        m_rw = Matrix.Translation(_pt(0.0, 13.20, sz * 14.08)) @ Matrix.Rotation(math.pi * 0.5, 4, "X")
        ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=22, radius1=2.28, radius2=2.28, depth=0.36, matrix=m_rw)
        vs = set(ret["verts"])
        for f in bm.faces:
            if all(v in vs for v in f.verts):
                f.material_index = GLOW
        _ring_z(bm, 0.0, 13.20, sz * 14.12, 2.32, 0.18, 24, 6, BRONZE)
        # 4 corner stone turrets + glowing belfries + spires
        for sx in (-1, 1):
            tx, tz = sx * 12.40, sz * 13.00
            _cyl(bm, tx, 0.04, 15.10, tz, 1.48, 1.44, 8, STONE)
            _cyl(bm, tx, 15.00, 17.25, tz, 0.92, 0.92, 8, GLOW)
            for k in range(4):
                a = math.pi * 0.25 + k * math.pi * 0.5
                _box(bm, tx + 0.95 * math.cos(a) - 0.16, tx + 0.95 * math.cos(a) + 0.16, 14.95, 17.35, tz + 0.95 * math.sin(a) - 0.16, tz + 0.95 * math.sin(a) + 0.16, STONE)
            _cyl(bm, tx, 17.20, 21.275, tz, 1.38, 0.06, 8, BRONZE)
    _fin("Portal_Facades_Turrets", bm, mats)

    # 4. Nave_Vault_Buttresses: X=[-13.775,13.775], Y=[0.10,21.925], Z=[-13.45,13.45]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 10.60, sx * 12.60, 0.10, 10.20, -13.45, 13.45, STONE)
        for pz in (-10.8, -6.5, -2.2, 2.2, 6.5, 10.8):
            _box(bm, sx * 10.40, sx * 13.775, 0.10, 6.20, pz - 0.65, pz + 0.65, STONE)
            _box(bm, sx * 10.40, sx * 13.10, 6.10, 11.40, pz - 0.58, pz + 0.58, STONE)
            _cyl(bm, sx * 12.40, 11.30, 14.10, pz, 0.68, 0.08, 8, BRONZE)
        # Pitched verdigris-bronze side roofs
        pts_r = [
            _pt(sx * 13.20, 10.00, -13.45), _pt(sx * 4.20, 15.60, -13.45),
            _pt(sx * 4.20, 16.05, -13.45), _pt(sx * 13.20, 10.45, -13.45),
            _pt(sx * 13.20, 10.00, 13.45), _pt(sx * 4.20, 15.60, 13.45),
            _pt(sx * 4.20, 16.05, 13.45), _pt(sx * 13.20, 10.45, 13.45),
        ]
        rv = [bm.verts.new(p) for p in pts_r]
        for q in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            f = bm.faces.new([rv[idx] for idx in q])
            f.material_index = BRONZE
        _box(bm, sx * 3.80, sx * 4.45, 15.10, 16.40, -13.10, 13.10, STONE)
    # Clerestory glow + octagonal ridge cupola
    _box(bm, -3.85, 3.85, 15.60, 17.05, -12.90, 12.90, GLOW)
    _box(bm, -4.15, 4.15, 16.95, 17.55, -13.00, 13.00, BRONZE)
    _cyl(bm, 0.0, 16.80, 18.20, 0.0, 3.25, 3.25, 8, STONE)
    _cyl(bm, 0.0, 18.10, 19.70, 0.0, 2.75, 2.75, 8, GLOW)
    _cyl(bm, 0.0, 19.60, 21.925, 0.0, 3.35, 0.08, 8, BRONZE)
    _fin("Nave_Vault_Buttresses", bm, mats)

    # 5. Oak_Belfry_Trusses: X=[-9.80,9.80], Y=[10.167,16.90], Z=[-13.80,13.80]
    bm = bmesh.new()
    for sx in (-1, 1):
        _box(bm, sx * 4.20, sx * 4.80, 13.60, 14.30, -13.80, 13.80, OAK)
        _box(bm, sx * 9.40, sx * 9.80, 10.167, 10.90, -13.80, 13.80, OAK)
    _box(bm, -0.32, 0.32, 14.80, 15.50, -13.80, 13.80, OAK)
    for tz in (-9.6, -4.8, 0.0, 4.8, 9.6):
        _box(bm, -9.80, 9.80, 10.40, 11.05, tz - 0.24, tz + 0.24, OAK)
        _box(bm, -0.28, 0.28, 10.80, 16.90, tz - 0.22, tz + 0.22, OAK)
        _box(bm, -5.20, 5.20, 13.60, 14.15, tz - 0.20, tz + 0.20, OAK)
        _box(bm, -0.42, 0.42, 10.30, 11.15, tz - 0.30, tz + 0.30, IRON)
        for sx in (-1, 1):
            _box(bm, sx * 9.20, sx * 9.80, 10.30, 11.15, tz - 0.30, tz + 0.30, IRON)
            m_raf = Matrix.Translation(_pt(sx * 4.80, 13.55, tz)) @ Matrix.Rotation(sx * 0.54, 4, "Y") @ Matrix.Diagonal((10.60, 0.42, 0.46, 1.0))
            ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m_raf)
            vs = set(ret["verts"])
            for f in bm.faces:
                if all(v in vs for v in f.verts):
                    f.material_index = OAK
    _fin("Oak_Belfry_Trusses", bm, mats)

    # 6. Patinated_Bronze_Bells: X=[-9.239,8.751], Y=[0.148,14.00], Z=[-10.75,10.75]
    bm = bmesh.new()
    # Suspended bells hanging under oak belfry trusses (connected to oak headstocks at Y=13.7..14.0)
    for bz in (-4.8, 0.0, 4.8):
        _box(bm, -1.60, 1.60, 13.40, 14.00, bz - 0.24, bz + 0.24, OAK)
        _bell(bm, 0.0, 13.45, bz, 1.35, 0.0, BRONZE, IRON)
    # Sunken bells resting on limestone pedestals inside the flooded side channels
    for sx in (-1, 1):
        for bz, sc, tl in ((-7.5, 1.05, 0.22), (-2.2, 0.92, -0.18), (3.0, 1.12, 0.25), (8.2, 0.96, -0.15)):
            bx = sx * 6.85
            _box(bm, bx - 1.35, bx + 1.35, 0.148, 0.55, bz - 1.35, bz + 1.35, STONE)
            _bell(bm, bx, 0.45 + 2.22 * sc, bz, sc, tl, BRONZE, IRON)
    _fin("Patinated_Bronze_Bells", bm, mats)

    # 7. Iron_Lanterns_Tracery: X=[-10.231,10.231], Y=[0.37,14.09], Z=[-14.42,14.42]
    bm = bmesh.new()
    # Bridge railings along central causeway
    for sx in (-1, 1):
        _box(bm, sx * 3.55, sx * 3.75, 2.05, 2.22, -13.80, 13.80, IRON)
        for rz in range(-13, 14, 2):
            _box(bm, sx * 3.57, sx * 3.73, 1.05, 2.15, rz - 0.07, rz + 0.07, IRON)
    # Portal sconces
    for sz in (-1, 1):
        for sx in (-1, 1):
            _box(bm, sx * 6.25, sx * 6.65, 3.95, 4.30, sz * 14.00, sz * 14.34, IRON)
            _cyl(bm, sx * 6.45, 3.87, 4.65, sz * 14.22, 0.22, 0.20, 10, GLOW)
            _cyl(bm, sx * 6.45, 4.60, 4.88, sz * 14.22, 0.28, 0.05, 10, BRONZE)
        # Rose-window radial tracery spokes
        _box(bm, -0.34, 0.34, 12.86, 13.54, sz * 14.00, sz * 14.42, BRONZE)
        for k in range(12):
            a = 2.0 * math.pi * k / 12.0
            cx_s = 1.25 * math.cos(a)
            cy_s = 13.20 + 1.25 * math.sin(a)
            m_sp = Matrix.Translation(_pt(cx_s, cy_s, sz * 14.26)) @ Matrix.Rotation(a, 4, "Y") @ Matrix.Diagonal((2.20, 0.16, 0.08, 1.0))
            ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m_sp)
            vs = set(ret["verts"])
            for f in bm.faces:
                if all(v in vs for v in f.verts):
                    f.material_index = IRON
    # Suspension iron rods connecting suspended bells up into the oak trusses
    for bz in (-4.8, 0.0, 4.8):
        for sx in (-1, 1):
            _box(bm, sx * 1.15, sx * 1.35, 13.30, 14.09, bz - 0.10, bz + 0.10, IRON)
    # Exterior side sconces grounded to buttress piers
    for sx in (-1, 1):
        for sz in (-6.5, 0.0, 6.5):
            _box(bm, sx * 10.00, sx * 10.75, 4.95, 5.25, sz - 0.14, sz + 0.14, IRON)
            _cyl(bm, sx * 10.05, 4.80, 5.50, sz, 0.20, 0.20, 10, GLOW)
    _fin("Iron_Lanterns_Tracery", bm, mats)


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
