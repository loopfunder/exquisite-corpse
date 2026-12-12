"""Rebuild the architectural detailing in the first seven rooms.

From the project root, use Blender 5.3 in background mode.
  blender -b --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 -P tools/refine_interiors.py -- --check
  blender -b --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 -P tools/refine_interiors.py -- --write p001

The accepted scene is a versioned input inside part.gltf. Its original arrays,
material assignments, images and embedded buffer remain intact. The manifest
locks that portion, the original Blender source if supplied, and part.json.
This script builds a new second buffer from local Blender meshes. It runs
no contributor code and uses no external textures, plug-ins or services.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct
import sys

import bpy
from math import cos, sin, pi, tau, sqrt, floor, acos, atan2, hypot
from mathutils import Matrix, Vector

# All construction is in metres and Z up. Distances are in the same local space as
# the original slot. Angles are in radians. Linked meshes share placements.
Z = Vector((0, 0, 1))
X = Vector((1, 0, 0))
Y = Vector((0, 1, 0))
I = Matrix.Identity(4)


def place(x=0, y=0, z=0, angle=0):
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(angle, 4, 'Z')


def rotation(angle, axis='X'):
    return Matrix.Rotation(angle, 4, axis)


def hash2(x, y):
    # Deterministic two-dimensional integer hash for stone, patina and grain.
    n = (x * 1327217885 ^ y * 2246822519) & 0xffffffff
    n = ((n ^ (n >> 15)) * 2246822519) & 0xffffffff
    n = ((n ^ (n >> 13)) * 3266489917) & 0xffffffff
    return (n ^ (n >> 16)) / 4294967296

ROOT = Path(__file__).resolve().parents[1]
CARD = [place(angle=i*pi/2) for i in range(4)]
PAIR = CARD[::2]
SIDES = (-1, 1)
pieces, matscale = {}, {}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(document):
    return json.dumps(document, separators=(',', ':'), allow_nan=False).encode()+b'\n'


def read_base(path, record):
    """Reject upstream changes to the accepted source before generating."""
    source = path.parent/'build.py'
    credit = path.parent/'part.json'
    if digest(credit.read_bytes()) != record['creditSHA256']:
        raise ValueError('Review the changed contributor credit and metadata')
    if (digest(source.read_bytes()) if source.is_file() else None) != record['sourceSHA256']:
        raise ValueError('Review the changed original Blender builder')
    doc = json.loads(path.read_bytes())
    counts = record['originalCounts']
    if len(doc['buffers']) > counts['buffers']:
        if len(doc['buffers']) != counts['buffers']+1 or doc['buffers'][-1].get('name') != 'Architectural details':
            raise ValueError('Unrecognised additional scene data')
        for field, size in counts.items():
            del doc[field][size:]
        del doc['scenes'][0]['nodes'][counts['nodes']:]
        if record.get('liftMetres'):
            # Only reverse the exact, recorded site correction. The digest
            # below must still match the original scene after removal.
            for node in doc['nodes']:
                if node.get('translation') == [0, record['liftMetres'], 0]:
                    del node['translation']
    canonical = json.dumps(doc, sort_keys=True, separators=(',', ':')).encode()
    if digest(canonical) != record['baseSHA256']:
        raise ValueError('Review the changed accepted scene')
    return doc


class Layer:
    """Append Blender primitives, keeping Y-up glTF buffers self-contained."""
    def __init__(self, doc, record):
        self.doc = doc
        self.bounds = record['boundsXYZ']
        self.lift = record.get('liftMetres', 0)
        self.buffer = bytearray()
        self.triangles = 0
        self.materials = {}
        self.views = doc['bufferViews']
        self.accessors = doc['accessors']
        self.index = len(doc['buffers'])
        matscale.clear()
        for i in range(len(doc['materials'])):
            matscale[i] = 3.5

    def material(self, index):
        if index not in self.materials:
            self.materials[index] = bpy.data.materials.new(self.doc['materials'][index]['name'])
        return self.materials[index]

    def view(self, data, attributes):
        self.buffer += bytes((-len(self.buffer)) % 4)
        self.views.append({'buffer':self.index, 'byteOffset':len(self.buffer),
                           'byteLength':len(data), **attributes})
        self.buffer += data
        return len(self.views)-1

    def accessor(self, view, count, kind, component=5126, offset=0, **extra):
        self.accessors.append({'bufferView':view, 'componentType':component, 'count':count,
                               'type':kind, 'byteOffset':offset, **extra})
        return len(self.accessors)-1

    def primitive(self, name, material, placements):
        verts, faces, attrs = pieces[material]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(self.material(material))
        uv = mesh.uv_layers.new(name='Metres')
        for face, (smooth, coords) in zip(mesh.polygons, attrs):
            face.use_smooth = smooth
            for j, pair in zip(face.loop_indices, coords):
                uv.data[j].uv = pair
        mesh.update()
        mesh.calc_loop_triangles()
        for frame in placements:
            obj = bpy.data.objects.new(name, mesh)
            bpy.context.scene.collection.objects.link(obj)
            obj.matrix_world = frame
            for v in mesh.vertices:
                for axis, x in enumerate(frame @ v.co):
                    lo, hi = self.bounds[axis*2:axis*2+2]
                    if x < lo-.00001 or x > hi+.00001:
                        raise ValueError(f'{name}, axis {axis}, {x:.3f} outside original bounds [{lo}, {hi}]')
        normals = mesh.corner_normals
        positions = []
        lookup = {}
        attributes = bytearray()
        indices = bytearray()
        # Keep hard edges and UV seams. Reuse a vertex only where every
        # attribute matches after conversion to the exported float format.
        for tri in mesh.loop_triangles:
            for corner in tri.loops:
                x, y, z = mesh.vertices[mesh.loops[corner].vertex_index].co
                a, b, c = normals[corner].vector
                u, v = uv.data[corner].uv
                vertex = struct.pack('<8f', x, z, -y, a, c, -b, u, 1-v)
                if vertex not in lookup:
                    lookup[vertex] = len(lookup)
                    attributes.extend(vertex)
                    positions.append((x, z, -y))
                indices.extend(struct.pack('<H', lookup[vertex]))
        self.triangles += len(placements)*len(indices)//6
        vertex_view = self.view(attributes, {'byteStride':32, 'target':34962})
        index_view = self.view(indices, {'target':34963})
        n = len(positions)
        return {'material':material,
                'attributes':{
                    'POSITION':self.accessor(vertex_view, n, 'VEC3', min=list(map(min, zip(*positions))), max=list(map(max, zip(*positions)))),
                    'NORMAL':self.accessor(vertex_view, n, 'VEC3', offset=12),
                    'TEXCOORD_0':self.accessor(vertex_view, n, 'VEC2', offset=24)},
                'indices':self.accessor(index_view, len(indices)//2, 'SCALAR', component=5123)}

    def finish(self):
        if pieces or not self.triangles:
            raise ValueError('Incomplete Blender geometry')
        if self.lift:
            # Move every root by the same amount. This keeps the authored
            # dimensions, texture coordinates and all joints unchanged.
            for node in self.doc['nodes']:
                if 'matrix' in node:
                    node['matrix'][13] = round(node['matrix'][13] + self.lift, 7)
                else:
                    node['translation'] = [0, self.lift, 0]
        self.doc['buffers'].append({'name':'Architectural details', 'byteLength':len(self.buffer),
                'uri':'data:application/octet-stream;base64,'+base64.b64encode(self.buffer).decode()})
        result = encoded(self.doc)
        if len(result) > 2095000:
            raise ValueError(f'Reduce the room. File size is {len(result)} bytes.')
        return result


def tint(name, colour, rough=.41, metal=.22, glow=0, surface=None, repeat=2.271):
    """A new PBR finish, optionally using a baked surface from the source."""
    rgb = [round((int(colour[i:i+2], 16)/255)**2.2, 6) for i in (0, 2, 4)]
    pbr = {'baseColorFactor':rgb+[1], 'metallicFactor':metal, 'roughnessFactor':rough}
    mat = {'name':name, 'pbrMetallicRoughness':pbr}
    if surface is not None:
        src = layer.doc['materials'][surface]
        old = src['pbrMetallicRoughness']
        if 'baseColorTexture' in old:
            pbr['baseColorTexture'] = old['baseColorTexture']
        if 'normalTexture' in src:
            mat['normalTexture'] = src['normalTexture']
    if glow:
        mat['emissiveFactor'] = [min(1, round(c*glow, 6)) for c in rgb]
    index = len(layer.doc['materials'])
    layer.doc['materials'].append(mat)
    matscale[index] = repeat
    return index


def install(label, placements=(I,)):
    """Publish the pending geometry as one multi-material linked mesh."""
    placements = tuple(placements)
    primitives = [layer.primitive(label, mat, placements) for mat in pieces]
    index = len(layer.doc['meshes'])
    layer.doc['meshes'].append({'name':label, 'primitives':primitives})
    y_up = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1)))
    for frame in placements:
        world = y_up @ frame @ y_up.transposed()
        node = {'mesh':index}
        if frame != I:
            node['matrix'] = [round(n, 7) for col in world.col for n in col]
        layer.doc['scenes'][0]['nodes'].append(len(layer.doc['nodes']))
        layer.doc['nodes'].append(node)
    pieces.clear()

def solid(mat, points, faces, transform=I, smooth=(), uvs=None):
    vert, face, attrs = pieces.setdefault(mat, ([], [], []))
    offset = len(vert)
    s = matscale[mat]
    coords = [transform @ Vector(p) for p in points]
    vert.extend(coords)
    for i, f in enumerate(faces):
        face.append(tuple(k+offset for k in f))
        explicit = uvs[i] if uvs and i < len(uvs) else None
        if explicit is None:
            a, b, c = [coords[k] for k in f[:3]]
            n = (b-a).cross(c-a)
            ax = max(range(3), key=lambda k: abs(n[k]))
            u, v = ((1, 2), (0, 2), (0, 1))[ax]
            sign = 1 if (n[ax] < 0) == (ax == 1) else -1
            explicit = [(sign*coords[k][u], coords[k][v]) for k in f]
        attrs.append((i in smooth, [(u/s, v/s) for u, v in explicit]))


def poly(mat, outline, h, tr=I, top=None):
    # Outline winds counterclockwise as seen from above.
    n = len(outline)
    points = [(x, y, -h*.5) for x, y in outline]+[(x, y, h*.5) for x, y in (top or outline)]
    faces = [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)]
    faces.extend([tuple(reversed(range(n))), tuple(range(n, 2*n))])
    solid(mat, points, faces, tr)


def box(mat, c, dims, tr=I, bevel=0):
    x, y, h = dims[0]/2, dims[1]/2, dims[2]
    tf = tr @ place(*c)
    if bevel:
        b = min(bevel, .86*x, .86*y, .39*h)
        loop = [(-x+b, -y), (x-b, -y), (x, -y+b), (x, y-b), (x-b, y), (-x+b, y), (-x, y-b), (-x, -y+b)]
        poly(mat, loop, h, tf)
    else:
        poly(mat, [(-x, -y), (x, -y), (x, y), (-x, y)], h, tf)


def strut(mat, a, b, width, depth=None, tr=I, bevel=0):
    # Make the beam's long axis track the endpoints.
    a, b = Vector(a), Vector(b)
    w = b-a
    norm = w.normalized()
    side = norm.cross(Y if abs(norm.y) < .998 else X).normalized()
    down = norm.cross(side)
    axes = Matrix((side, down, norm)).transposed().to_4x4()
    box(mat, (0, 0, 0), (width, depth or width, w.length), tr @ Matrix.Translation((a+b)*.5) @ axes, bevel)


def lathe(mat, profile, tr=I, n=24, closed=False, smooth=True, phase=0, span=tau):
    """Ordered (radius, height) section from bottom to top, spun around Z."""
    m = len(profile)
    full = abs(span-tau) < 1e-6
    pts, fs, uv, sm = [], [], [], set()
    for i in range(n if full else n+1):
        t = phase+span*i/n
        pts.extend((r*cos(t), r*sin(t), z) for r, z in profile)
    distances = [0]
    for (r, z), (r1, z1) in zip(profile, profile[1:]+profile[:1]):
        distances.append(distances[-1]+hypot(r1-r, z1-z))
    for i in range(n):
        k = i*m
        l = (i+1)*m%len(pts)
        for j in range(m if closed else m-1):
            h = (j+1)%m
            fs.append((k+j, l+j, l+h, k+h))
            if smooth and abs(profile[j][1]-profile[h][1]) > 1e-5:
                sm.add(len(fs)-1)
            r = .5*(profile[j][0]+profile[h][0])
            u, v = span*i*r/n, span*(i+1)*r/n
            uv.append([(u, distances[j]), (v, distances[j]), (v, distances[j+1]), (u, distances[j+1])])
    if not closed:
        fs.extend([tuple(reversed(range(0, len(pts), m))), tuple(range(m-1, len(pts), m))])
    elif not full:
        fs.extend([tuple(range(m)), tuple(reversed(range(n*m, (n+1)*m)))])
    solid(mat, pts, fs, tr, sm, uv)


def rod(mat, a, b, radius, n=12, tr=I, smooth=True, upper=None):
    a, b = Vector(a), Vector(b)
    d = b-a
    tf = tr @ Matrix.Translation(a) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    lathe(mat, [(radius, 0), (upper if upper is not None else radius, d.length)], tf, n, smooth=smooth)


def ring(mat, r, w, depth, tr, n=48, phase=0, span=tau, smooth=True):
    r0, r1 = r-w*.5, r+w*.5
    d = depth*.5
    lathe(mat, [(r1, -d), (r1, d), (r0, d), (r0, -d)], tr, n, True, smooth, phase, span)


def rib(mat, path, radius, tr=I, n=8, smooth=True):
    """Follow a curve in the local XZ plane with an octagonal or round section."""
    verts, fs, uvs = [], [], []
    arc = [0]
    for i, (x, z) in enumerate(path):
        if i:
            arc.append(arc[-1]+hypot(x-path[i-1][0], z-path[i-1][1]))
        p, q = path[max(i-1, 0)], path[min(i+1, len(path)-1)]
        v = Vector((q[0]-p[0], 0, q[1]-p[1])).normalized()
        right = v.cross(Y)
        for j in range(n):
            t = j*tau/n
            verts.append(Vector((x, 0, z))+radius*(cos(t)*Y+sin(t)*right))
    for i in range(len(path)-1):
        for j in range(n):
            k = i*n+j
            l = i*n+(j+1)%n
            fs.append((k, l, l+n, k+n))
            a, b = tau*j*radius/n, tau*(j+1)*radius/n
            uvs.append([(a, arc[i]), (b, arc[i]), (b, arc[i+1]), (a, arc[i+1])])
    fs.extend([tuple(reversed(range(n))), tuple(range(len(verts)-n, len(verts)))])
    solid(mat, verts, fs, tr, range(len(uvs)) if smooth else (), uvs)

def symmetric(placements):
    """Reflect a right-hand assembly on the opposite side of each axis."""
    mirror = Matrix.Diagonal((-1, 1, 1, 1))
    return [p @ q for p in placements for q in (I, mirror)]


def jewel(mat, x, y, z, w, h, depth, tr=I):
    f = tr @ place(x, y, z) @ rotation(pi/2)
    poly(mat, [(0, -h), (w, 0), (0, h), (-w, 0)], depth, f)

def room_p001():
    """Clockwork Observatory Vault."""
    gold = tint('Navigator gold', 'E1AE56', .257, .732, .049)
    blue = tint('Lapis globe', '154477', .238, .264, .087)
    point = tint('Starlight', 'FFDA89', .175, .06, .896)
    red = tint('Library red', '7B3133', .617, .131, .022)
    green = tint('Bookcloth', '24716E', .566, .149, .038)
    black = tint('Cast black', '222C38', .418, .46, .019)
    # A small celestial sphere inside the original moving rings. The
    # pinpricks of light are fixed to the surface on a Fibonacci lattice.
    t = place(z=8.45)
    profile = [(2.061*sin(pi*i/18), -2.061*cos(pi*i/18)) for i in range(1, 18)]
    lathe(blue, profile, t, 32)
    for z in (-1.221, 0, 1.221):
        ring(gold, sqrt(2.061**2-z*z), .091, .062, t @ place(z=z), 32)
    install('Library | blue hour')
    ring(gold, 2.068, .087, .057, rotation(pi/2), 32)
    install('Library | meridians', [t @ place(angle=i*pi/6) for i in range(6)])
    for i in range(63):
        z = 1.925*(1-2*i/62)
        q = place(angle=i*2.39996) @ rotation(acos(z/2.053), 'Y')
        rod(point, (0, 0, 1.959), (0, 0, 2.117), .033+.048*hash2(i, 51), 5, q, False)
    install('Library | polar stars', [t])
    # A compass band, enamelled plinth and lamp standards on the pedestal.
    lathe(blue, [(1.842, 1.473), (1.931, 1.671), (1.756, 2.476), (1.651, 2.722)], I, 24)
    for z, r in ((1.59, 1.922), (2.548, 1.741)):
        ring(gold, r, .108, .097, place(z=z), 32)
    ring(black, 2.889, .471, .064, place(z=.942), 48)
    ring(gold, 2.966, .089, .09, place(z=.977), 48)
    install('Library | enameled pedestal')
    for i in range(8):
        p = place(z=.962, angle=tau*i/32)
        box(gold, (3.221, 0, 0), (.466 if i == 0 else .194, .044, .104), p)
    for i in range(4):
        q = place(angle=i*pi/8)
        rod(point, (1.766, 0, 2.127), (1.907, 0, 2.127), .089, 8, q)
    t = place(2.283, 2.272, 0)
    lathe(1, [(.291, 1.314), (.239, 1.77), (.081, 1.915), (.087, 2.305), (.229, 2.431)], t, 10)
    lathe(point, [(.166, 2.395), (.252, 2.494), (.23, 2.894), (.135, 3.061)], t, 12)
    lathe(black, [(.288, 2.933), (.153, 3.138), (.039, 3.39)], t, 10)
    install('Library | instrument scale', CARD)
    # Vary the bindings over several shelf bays. Existing shelf boards
    # stay visible between the bands and retain the original oak grain.
    for row in range(4):
        z = 1.646+row*1.401
        for i in range(7):
            w = .278+.013*hash2(i, row)
            x = 8.733-.061*hash2(row, i)
            y = (i-3)*.426
            h = .81+.311*hash2(3*i, row+7)
            mat = (red, green, 4, blue)[(i+row*3)%4]
            box(mat, (x, y, z+.5*h), (.341, w, h))
            for k in (.183, .772):
                box(gold, (x-.172, y, z+k*h), (.031, w, .037))
    install('Library | folios', [p @ place(y=y) for p in PAIR for y in (-6.672, -2.267, 2.267, 6.672)])
    # Ribbed copper aisle roofs and star-chart panels visible on the orbit.
    t = place(12.565, 0, 5.883, -pi/2)
    box(blue, (0, 0, 0), (1.863, .271, 4.962), t, .134)
    for x in (-.862, .862):
        box(gold, (x, .154, 0), (.076, .13, 4.975), t)
    jewel(gold, 0, .181, 0, .682, 2.15, .177, t)
    jewel(black, 0, .281, 0, .473, 1.569, .143, t)
    jewel(point, 0, .38, 0, .176, 1.188, .108, t)
    for y in (-.907, .907):
        strut(1, (7.378, y, 14.432), (13.327, y, 11.55), .126, .113)
    install('Library | aisle chart panels', [p @ place(y=y) for p in PAIR for y in (-8.65, -4.35, 0, 4.35, 8.65)])


def room_p002():
    """Submerged Art Deco Metro Hall."""
    gold = tint('Bronzed ticket trim', 'DEA355', .264, .752, .059)
    blue = tint('Petrol enamel', '125569', .234, .303, .17)
    black = tint('Celluloid black', '162731', .306, .318, .018)
    pearl = tint('Opal light', 'FFE1AE', .231, .058, .817)
    red = tint('Line II red', 'D5462F', .337, .23, .157)
    # A tiered fluted column and a half-round brass ticket light for each
    # kiosk. The counter is cut back from the wet side of the platform.
    t = place(8.93, 5.994, 0, -pi/2)
    box(black, (0, .107, 3.807), (2.612, .337, 1.723), t, .081)
    box(blue, (0, .349, 3.791), (2.291, .174, 1.567), t)
    box(gold, (0, .453, 2.936), (3.04, 1.108, .206), t, .102)
    box(black, (0, .436, 3.472), (1.094, .082, .295), t, .092)
    for s in SIDES:
        box(gold, (1.295*s, .295, 3.8), (.143, .269, 1.833), t)
        for x in (.699, .838, .977):
            box(gold, (s*x, .455, 3.772), (.055, .093, 1.617), t)
    f = t @ place(0, .49, 4.17) @ rotation(-pi/2)
    rod(black, (0, 0, -.118), (0, 0, .122), .422, 20, f)
    ring(gold, .379, .071, .259, f, 20)
    for x in (-.196, -.102, 0, .102, .196):
        box(pearl, (x, 0, .126), (.042, .457-abs(x)*.562, .031), f)
    for i in range(6):
        box(blue, ((i-2.5)*.397, .152, 2.18), (.363, .143, 1.321), t, .05)
    install('Metro | fluted ticket windows', symmetric(PAIR))
    # The ribbed edge shifts from warm brass to bright enamel in the
    # reflections. Small markers pick out each gate above the flood line.
    for i in range(24):
        y = (i-11.5)*1.143
        box(black, (5.679, y, 1.302), (.422, 1.126, .094))
        for j in range(3):
            box(gold, (5.679, y+.273*(j-1), 1.358), (.327, .052, .044))
    box(blue, (5.623, 0, 1.014), (.391, 27.623, .395))
    box(gold, (5.405, 0, 1.014), (.105, 27.722, .107))
    install('Metro | platform nosing', PAIR)
    t = place(7.376, 0, 2.12, -pi/2)
    box(blue, (0, .22, .101), (.484, .268, .856), t, .067)
    box(gold, (0, .401, .253), (.439, .204, .448), t, .059)
    box(black, (0, .513, .312), (.301, .084, .072), t)
    rod(pearl, (0, .464, .184), (0, .566, .184), .059, 8, t)
    for s in SIDES:
        box(gold, (.203*s, .257, -.447), (.085, .598, .718), t)
    install('Metro | ticket slots', [p @ place(y=y) for p in PAIR for y in (-10.8, -8.8, -2.5, 0, 2.5, 8.8, 10.8)])
    # Strong vertical light standards on the right and left platforms.
    t = place(5.971, 9.879, 0)
    lathe(4, [(.466, 1.177), (.41, 1.612), (.323, 1.798), (.18, 2.231),
             (.151, 5.177), (.351, 5.404), (.322, 5.665)], t, 12)
    for z in (1.813, 4.806, 5.44):
        rod(gold, (0, 0, z-.095), (0, 0, z+.106), .343, 12, t)
    for i in range(8):
        p = t @ place(angle=i*pi/4)
        rod(gold, (.158, 0, 2.07), (.162, 0, 5.231), .029, 6, p)
    lathe(pearl, [(.267, 5.621), (.443, 5.813), (.441, 6.197), (.235, 6.469)], t, 12)
    lathe(blue, [(.278, 6.368), (.232, 6.584), (.038, 6.871)], t, 12)
    f = t @ place(0, -.119, 3.933) @ rotation(pi/2)
    rod(black, (0, 0, -.269), (0, 0, .173), .748, 24, f)
    ring(gold, .706, .092, .493, f, 24)
    rod(red, (0, 0, -.313), (0, 0, .22), .591, 24, f)
    for x in (-.145, .145):
        box(pearl, (x, 0, -.049), (.135, .736, .579), f)
    install('Metro | illuminated line markers', symmetric(PAIR))
    # Raked reef-blue cheeks draw the eye to the central opening.
    t = place(8.144, 12.779, 0)
    box(blue, (0, 0, 6.834), (4.356, .516, 9.911), t, .144)
    box(black, (0, -.317, 6.457), (3.568, .224, 9.281), t, .088)
    f = t @ place(0, -.473, 6.937) @ rotation(pi/2)
    ring(gold, 1.882, .173, .358, f, 20, 0, pi)
    rod(pearl, (0, 0, -.187), (0, 0, .093), .498, 16, f)
    for i in range(11):
        p = f @ place(angle=(i+.5)*pi/11)
        poly(gold, [(.424, -.034), (1.809, -.203), (1.789, .199), (.424, .034)], .18, p)
    for x in (-1.554, -1.225, -.886, .886, 1.225, 1.554):
        box(gold, (x, -.454, 4.763), (.142, .173, 4.528), t)
    for y in (-.46, 1.408):
        for i in range(3):
            box(gold, (0, y, 10.288+i*.397), (3.971-.681*i, .335, .193), t)
    # Exterior winged enamel over the station facade.
    f = place(8.041, 14.091, 6.8)
    box(blue, (0, 0, 0), (3.671, .235, 8.729), f, .1)
    for i in range(5):
        x = (i-2)*.639
        jewel(pearl, x, .168, 0, .189, 3.767-.911*abs(x), .159, f)
    install('Metro | sunburst murals', symmetric(PAIR))
    # Side windows, bronze muntins and a crown walkway above the vault.
    t = place(12.461, 0, 0, -pi/2)
    box(blue, (0, 0, 5.971), (3.571, .304, 4.427), t, .061)
    for x in (-1.565, -.783, 0, .783, 1.565):
        box(gold, (x, .193, 5.939), (.084, .171, 4.411), t)
        box(pearl, (x, .198, 6.911), (.149, .246, 1.619), t)
    for z in (4.147, 5.487, 7.801):
        box(gold, (0, .151, z), (3.854, .199, .11), t)
    install('Metro | luminous windows', [p @ place(y=y) for p in PAIR for y in (-10, -5, 0, 5, 10)])
    # Three curved gateway ribs span the flooded platforms. Slim integral
    # lighting emphasizes the vault profile in reflections off the water.
    for s in SIDES:
        t = place(6.365*s, 0, 0)
        lathe(4, [(.436, 1.16), (.442, 1.683), (.292, 1.944), (.249, 4.323),
                 (.478, 4.629), (.477, 4.878)], t, 12)
        lathe(gold, [(.359, 3.855), (.366, 4.543), (.312, 4.571)], t, 12)
        for i in range(6):
            p = t @ place(angle=tau*i/6)
            rod(pearl, (.258, 0, 2.113), (.258, 0, 3.862), .038, 6, p)
    f = place(z=4.714) @ rotation(pi/2)
    ring(blue, 6.351, .633, .673, f, 32, 0, pi)
    for s in SIDES:
        ring(gold, 6.353, .44, .123, f @ place(z=s*.377), 32, 0, pi)
        ring(pearl, 6.283, .092, .093, f @ place(z=s*.447), 32, 0, pi)
    for i in range(1, 16):
        p = f @ place(angle=i*pi/16)
        box(4, (6.344, 0, 0), (.754, .134, 1.047), p, .036)
        rod(gold, (6.309, 0, -.551), (6.309, 0, .559), .088, 8, p)
    install('Metro | luminous ribs', [place(y=y) for y in (-5.067, 0, 5.067)])


def room_p003():
    """Brutalist Botanical Conservatory."""
    coral = tint('Coral bracts', 'EF411F', .403, .043, .277)
    tip = tint('Heliconia yellow', 'FFD041', .491, .039, .388)
    leaf = tint('Wet jade', '25815B', .293, .021, .089)
    vein = tint('Leaf midrib', '88AF46', .32, .018, .091)
    bronze = tint('Aged plant rail', 'B18743', .309, .618, .036)
    light = tint('Growing lamp', 'FFEAB3', .172, .065, .941)
    # A folded blade with a low central ridge and fine taper. Both
    # upper and lower surfaces are modelled around the midrib.
    def blade(mat, length, width, height, bend, t):
        pts, fs = [], []
        for i in range(5):
            u = i/4
            x = length*u
            z = height*u+bend*sin(pi*u)
            w = width*(.069+sin(pi*u)**.75)
            pts.extend(((x, -w, z), (x, 0, z+.346*w), (x, w, z), (x, 0, z-.273*w)))
            if i:
                for j in range(4):
                    a, b = i*4+j, i*4+(j+1)%4
                    fs.append((a-4, a, b, b-4))
        fs.extend([(3, 2, 1, 0), (16, 17, 18, 19)])
        solid(mat, pts, fs, t)
    rib(vein, [(0, -.091), (.085, 1.327), (-.107, 2.772), (.121, 3.976)], .056, I, 7)
    for i in range(5):
        t = place(.085*(.209+i*.219)/1.418, 0, .118+i*.219, 2.397*i)
        blade(leaf if i%2 else 4, 1.07+.31*hash2(i, 71), .283, 1.08+.91*hash2(i, 42), .474, t)
    for i in range(7):
        h = 2.463+i*.224
        x = -.105+.173*(h-2.774)
        f = place(x, 0, h, pi*i+.278*sin(i))
        blade(coral if i < 5 else tip, .682-.044*i, .146, .367+.034*i, -.086, f)
        if i%2 == 0:
            rod(tip, (.204, 0, .04), (.374, 0, .482), .056, 6, f, False, .023)
    spots = []
    for s in SIDES:
        for i in range(8):
            y = -10.823+3.111*i
            h = .741+.427*hash2(172, i)
            frame = place(s*(5.264+.512*hash2(i, 72)), y, 1.482, 1.067+2.157*i+s*.362)
            spots.append(frame @ Matrix.Diagonal((1, 1, h, 1)))
    install('Grow house | heliconias', spots)
    # Edge lighting repeats at the spacing of the concrete roof ribs.
    rod(1, (0, 0, 8.675), (0, 0, 16.442), .063, 6)
    lathe(1, [(.53, 8.363), (.561, 8.524), (.182, 8.922), (.123, 9.211)], I, 12)
    lathe(light, [(.213, 7.823), (.355, 7.973), (.403, 8.427)], I, 12)
    ring(bronze, .391, .072, .108, place(z=8.145), 12)
    install('Grow house | pendants', [place(s*3.426, y) for s in SIDES for y in (-11.5, -6.9, -2.3, 2.3, 6.9, 11.5)])
    box(1, (4.968, 0, 1.598), (.217, 25.47, 1.372))
    box(bronze, (4.968, 0, 2.285), (.317, 25.526, .151))
    box(light, (4.896, 0, 1.274), (.161, 25.442, .083))
    install('Grow house | low rails', PAIR)
    # A slim wall trellis is deliberately kept within the original piers.
    for i in range(5):
        y = .529*(i-2)
        box(1, (13.782, y, 4.292), (.259, .064, 6.419))
        for j in range(3):
            z = 1.495+1.725*j+.399*hash2(i, j)
            f = place(13.804, y, z, -pi/2)
            jewel(leaf if (j+i)%2 else vein, 0, 0, 0, .224, .855, .298, f)
    install('Grow house | vertical garden', [p @ place(y=y) for p in PAIR for y in (0, -9.2, -4.6, 4.6, 9.2)])


def room_p004():
    """Alchemist Glassworks Foundry."""
    gold = tint('Spun copper', 'C88043', .253, .769, .042)
    teal = tint('Molten blue glass', '147A84', .15, .312, .167)
    red = tint('Garnet glass', 'AC2A20', .178, .245, .291)
    amber = tint('Amber drop', 'FF9A29', .193, .211, .715)
    azure = tint('Pale blue cane', '74D5DB', .192, .136, .512)
    black = tint('Lampblack', '252334', .439, .534, .018)
    # Gold strings and a band of glass cane catch grazing light along
    # the contours of the accepted handblown vessels.
    for k, col in enumerate((teal, red)):
        t = place(x=6.25)
        lathe(col, [(.873, 3.097), (.95, 3.281), (.967, 3.621), (.911, 3.787)], t, 20)
        for z, r in ((3.143, .896), (3.731, .948), (4.942, .231), (5.753, .217)):
            ring(gold, r, .081, .062, t @ place(z=z), 16)
        for i in range(5):
            f = t @ place(angle=pi+.372*(i-2))
            path = [(.481, 2.674), (.862, 3.125), (.976, 3.512), (.954, 3.737),
                  (.615, 4.292), (.243, 4.937)]
            rib(gold if i%2 == 0 else azure, path, .027, f, 5)
        lathe(black, [(.269, 6.018), (.379, 6.175), (.343, 6.434), (.211, 6.519)], t, 14)
        rod(amber, (0, 0, 6.494), (0, 0, 6.838), .124, 10, t)
        f = t @ place(z=3.427)
        rod(gold, (-.972, 0, 0), (-1.053, 0, 0), .22, 10, f)
        rod(amber, (-1.033, 0, 0), (-1.069, 0, 0), .149, 10, f)
        ys = [a+b for a in (-7.2, 0, 7.2) for b in (-1.4, 0, 1.4)]
        install('Glass | ribbed waist '+str(k), [p @ place(y=y) for p in PAIR for y in ys[k::2]])
    # Sheet-metal cabinets have a copper rim and back-lit louvers.
    t = place(5.215, 0, 1.709, -pi/2)
    box(black, (0, 0, 0), (4.957, .167, .866), t, .083)
    for i in range(-5, 6):
        x = .415*i
        box(gold, (x, .086, 0), (.237, .094, .578), t, .047)
        box(amber, (x, .144, 0), (.084, .062, .407), t)
    for z in (-.368, .371):
        box(gold, (0, .116, z), (4.879, .123, .067), t)
    box(4, (3.988, 0, 1.145), (.682, 7.231, .14))
    for i in range(14):
        y = -3.35+i*.511
        box(1, (3.987, y, 1.218), (.553, .242, .067))
    install('Glass | inspection cabinets', [p @ place(y=y) for p in PAIR for y in (-7.2, 0, 7.2)])
    # Suspended specimen drops on articulated work-bench brackets.
    a = place(4.149, 0, 0)
    for z in (7.165, 8.046):
        strut(4, (7.689, 0, 6.33), (4.166, 0, z), .116, .143)
    rod(1, (4.174, 0, 5.093), (4.174, 0, 8.084), .046, 8)
    lathe(gold, [(.344, 4.863), (.178, 5.154), (.067, 5.319)], a, 12)
    lathe(teal, [(.049, 3.597), (.349, 4.102), (.372, 4.512), (.196, 4.977)], a, 16)
    ring(azure, .338, .073, .135, a @ place(z=4.177), 16)
    install('Glass | hanging drops', [p @ place(y=y) for p in PAIR for y in (-10.61, -3.549, 3.549, 10.61)])
    # A radial chandelier drawn into fluted droplets under the cupola.
    rod(1, (0, 0, 9.568), (0, 0, 14.686), .105, 12)
    lathe(gold, [(.159, 8.434), (.41, 8.769), (.612, 9.414), (.615, 9.724), (.21, 10.22)], I, 24)
    ring(black, 2.227, .157, .196, place(z=9.216), 32)
    lathe(amber, [(.056, 7.336), (.317, 7.921), (.324, 8.416), (.142, 8.764)], I, 16)
    install('Glass | chandelier boss')
    rib(4, [(.186, 9.632), (.842, 9.137), (1.416, 8.994), (2.292, 9.226),
           (2.628, 9.566), (2.917, 9.634), (3.191, 9.269), (3.012, 8.888)], .089, I, 8)
    lathe(red, [(.064, 7.684), (.292, 8.228), (.31, 8.47), (.086, 8.981)], place(x=3.013), 12)
    lathe(amber, [(.113, 7.797), (.299, 8.239), (.247, 8.346)], place(x=3.012), 12)
    rod(gold, (1.362, 0, 8.122), (1.362, 0, 9.017), .031, 8)
    lathe(azure, [(.056, 7.272), (.194, 7.669), (.168, 7.927), (.054, 8.224)], place(x=1.362), 10)
    install('Glass | chandelier arms', [place(angle=tau*i/10) for i in range(10)])
    # Longitudinal folded seams and small smoke monitors on the outer roof.
    for j in range(12):
        y = (j-5.5)*2.112
        strut(1, (4.506, y, 15.884), (13.512, y, 10.847), .11, .126)
    for x in (5.12, 8.112, 12.275):
        z = 15.827-.553*(x-4.5)
        box(gold, (x, 0, z), (.143, 26.733, .205))
    t = place(9.054, 0, 0)
    box(1, (0, 0, 13.476), (3.124, 4.929, 2.347), t, .129)
    for i in range(4):
        box(amber, (1.566, 0, 12.965+.416*i), (.066, 4.297, .224), t)
    box(4, (0, 0, 14.631), (3.688, 5.325, .314), t, .111)
    install('Glass | roof monitors', PAIR)


def room_p005():
    """Cathedral of Sunken Bells."""
    gold = tint('Bell metal', 'D59D4C', .271, .76, .054)
    verdigris = tint('Dark verdigris', '356558', .372, .488, .046)
    lapis = tint('Cobalt glass', '235BBF', .205, .102, .608)
    red = tint('Carmine glass', 'B73249', .221, .071, .604)
    yellow = tint('Straw glass', 'FFC054', .234, .085, .793)
    black = tint('Leaded border', '1B2330', .447, .439, .012)
    # Raised twin lancets in stone surrounds. They live slightly proud of
    # the original masonry and carry their own coloured glass and lead.
    t = place(10.575, 0, 0, -pi/2)
    box(black, (0, .188, 5.611), (3.708, .419, 8.961), t, .208)
    for x in (-1.822, 0, 1.822):
        lathe(4, [(.286, .214), (.297, 2.096), (.195, 2.402), (.157, 8.073),
                 (.277, 8.367), (.291, 9.884)], t @ place(x, .385), 10)
    for s in SIDES:
        p = t @ place(.917*s, .416, 0) @ rotation(pi/2)
        poly(gold, [(-.71, 2.871), (.71, 2.871), (.71, 7.637), (0, 9.138), (-.71, 7.637)], .135, p)
        f = p @ place(z=-.081)
        poly(lapis, [(-.607, 3.019), (.607, 3.019), (.607, 7.576), (0, 8.845), (-.607, 7.576)], .106, f)
        for i in range(3):
            q = p @ place(0, 3.922+i*1.537, -.177)
            poly(red, [(0, -.793), (.534, 0), (0, .797), (-.534, 0)], .121, q)
            poly(yellow, [(0, -.422), (.254, 0), (0, .411), (-.254, 0)], .145, q)
        rib(4, [(-.762, 7.553), (0, 9.254), (.762, 7.553)], .116, t @ place(.917*s, .563, 0), 7)
    box(4, (0, .411, 2.786), (4.143, .661, .28), t)
    box(gold, (0, .417, 9.91), (4.067, .747, .187), t)
    # The exterior rhythm follows the actual buttress bays.
    p = place(12.598, 0, 0, -pi/2)
    box(verdigris, (0, 0, 5.427), (2.805, .238, 8.413), p, .147)
    for i in range(3):
        jewel(gold, (i-1)*.763, .117, 5.621, .375, 3.509-.785*abs(i-1), .201, p)
        jewel(lapis if i != 1 else yellow, (i-1)*.763, .194, 5.621, .164, 2.595-.678*abs(i-1), .138, p)
    install('Choir | lancets', [p @ place(y=y) for p in PAIR for y in (-8.645, -4.361, 0, 4.361, 8.645)])
    # A low peal hangs to either side, below the original high bells.
    f = place(5.731, 0, 0)
    box(5, (0, 0, 9.819), (2.146, .689, 1.348), f, .158)
    for s in SIDES:
        x = .736*s
        box(2, (x, 0, 9.942), (.148, .771, 1.419), f)
        rod(2, (x, 0, 9.453), (.099*s, 0, 7.483), .063, 8, f)
    lathe(verdigris, [(1.262, 4.958), (1.286, 5.078), (1.053, 5.229), (.856, 5.67), (.731, 6.844),
         (.621, 7.184), (.29, 7.31), (.194, 7.472), (.138, 7.294), (.539, 7.01),
         (.622, 6.744), (.719, 5.612), (.939, 5.167), (1.122, 4.972)], f, 28, True)
    ring(gold, 1.111, .163, .138, f @ place(z=5.192), 28)
    ring(gold, .773, .119, .193, f @ place(z=6.426), 24)
    ring(gold, .647, .092, .081, f @ place(z=7.094), 24)
    rod(2, (0, 0, 4.406), (0, 0, 7.849), .078, 10, f)
    lathe(gold, [(.065, 4.317), (.217, 4.384), (.269, 4.608), (.175, 4.821), (.057, 4.88)], f, 12)
    for i in range(12):
        p = f @ place(angle=i*tau/12)
        jewel(gold, 0, .833, 5.994, .166, .317, .177, p)
    install('Choir | bronze peal', [p @ place(y=y) for p in PAIR for y in (-9.6, 0, 9.6)])
    # Slim pointed ribs over the causeway and a chain of lamps at eye level.
    for s in SIDES:
        t = place(4.519*s, 0)
        lathe(4, [(.641, .047), (.629, 1.175), (.527, 1.309), (.286, 2.264), (.234, 5.528),
                 (.434, 5.891), (.467, 6.065)], t, 12)
        rod(gold, (0, 0, 5.871), (0, 0, 6.126), .453, 12, t)
        path = [(4.521*s, 5.987), (4.169*s, 6.914), (3.318*s, 7.891), (2.057*s, 8.822),
              (1.139*s, 9.209), (0, 9.789)]
        rib(4, path, .239, I, 8, False)
        rib(gold, path, .074, place(y=.226), 8)
        p = place(s*3.659, 0, 0)
        strut(2, (4.536*s, 0, 3.334), (3.653*s, 0, 3.652), .087, .085)
        lathe(2, [(.063, 3.311), (.262, 3.58), (.293, 3.776)], p, 10)
        lathe(yellow, [(.224, 3.737), (.283, 4.049), (.176, 4.487)], p, 10)
        lathe(gold, [(.287, 4.361), (.137, 4.592), (.041, 4.93)], p, 10)
    ring(gold, .488, .153, .164, place(0, 0, 9.993) @ rotation(pi/2), 16)
    install('Nave | pointed arcade', [place(y=y) for y in (-9.6, -4.8, 0, 4.8, 9.6)])
    # Flying ribs and a pierced crown distinguish the silhouette.
    for s in SIDES:
        rib(verdigris, [(12.786*s, 10.26), (11.646*s, 13.687), (9.419*s, 15.272),
                (6.388*s, 15.393), (3.869*s, 16.771)], .221, I, 8, False)
        strut(gold, (9.468*s, 0, 12.413), (9.468*s, 0, 15.454), .137, .198)
    install('Nave | upper ribs', [place(y=y) for y in (-10.766, -6.479, -2.218, 2.218, 6.479, 10.766)])
    ring(gold, 3.232, .204, .245, place(z=18.046), 24)
    ring(verdigris, 2.886, .338, .381, place(z=19.527), 24)
    for i in range(16):
        t = place(angle=tau*i/16)
        rod(2, (2.971, 0, 17.979), (2.854, 0, 19.729), .113, 8, t)
    install('Nave | clerestory crown')


def room_p006():
    """Rain-Slick Ironglass Arcade."""
    red = tint('Claret canvas', 'A2322A', .658, .037, .051)
    cream = tint('Linen canvas', 'EEC880', .715, .016, .131)
    ink = tint('Navy enamel', '143743', .231, .338, .116)
    gold = tint('Sign brass', 'DB9A44', .232, .726, .168)
    # A single shop bay is linked ten times. Its sign projects over the
    # striped valance but stays clear of the lamps on alternating bays.
    t = place(3.474, 0, 3.211) @ rotation(-.318, 'Y')
    for i in range(-3, 4):
        y = .506*i
        mat = red if i%2 else cream
        box(mat, (0, y, 0), (1.063, .505, .054), t)
        p = place(2.978, y, 3.069, pi/2) @ rotation(pi/2)
        poly(mat, [(-.251, -.109), (-.158, -.211), (.157, -.211), (.251, -.109),
                  (.251, .025), (-.251, .025)], .064, p)
    box(gold, (3.389, 0, 5.713), (1.332, .092, .096))
    for x in (2.901, 3.359):
        box(2, (x, 0, 5.473), (.052, .052, .537))
    p = place(3.127, 0, 4.846) @ rotation(pi/2)
    rod(ink, (0, 0, -.062), (0, 0, .067), .532, 16, p)
    ring(gold, .493, .074, .17, p, 16)
    outline = []
    for i in range(8):
        r = .37 if i%2 == 0 else .108
        outline.append((r*cos(i*pi/4), r*sin(i*pi/4)))
    poly(4, outline, .149, p)
    install('Arcade | star canopies', [p @ place(y=y) for p in PAIR for y in (-9.48, -4.74, 0, 4.74, 9.48)])


def room_p007():
    """Basalt Canyon Monolith Gate."""
    gold = tint('Burnished electrode', 'DC9F51', .296, .681, .089)
    black = tint('Blue black iron', '1D2F44', .419, .57, .031)
    light = tint('Daylight seam', 'FFBD68', .196, .079, 1.282)
    crystal = [tint('Deep azurite', '234769', .365, .316, .058),
             tint('Quartz seam', '619FB7', .211, .243, .147),
             tint('Hydrous copper', '387D88', .267, .28, .068)]
    f = place(0, 12, 7.277) @ rotation(pi/2)
    ring(black, 3.435, .536, 1.214, f, 32, 0, pi)
    ring(gold, 3.249, .271, 1.31, f, 32, 0, pi)
    ring(gold, 3.64, .152, 1.268, f, 32, 0, pi)
    ring(light, 3.149, .085, 1.298, f, 32, 0, pi)
    for i in range(3, 14):
        p = f @ place(angle=i*pi/16)
        length = 1.047 if i%2 else 1.431
        a = 3.466
        poly(gold, [(a, -.071), (a+.396, -.179), (a+length, 0), (a+.396, .179), (a, .071)], .428, p)
    for s in SIDES:
        x = s*3.259
        box(black, (x, 12, 3.848), (.468, 1.216, 6.884))
        box(gold, (x, 12, 3.847), (.211, 1.317, 6.991))
        box(gold, (x, 12, 7.176), (.786, 1.561, .358))
        box(gold, (x, 12, 1.319), (.714, 1.597, .613))
        box(light, (x-.146*s, 12, 4.324), (.082, 1.304, 5.381))
    install('Canyon | eclipse vaults', PAIR)
    # Reliefs sit on the inner and outer faces of both gates.
    for s in SIDES:
        t = place(0, 12, 12.238) @ place(y=1.047*s)
        box(black, (0, -.238*s, 0), (11.817, 1.014, 1.113), t, .081)
        rod(black, (0, -.593*s, 0), (0, .218*s, 0), 1.424, 32, t)
        for offset, mat, r, w, h in [(0, gold, 1.518, .161, .512), (.168, black, 1.319, .354, .672),
                                  (.29, light, .804, .056, .478)]:
            ring(mat, r, w, h, t @ place(y=offset*s) @ rotation(pi/2), 32)
        jewel(gold, 0, .357*s, 0, .452, 1.095, .241, t)
        jewel(light, 0, .477*s, 0, .258, .687, .181, t)
        for d in SIDES:
            for k in range(3):
                box(gold, (3.697*d, .252*s, .358*(k-1)), (4.732-.818*abs(k-1), .341, .113), t)
    install('Canyon | sun discs', PAIR)
    t = place(4.4, 12, 0)
    for s in SIDES:
        p = t @ place(y=1.234*s)
        box(black, (0, 0, 6.464), (1.462, .485, 9.659), p, .098)
        jewel(gold, 0, .218*s, 6.314, .587, 4.169, .274, p)
        jewel(crystal[1], 0, .329*s, 6.314, .392, 2.045, .175, p)
        for i in range(4):
            jewel(gold, 0, .217*s, 2.836+i*2.297, .799, .207, .177, p)
    install('Canyon | pylons', symmetric(PAIR))
    for x, w in ((2.161, .054), (2.352, .132)):
        box(gold, (x, 0, .569), (w, 24.487, .039))
    for i in range(-4, 6):
        y = 2.4*i-1.2
        t = place(2.26, y, .579)
        poly(gold, [(-.363, 0), (0, -.272), (.213, 0), (0, .272)], .042, t)
        poly(black, [(-.193, 0), (0, -.148), (.112, 0), (0, .148)], .052, t)
    install('Canyon | waymarks', PAIR)
    # Geode fans echo the hexagonal cleavage of the basalt wall.
    for i, (x, y, h, w, tilt, yaw) in enumerate([
        (0, 0, 5.153, .532, .073, .483), (.418, -.33, 3.872, .473, .308, -.71),
        (-.341, .336, 3.147, .448, .276, 2.318), (-.517, -.358, 1.948, .457, .579, -2.59),
        (.788, .112, 2.369, .491, .517, .308), (-.141, .215, 4.098, .417, .313, 1.211),
        (.199, -.629, 2.014, .401, .318, -1.913)]):
        t = place(x, y, .275, yaw) @ rotation(tilt, 'Y')
        points = []
        for z in (0, h*.763):
            points.extend((w*cos(k*tau/6), w*sin(k*tau/6), z) for k in range(6))
        points.append((w*.263, 0, h))
        for k in range(6):
            j = (k+1)%6
            solid(crystal[(i+k)%3], points, [(k, j, j+6, k+6), (k+6, j+6, 12)], t)
        solid(crystal[0], points, [tuple(reversed(range(6)))], t)
    # A lower matrix of dark ore sets each cluster into the sand.
    lathe(0, [(1.352, .081), (1.418, .355), (1.172, .619), (.515, .887)], n=7, smooth=False)
    for i in range(8):
        t = place(angle=i*tau/8) @ place(1.173, .065, .169) @ rotation(.319, 'Y')
        h = .537+.611*hash2(i, 83)
        lathe(crystal[i%3], [(.224, 0), (.274, h*.642), (.018, h)], t, 5, smooth=False)
    fans = []
    for i, (y, a, h) in enumerate(((-8.976, .348, .903), (-5.217, 1.047, .579),
                    (-.426, 2.554, 1.216), (4.688, 4.509, .774), (8.897, 1.631, 1.031))):
        for j, p in enumerate(PAIR):
            k = h+.127*hash2(i, j)
            fans.append(p @ place(6.28, y, 0, a) @ Matrix.Diagonal((1, 1, k, 1)))
    install('Canyon | mineral fans', fans)
    # Amber light catches the rim of each of the original braziers.
    ring(gold, .706, .111, .143, place(z=1.821), 16)
    for i in range(9):
        p = place(angle=i*tau/9)
        rib(gold, [(.39, 1.373), (.679, 1.776), (.74, 2.211), (.648, 2.432)], .027, p, 6)
        f = p @ place(.347, 0, 1.824) @ rotation(-.137, 'Y')
        h = .338+.428*hash2(i, 85)
        lathe(2 if i%2 else light, [(.139, 0), (.165, h*.252), (.024, h)], f, 5, smooth=False)
    ring(gold, .683, .064, .075, place(z=2.353), 16)
    install('Canyon | ember guards', [place(3.8*s, y) for s in SIDES for y in (-7, 1.5, 9)])

def main():
    global layer
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='Replace the generated layer')
    mode.add_argument('--check', action='store_true', help='Verify the published layer, the default')
    parser.add_argument('rooms', nargs='*', help='Room IDs, default all seven')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    manifest = json.loads((ROOT/'tools/interiors-manifest.json').read_text())
    rooms = manifest['rooms']
    pending = []
    for key in args.rooms or rooms:
        if key not in rooms:
            parser.error(f'No room {key} in the interiors manifest')
        path = ROOT/'parts'/key/'part.gltf'
        if path.is_symlink() or path.resolve().parent != ROOT/'parts'/key:
            raise ValueError('Unexpected output path')
        record = rooms[key]
        doc = read_base(path, record)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        layer = Layer(doc, record)
        globals()['room_'+key]()
        result = layer.finish()
        if not args.write and path.read_bytes() != result:
            raise ValueError(f'{key} requires a rebuild')
        print(f'{key} | {record["title"]} | +{layer.triangles} triangles | {len(result)} bytes')
        if args.write:
            pending.append((path, result))
    # Check every requested input and size before replacing any file.
    for path, result in pending:
        path.write_bytes(result)


if __name__ == '__main__':
    main()
