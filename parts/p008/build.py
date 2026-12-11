"""Zero-G Orbital Airlock Gallery  /  ~loopfunder-team

Run build() inside an empty Blender 5.3 scene. All surfaces, UVs and material
images are generated here. Share the piece under CC-BY-4.0.
"""

import bpy
from math import cos, sin, pi, tau, sqrt, floor, acos, atan2, hypot
from mathutils import Matrix, Vector

# All construction is in metres and Z up. The material tiles and the geometry
# are generated locally. This file requires no textures, add-ons or file access.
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


def field(n, xfreq, yfreq, seed):
    # Periodic bicubic blending, with both edges completely tileable.
    g = [[hash2(i+seed, j+3*seed) - .5 for i in range(xfreq)] for j in range(yfreq)]
    def stripe(freq):
        result = []
        for i in range(n):
            p = (i+.5) * freq/n
            j = floor(p)
            t = p-j
            result.append((j, (j+1) % freq, t*t*(3-2*t)))
        return result
    values = []
    xs = stripe(xfreq)
    for j, k, a in stripe(yfreq):
        row = [u+(v-u)*a for u, v in zip(g[j], g[k])]
        values.extend(row[x] + (row[y]-row[x])*t for x,y,t in xs)
    return values


def relief(kind, n):
    wood = kind == 'wood'
    w = 7 if wood else 1
    low = field(n, 4, 4, 162)
    middle = field(n, 12, 12*w, 701)
    high = field(n, 40, 40, 345)
    grit = field(n, n, n, 618)
    levels, colour, rough = [], [], []
    for i in range(n*n):
        x, y = (i % n + .5)/n, (i // n + .5)/n
        a, b, c, d = low[i], middle[i], high[i], grit[i]
        # Chromatic weathering, with a different spatial spectrum for each finish.
        hue = 0
        if kind in ('ashlar', 'brick', 'paving'):
            nx,ny = {'ashlar':(4,7), 'brick':(7,14), 'paving':(4,4)}[kind]
            v = y*ny + .032*c + .016*d
            u = x*nx + (.5 if floor(v)%2 and nx!=ny else 0) + .025*b + .012*d
            edge = min(abs(u-round(u)),abs(v-round(v))*nx/ny)
            seam = min(1,max(0,(.046-edge)*29))
            block = hash2(floor(u)%nx+6, floor(v)%ny+47)-.5
            l = .75 + .23*a + .17*b + .165*c + .12*d + .26*block - .30*seam
            h = .1*a + .08*b + .06*c + .05*d + .12*block - .31*seam
            hue = .06*block + .06*a
        elif kind=='glass':
            ripple = sin(6*tau*x + 4*a + 3*b + .48*c)
            flint = sin(13*tau*y + .7*ripple + 6*b)
            vein = max(0,1-abs((a+.39*b+.21*c)*14))
            l = .70 + .14*ripple + .18*flint + .29*b + .12*d - .32*vein
            h = .24*b+.15*flint+.09*ripple
            hue = .18*ripple
        elif kind=='wood':
            cut = y*38 + 1.1*a + .08*b + .022*c
            grain = sin(tau*cut)
            h = .08*a + .11*b + .05*c + .03*d + .055*grain
            l = .64 + .21*a + .24*b + .11*c + .08*d + .15*grain
            hue = .09*grain
        elif kind in ('titanium','ceramic'):
            brush = hash2(i//n,122)-.5
            stain = max(0.0,(-.25-a-b*.20-.18*c)*1.3)
            h = .031*a + .016*b + .009*c + .037*d + .042*brush
            l = .845 + .072*a + .045*b + .060*c + .082*d + .094*brush - stain*.34
            if kind=='ceramic':
                l = .87 + .075*a + .06*b + .047*d - stain*.22
                h *= .40
            hue = .024*stain
        elif kind=='metal':
            spot = max(0,.5-(a+b*.55+c*.23+.10*d)*1.5)
            h = .08*a + .032*b + .021*c + .024*d - .044*spot
            l = .88 - .25*spot + .12*b + .08*c + .13*d
            hue = .07*spot
        elif kind=='water':
            wave = sin(y*tau*15+5*a+1.5*b)
            h = .25*wave+.40*a+.15*b+.07*c
            l = .76+.09*wave+.2*a+.08*c
        else:
            vein = max(0, 1-abs((a + .34*b + .19*c + .035*d)*11))
            h = .14*a+.095*b+.075*c+.07*d-.04*vein
            l = .70+.32*a+.21*b+.16*c+.19*d-.135*vein
            hue = .09*a-.04*b
        levels.append(h)
        colour.append((l+hue, l+.06*b, l-hue))
        rough.append(.11*c+.05*d-.22*h-.075*a)
    return levels, colour, rough


def bake_cavities(levels, n, resolution=64):
    """Cycles AO on a small relief coupon, repeated into each finish's UVs."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 6
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 11
    scene.render.bake.margin = 0
    mesh = bpy.data.meshes.new('Relief proof')
    # Padding around the coupon lets the sampler see the adjacent repeat.
    m = resolution+5
    points = []
    faces = []
    for j in range(m):
        for i in range(m):
            x, y = (i-2)/resolution, (j-2)/resolution
            h = levels[(round(y*n)%n)*n+round(x*n)%n]
            points.append((x, y, h*.047))
            if i and j:
                k = j*m+i
                faces.append((k-m-1, k-m, k, k-1))
    mesh.from_pydata(points, [], faces)
    uv = mesh.uv_layers.new()
    for l in mesh.loops:
        uv.data[l.index].uv = points[l.vertex_index][:2]
    ob = bpy.data.objects.new('Patina proof', mesh)
    scene.collection.objects.link(ob)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    mat = bpy.data.materials.new('Cavity bake')
    mat.use_nodes = True
    mesh.materials.append(mat)
    tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
    img = bpy.data.images.new('Baked occlusion', n, n, alpha=False, float_buffer=True)
    img.colorspace_settings.name = 'Non-Color'
    tex.image = img
    mat.node_tree.nodes.active = tex
    bpy.ops.object.bake(type='AO', use_clear=True, margin=0)
    ambient = img.pixels[:][::4]
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    bpy.data.materials.remove(mat)
    bpy.data.images.remove(img)
    return ambient


def image(name, values, n, linear):
    img = bpy.data.images.new(name, n, n, alpha=False)
    if linear:
        img.colorspace_settings.name = 'Non-Color'
    img.pixels.foreach_set(values)
    img.update()
    img.pack()
    return img


def finish(kind, roughness, metal, n=256):
    height, colours, rough = relief(kind, n)
    ao = bake_cavities(height, n)
    rgb, arm, normal = [], [], []
    for i in range(n*n):
        x, y = i % n, i // n
        u = (height[y*n+(x-1)%n]-height[y*n+(x+1)%n])*1.1
        v = (height[(i-n)%(n*n)]-height[(i+n)%(n*n)])*1.1
        norm = .5/sqrt(1+u*u+v*v)
        normal.extend((.5+u*norm, .5+v*norm, .5+norm, 1.0))
        weather = .79+.21*ao[i]
        red, green, blue = colours[i]
        rgb.extend((red*weather, green*weather, blue*weather, 1.0))
        arm.extend((ao[i], max(.045,min(.99,roughness+rough[i])), metal, 1.0))
    return (image(kind+' colour', rgb, n, False),
            image(kind+' roughness metal', arm, n, True),
            image(kind+' normal', normal, n, True))


def linear_rgb(s):
    return tuple((int(s[i:i+2],16)/255)**2.2 for i in (0,2,4))


def materials(finishes, palette):
    for name, settings in finishes.items():
        tiles[name] = finish(*settings)
    for label, spec in palette.items():
        style, hue, scale = spec[:3]
        matscale[label] = scale
        mat = bpy.data.materials.new(label)
        mat.use_nodes = True
        mats[label] = mat
        tree = mat.node_tree
        node = tree.nodes.new
        wire = tree.links.new
        shader = tree.nodes.get('Principled BSDF')
        shader.location = 180, 80
        base = linear_rgb(hue)
        mat.diffuse_color = (*base,1.0)
        colour, packed, relief_map = tiles[style]
        def source(img, y):
            q = node('ShaderNodeTexImage')
            q.image = img
            q.location = -640, y
            return q.outputs['Color']
        tint = node('ShaderNodeMix')
        tint.data_type = 'RGBA'
        tint.location = -240, 360
        tint.blend_type = 'MULTIPLY'
        tint.inputs[0].default_value = 1
        tint.inputs[7].default_value = (*base,1)
        wire(source(colour, 360), tint.inputs[6])
        wire(tint.outputs[2], shader.inputs['Base Color'])
        if len(spec)>4:
            shader.inputs['Roughness'].default_value = spec[4]
        else:
            split = node('ShaderNodeSeparateColor')
            split.location = -220, 60
            wire(source(packed, 60), split.inputs[0])
            wire(split.outputs[1], shader.inputs['Roughness'])
            wire(split.outputs[2], shader.inputs['Metallic'])
            bump = node('ShaderNodeNormalMap')
            bump.location = -240,-210
            bump.inputs['Strength'].default_value = .72
            wire(source(relief_map,-250), bump.inputs['Color'])
            wire(bump.outputs[0], shader.inputs['Normal'])
        if len(spec)>3:
            shader.inputs['Emission Color'].default_value = (*base,1)
            shader.inputs['Emission Strength'].default_value = spec[3]


# The solids below are made out of oriented profiles rather than collections of
# unscaled default primitives. Curved bands receive arc-length UVs, while cut
# faces and blocks use a world-metre projector in the local construction frame.
mats, matscale, tiles = {}, {}, {}
pieces = {}
frame = I


def solid(mat, points, faces, transform=I, smooth=(), uvs=None):
    vert, face, attrs = pieces.setdefault(mat, ([], [], []))
    offset = len(vert)
    s = matscale[mat]
    coords = [transform @ Vector(p) for p in points]
    vert.extend(coords)
    for i, f in enumerate(faces):
        face.append(tuple(k+offset for k in f))
        explicit = uvs[i] if uvs and i<len(uvs) else None
        if explicit is None:
            a,b,c = [coords[k] for k in f[:3]]
            n = (b-a).cross(c-a)
            ax = max(range(3),key=lambda k: abs(n[k]))
            u,v = (ax+1)%3, (ax+2)%3
            if n[ax]<0:
                u,v = v,u
            explicit = [(coords[k][u],coords[k][v]) for k in f]
        attrs.append((i in smooth, [(u/s,v/s) for u,v in explicit]))


def install(label, placements=(I,)):
    """Publish a kit module as shared Blender mesh data, once per placement."""
    for mat,(verts,faces,attrs) in pieces.items():
        mesh = bpy.data.meshes.new(label+' | '+mat)
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(mats[mat])
        layer = mesh.uv_layers.new(name='Metres')
        for face, (smooth, uvs) in zip(mesh.polygons,attrs):
            face.use_smooth = smooth
            for i,pair in zip(face.loop_indices,uvs):
                layer.data[i].uv = pair
        mesh.update()
        for tr in placements:
            ob = bpy.data.objects.new(mesh.name, mesh)
            bpy.context.scene.collection.objects.link(ob)
            ob.matrix_world = tr
    pieces.clear()


def poly(mat, outline, h, tr=I, top=None):
    # Outline winds counterclockwise as seen from above.
    n = len(outline)
    points = [(x,y,-h*.5) for x,y in outline]+[(x,y,h*.5) for x,y in (top or outline)]
    faces = [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    faces.extend([tuple(reversed(range(n))),tuple(range(n,2*n))])
    solid(mat,points,faces,tr)


def box(mat, c, dims, tr=I, bevel=0):
    x,y,h = dims[0]/2,dims[1]/2,dims[2]
    tf = tr @ place(*c)
    if bevel:
        b = min(bevel, .86*x,.86*y,.39*h)
        loop = [(-x+b,-y),(x-b,-y),(x,-y+b),(x,y-b),(x-b,y),(-x+b,y),(-x,y-b),(-x,-y+b)]
        poly(mat,loop,h,tf)
    else:
        poly(mat, [(-x,-y),(x,-y),(x,y),(-x,y)],h,tf)


def strut(mat, a, b, width, depth=None, tr=I, bevel=0):
    # Make the beam's long axis track the endpoints.
    a,b = Vector(a), Vector(b)
    w = b-a
    norm = w.normalized()
    side = norm.cross(Y if abs(norm.y)<.998 else X).normalized()
    down = norm.cross(side)
    axes = Matrix((side, down, norm)).transposed().to_4x4()
    box(mat,(0,0,0),(width,depth or width,w.length),tr @ Matrix.Translation((a+b)*.5) @ axes,bevel)


def lathe(mat, profile, tr=I, n=24, closed=False, smooth=True, phase=0, span=tau):
    """Ordered (radius, height) section from bottom to top, spun around Z."""
    m = len(profile)
    full = abs(span-tau)<1e-6
    pts, fs, uv, sm = [], [], [], set()
    for i in range(n if full else n+1):
        t = phase+span*i/n
        pts.extend((r*cos(t),r*sin(t),z) for r,z in profile)
    distances = [0]
    for (r,z),(r1,z1) in zip(profile,profile[1:]+profile[:1]):
        distances.append(distances[-1]+hypot(r1-r,z1-z))
    for i in range(n):
        k = i*m
        l = (i+1)*m%len(pts)
        for j in range(m if closed else m-1):
            h = (j+1)%m
            fs.append((k+j,l+j,l+h,k+h))
            if smooth and abs(profile[j][1]-profile[h][1])>1e-5:
                sm.add(len(fs)-1)
            r = .5*(profile[j][0]+profile[h][0])
            u,v = span*i*r/n, span*(i+1)*r/n
            uv.append([(u,distances[j]),(v,distances[j]),(v,distances[j+1]),(u,distances[j+1])])
    if not closed:
        fs.extend([tuple(reversed(range(0,len(pts),m))),tuple(range(m-1,len(pts),m))])
    elif not full:
        fs.extend([tuple(range(m)),tuple(reversed(range(n*m,(n+1)*m)))])
    solid(mat,pts,fs,tr,sm,uv)


def rod(mat, a, b, radius, n=12, tr=I, smooth=True, upper=None):
    a,b = Vector(a),Vector(b)
    d = b-a
    tf = tr @ Matrix.Translation(a) @ d.to_track_quat('Z','Y').to_matrix().to_4x4()
    lathe(mat,[(radius,0),(upper if upper is not None else radius,d.length)],tf,n,smooth=smooth)


def ring(mat, r, w, depth, tr, n=48, phase=0, span=tau, smooth=True):
    r0,r1 = r-w*.5,r+w*.5
    d = depth*.5
    lathe(mat,[(r1,-d),(r1,d),(r0,d),(r0,-d)],tr,n,True,smooth,phase,span)


def rib(mat, path, radius, tr=I, n=8, smooth=True):
    """Follow a curve in the local XZ plane with an octagonal or round section."""
    verts, fs,uvs = [],[],[]
    arc = [0]
    for i,(x,z) in enumerate(path):
        if i:
            arc.append(arc[-1]+hypot(x-path[i-1][0],z-path[i-1][1]))
        p,q = path[max(i-1,0)],path[min(i+1,len(path)-1)]
        v = Vector((q[0]-p[0],0,q[1]-p[1])).normalized()
        right = v.cross(Y)
        for j in range(n):
            t = j*tau/n
            verts.append(Vector((x,0,z))+radius*(cos(t)*Y+sin(t)*right))
    for i in range(len(path)-1):
        for j in range(n):
            k = i*n+j
            l = i*n+(j+1)%n
            fs.append((k,l,l+n,k+n))
            a,b = tau*j*radius/n,tau*(j+1)*radius/n
            uvs.append([(a,arc[i]),(b,arc[i]),(b,arc[i+1]),(a,arc[i+1])])
    fs.extend([tuple(reversed(range(n))),tuple(range(len(verts)-n,len(verts)))])
    solid(mat,verts,fs,tr,range(len(uvs)) if smooth else (),uvs)


# Airlock 08. The octagonal service chassis stands on four cradles. The
# cylindrical pressure liner floats inside it on the three docking rings.
T='Bead-blasted titanium'
W='Porcelain enamel'
D='Blued steel'
K='Graphite seals'
P='Safety yellow'
U='Anodised copper'
A='Filament'
C='Phosphor'
S='Sea green'
F='Fire orange'
SIGNS=(-1,1)
MIRROR=(I,place(angle=pi))


def annulus():
    # Local XY becomes XZ. Separate gasket, raised metal field, dogging lugs
    # and two light pipes. The innermost clear radius is four metres.
    face=place(0,-12.82,5.28) @ rotation(pi/2)
    lathe(D,[(4.78,-.82),(4.99,-.62),(5.14,.18),(5.04,.68),(4.78,.95),
             (4.21,.95),(4.05,.79),(4.05,-.68),(4.23,-.82)],face,64,True)
    for mat,r,w,z,h in [(W,4.66,.78,.93,.26),(K,4.46,.23,1.05,.10),
                        (P,4.48,.10,1.096,.063),(K,4.947,.113,1.066,.08),
                        (T,4.265,.18,.98,.31),(T,4.19,.2,-.835,.25),
                        (W,4.59,.64,-.811,.12),(K,4.06,.108,.118,.91),
                        (C,4.018,.046,.292,.145),(A,4.023,.048,-.12,.057)]:
        ring(mat,r,w,h,face @ place(z=z),56)
    for i in range(24):
        a=i*tau/24
        f=face @ place(angle=a)
        # Serrated titanium lock teeth rise through the gilded flange.
        box(D,(4.737,0,1.09),(.36,.49,.145),f,.056)
        rod(T,(4.734,0,1.12),(4.734,0,1.207),.14,6,f,False)
        box(K,(4.73,.55,1.053),(.215,.41,.049),f,.04)
        box(C if i%6 else A,(4.73,.55,1.078),(.101,.325,.037),f)
        # Amber lock dots on the interior face.
        rod(P if i%3==0 else T,(4.53,0,-.918),(4.53,0,-.853),.144,6,f,False)
        ring(W if i%3 else F,5.06,.198,.93,f @ place(z=.058),3,-.097,.194,False)
    # Flare the pressurised liner into a stepped hatch surround. The lower
    # rim stops at the deck and the upper ring meets the roof clamps.
    bell = place(0,-12.29,5.28) @ rotation(pi/2)
    lathe(D,[(5.04,-.032),(5.93,-1.33),(5.72,-1.36),(4.71,-.01)],bell,48,True,True,-.88,pi+1.76)
    ring(T,5.34,.186,.205,bell @ place(z=-.59),48,-.875,pi+1.75)
    ring(P,4.624,.43,.062,face @ place(z=-.881),64)
    for i in range(40):
        a=tau*i/40
        f=face @ place(angle=a)
        poly(K,[(4.366,-.234),(4.874,.027),(4.874,.38),(4.366,.099)],.06,f @ place(z=-.924))
    # Butt plates and chevrons bracketing the two end hatch rings.
    for k in SIGNS:
        t=place(5.18*k,-12.45)
        box(K,(0,0,1.33),(2.15,1.86,2.25),t,.23)
        strut(T,(0,-.24,.8),(-k*1.20,-.22,3.52),.94,.79,t,.092)
        box(D,(0,-.93,1.17),(2.21,.19,.91),t,.05)
        for j in range(5):
            x=-.94+j*.4
            poly(P,[(x,-.43),(x+.202,-.43),(x+.509,.43),(x+.301,.43)],.038,
                 t @ place(0,-1.038,1.17) @ rotation(pi/2))
    # Split overhead clamp and mechanical index marks.
    box(D,(0,-12.61,10.28),(3.29,1.51,.57),I,.16)
    box(P,(0,-13.414,10.29),(2.13,.18,.4),I,.052)
    for x in range(-4,5):
        box(K,(x*.234,-13.526,10.346),(.083,.079,.231 if x%2 else .302))
    install('Lock 08 | conical hatch',MIRROR)


def tunnel():
    # An open central skylight gives the visitor a glimpse across the lock.
    # Pressure skins are staggered in depth to leave visible reveal lines.
    for q in [1]:
        t=place(0,0,5.83) @ rotation(pi/2)
        phase=(-.995 if q==1 else pi-.995)
        ring(K,5.72,.18,22.62,t,23,phase,1.99)
        for j in range(5):
            z=(j-2)*4.49
            for m in range(4):
                a=phase+.497*m
                ring(T if m%2 else D,5.94,.29,4.35,t @ place(z=z),8,a+.008,.47)
                ring(W if m%2==0 else T,5.56,.24,4.34,t @ place(z=z),8,a+.011,.46)
                if m==2:
                    ring(U,6.112,.119,4.19,t @ place(z=z),6,a+.142,.13)
    install('Pressure jacket | skin',MIRROR)
    # Six metal webs carry the cutaway roof spine.
    for y in [0]:
        t=place(0,y,5.83) @ rotation(pi/2)
        # Keep the underside of the pressure shell above the deck.
        ring(D,5.64,.8,.36,t,48,-.926,pi+1.852)
        ring(T,5.97,.291,.59,t,48,-.923,pi+1.846)
        ring(W,5.35,.273,.42,t,48,-.912,pi+1.824)
        for a in (.49,pi-.49):
            f=t @ place(angle=a)
            box(P,(5.33,0,0),(.53,.68,.756),f,.113)
            box(K,(5.118,0,0),(.21,.37,.58),f,.062)
            box(C,(5.022,0,0),(.07,.2,.42),f,.013)
    install('Pressure jacket | radial web',[place(0,y) for y in [-11.19,-6.73,-2.24,2.24,6.73,11.19]])
    # Inspection bolts and gasket lines sit just proud of the pressure liner.
    for a in (-.923,-.55,.55,.918):
        tf=place(0,0,5.83) @ rotation(-a,'Y')
        for y in (-1.8,-.86,0,.86,1.8):
            rod(D,(5.38,y,0),(5.527,y,0),.072,6,tf,False)
    for a in (-.664,.664):
        tf=place(0,0,5.83) @ rotation(-a,'Y')
        box(T,(5.415,0,0),(.084,2.91,.055),tf)
    install('Locking studs',[place(0,4.468*i,0,a) for i in (-2,-1,0,1,2) for a in (0,pi)])
    # Crown light tracks and exposed signal trunking on the dorsal frame.
    for q in SIGNS:
        x=q*2.039
        box(K,(x,0,11.12),(.56,23.9,.55),I,.078)
        box(T,(x,0,11.42),(.47,24.2,.22),I,.081)
        for j in range(5):
            y=(j-2)*4.489
            box(C,(x,y,10.844),(.287,3.713,.122),I,.045)
        rod(U,(x*.77,-12.38,11.36),(x*.77,12.38,11.36),.149,12)
        for y in SIGNS:
            strut(T,(x,11.19*y,11.11),(x*.53,12.77*y,10.28),.364,.41)
    install('Pressure jacket | rib and liner')


def platforms():
    box(K,(0,0,.254),(13.82,28.82,.508),I,.78)
    box(T,(0,0,.549),(12.91,28.656,.145),I,.54)
    install('Bolted deck | subfloor')
    for i in range(1):
        y=0
        box(D,(0,y,.626),(6.58,1.771,.107),I,.093)
        box(T,(0,y,.69),(4.19,1.69,.064),I,.14)
        for k in SIGNS:
            x=k*2.79
            box(K,(x,y,.697),(.86,1.708,.066),I,.068)
            box(P,(x+.222*k,y,.733),(.111,1.64,.041))
            for j in range(5):
                box(T,(x-k*.118,y-.62+.31*j,.731),(.38,.146,.035))
    install('Deck | service hatch',[place(0,(i-7)*1.811) for i in range(15)])
    for k in SIGNS:
        # Oblique anti-slip stripes and two inset amber floor runners.
        x=3.66*k
        box(K,(x,0,.666),(.637,23.77,.124),I,.04)
        for j in range(42):
            y=-11.27+j*.54
            poly(P,[(-.291,-.259),(.291,.033),(.291,.245),(-.291,-.049)],.046,place(x,y,.733))
        box(A,(k*2.231,0,.693),(.078,26.87,.067))
        box(D,(5.2*k,0,.918),(2.116,22.341,.68),I,.094)
    # The pair of aisle arrows points into the next room.
    for y in (-10.78,-9.82,-1.02,-.06,9.17,10.12):
        poly(P,[(-1.08,-.36),(0,.21),(1.08,-.36),(1.08,-.105),(0,.57),(-1.08,-.105)],.044,place(0,y,.727))
    install('Threshold and inspection grilles')


def banks():
    # Outboard copper coolant pipes, gaskets and faceted chassis.
    for z,r in [(2.1,.26),(2.69,.192),(8.72,.201)]:
        x=5.86 if z<4 else 5.51
        rod(U,(x,-11.82,z),(x,11.82,z),r,16)
        for i in range(6):
            y=-11.18+4.472*i
            rod(D,(x,y-.22,z),(x,y+.22,z),r+.095,12)
            rod(W,(x,y-.063,z),(x,y+.063,z),r+.124,12)
    for y in (-11.19,-6.73,-2.24,2.24,6.73,11.19):
        strut(D,(6.31,y,.55),(4.851,y,2.65),.46,.462,I,.046)
        strut(T,(6.3,y,.55),(5.97,y,5.57),.48,.52,I,.061)
        box(W,(6.23,y,.736),(.941,1.08,.603),I,.086)
        box(P,(6.33,y,2.771),(.364,.693,.235),I,.04)
        box(T,(5.71,y,8.341),(.713,.538,1.308),I,.117)
    # Two gasketed access plates with enamel serial markings.
    for y in (-4.47,4.47):
        t=place(6.1,y,5.28,pi/2)
        box(K,(0,0,0),(2.84,.29,1.66),t,.116)
        box(D,(0,-.182,0),(2.59,.09,1.52),t,.044)
        digits(t @ place(0,-.245,0),.93)
        for x in SIGNS:
            for z in SIGNS:
                rod(T,(x*1.16,-.287,.59*z),(x*1.16,-.18,.59*z),.067,6,t,False)
        box(C,(0,-.103,-.814),(2.41,.196,.084),t)
    for y in (-8.96,-.04,8.96):
        box(D,(6.115,y,5.52),(.56,3.95,2.765),I,.067)
        box(K,(6.4,y,5.51),(.11,3.51,2.286),I,.021)
        for j in range(12):
            yy=y-1.52+.277*j
            box(T,(6.487,yy,5.54),(.2,.112,1.96),I,.032)
        box(F,(6.448,y,6.676),(.19,2.789,.126))
    install('Casing | coolant loops and vents',MIRROR)


def digits(tr,scale=1):
    # Room number in raised enamel, read from the negative Y side.
    for i in range(2):
        t=tr @ place((i-.5)*.828*scale,0,0)
        for x in (-.282,.282):
            box(P,(x*scale,0,0),(.116*scale,.058,1.029*scale),t)
        for z in ((-.548,.548) if not i else (-.548,0,.548)):
            box(P,(0,0,z*scale),(.661*scale,.057,.121*scale),t)


def consoles():
    # Local negative Y faces the centre aisle.
    tr=place(4.432,0,0,-pi/2)
    box(D,(0,.11,3.079),(3.68,.835,4.566),tr,.123)
    box(K,(0,-.337,3.711),(3.341,.168,2.89),tr,.073)
    box(T,(0,-.135,5.311),(3.846,1.288,.294),tr,.124)
    box(W,(0,-.381,1.656),(3.192,.29,1.128),tr,.153)
    for s in SIGNS:
        x=1.751*s
        box(T,(x,-.317,3.331),(.179,.503,3.936),tr,.042)
        box(A,(x,-.592,3.332),(.078,.091,1.716),tr)
    for k in SIGNS:
        strut(K,(1.364*k,.073,5.253),(1.364*k,1.205,6.67),.173,.213,tr)
        rod(T,(1.535*k,-.439,2.357),(1.535*k,-.439,4.976),.047,8,tr)
    for j in range(4):
        box(D,(-.54,-.459,3.478+.384*j),(1.78,.018,.023),tr)
    # Deck plan, live pressure graph and individual illuminated keys.
    box(S,(-.513,-.414,4.053),(1.928,.082,1.512),tr,.031)
    for j in range(14):
        x=-1.3+.116*j
        h=.119+.833*hash2(j,122)
        box(A if j in (2,4,5) else C,(x,-.459,3.478+h*.5),(.054,.042,h),tr)
    for j in range(8):
        box(C,(1.029,-.455,3.401+j*.185),(.289+.64*hash2(j,44),.09,.051),tr)
    for u in range(10):
        for v in range(2):
            box([K,A,T,F,P,C][(u+v*2)%6],(-1.355+u*.302,-.495,2.596+v*.276),(.166,.153,.13),tr,.032)
    # The safety rail turns back to the panel at both ends.
    rod(P,(-1.475,-.987,2.226),(1.475,-.987,2.226),.065,10,tr)
    for s in SIGNS:
        rod(P,(s*1.475,-.987,2.226),(s*1.475,-.227,2.226),.067,10,tr)
    # A dark return beneath the console, with a short vent intake.
    strut(K,(-1.493,-.494,2.083),(1.493,-.494,2.083),.185,.118,tr)
    for i in range(11):
        box(T,(-1.25+.25*i,-.569,2.085),(.109,.072,.069),tr)
    # Paired racks look inward on both walls.
    install('Telemetry bay | readouts and keys',[place(0,y,0,a) for y in (-8.936,0,8.936) for a in (0,pi)])


def build():
    materials({'alloy':('titanium',.293,.79,256),'oxide':('titanium',.34,.55,224),
               'paint':('ceramic',.39,.13,224),'poly':('ceramic',.77,.018,192)},
              {T:('alloy','AEBBC1',2.2),W:('paint','D8DCD5',2.2),D:('oxide','465361',2.6),
               K:('poly','1D262E',1.46),P:('paint','FFB615',1.3),U:('alloy','B06B42',2.14),
               A:('paint','FF982E',1.45,2.15,.28),C:('paint','60C5ED',1.51,2.28,.21),
               S:('paint','12576A',1.51,.35,.17),F:('paint','CC4933',1.25,.19,.31)})
    platforms()
    annulus()
    tunnel()
    banks()
    consoles()


if __name__ == "__main__":
    build()
