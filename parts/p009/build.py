"""Venetian Canal Lock Chamber  /  ~loopfunder-team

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


# Lock on a back canal. A long, low island is split in two by the waterway.
# Both gate leaves swing clear of the rail. The high bridge is seen in
# profile before the fly-through takes the visitor beneath its springing.
L='Istrian limestone'
B='Venetian red brick'
W='Tidewater oak'
D='Wrought iron'
M='Salt and algae'
P='Lagoon'
G='Fired brass'
C='Lantern'
A='Red oxblood'
S='Verdigris'
F='Dark glazing'
SIDES=(-1,1)
PAIR=[I,place(angle=pi)]


def canal():
    box(M,(0,0,.093),(25.72,28.97,.186),I,.56)
    # Small vertical undulations catch light from the lanterns and reveal
    # the long edges of the canal. The sides disappear into stonework.
    points,faces=[],[]
    m,n=26,61
    for j in range(n):
        y=-14.471+28.942*j/(n-1)
        for i in range(m):
            x=-6.32+12.64*i/(m-1)
            h=.537+.028*sin(4.2*y+.96*x)+.018*sin(3.443*x+1.5*y)+.011*cos(17*y-3*x)
            if j in (0,n-1): h=.151
            points.append((x,y,h))
            if i and j:
                k=i+j*m
                faces.append((k-m-1,k-m,k,k-1))
    solid(P,points,faces,I,range(len(faces)))
    install('Canal | tidal run')
    # Cut-stone quay with a dark intertidal band, corbels and projecting cope.
    box(L,(9.435,0,.84),(6.91,28.88,1.50),I,.356)
    box(M,(6.094,0,.543),(.426,28.72,.86),I,.09)
    box(L,(6.018,0,1.107),(.41,28.718,.15),I,.056)
    box(L,(9.437,0,1.638),(7.11,28.54,.177),I,.104)
    for i in range(20):
        y=1.393*(i-9.5)
        box(L,(6.03,y,1.717),(.769,1.374,.169),I,.047)
        if i%3==0:
            strut(M,(5.979,y,.752),(5.711,y,1.693),.239,.301)
    install('Quays | tide mark',PAIR)


def gate():
    # Left-handed leaf turns into the canal, mirrored at the second pair of gates.
    a=place(5.63,-10.81,.18,.39)
    for j in range(16):
        l=.15+j*.303
        box(W,(0,l,1.759),(.38,.291,3.421+.052*hash2(9,j)),a,.022)
    for z in (.38,1.734,3.309):
        box(W,(0,2.435,z),(.499,4.96,.216),a,.049)
        box(D,(-.27,2.449,z),(.071,4.894,.127),a)
        for i in range(7):
            y=.237+.713*i
            rod(G,(-.351,y,z),(-.27,y,z),.061,6,a,False)
    for y in (0,4.85):
        box(W,(0,y,1.819),(.529,.243,3.829),a,.052)
        box(D,(0,y,3.77),(.577,.28,.177),a,.043)
    for i in (0,1):
        z=.39+i*1.488
        strut(D,(-.214,.03,z),(-.214,4.85,z+1.36),.094,.154,a)
    for z in (.26,1.55,3.02,3.78):
        rod(D,(5.63,-10.81,z),(5.63,-10.81,z+.325),.421,14)
    rod(G,(5.63,-10.81,.14),(5.63,-10.81,4.324),.168,14)
    rod(D,(5.63,-10.81,3.996),(6.32,-10.81,3.996),.13,10)
    # Turned iron windlass and wound line hauled back to the upper leaf.
    t=place(6.957,-6.23,1.674)
    lathe(D,[(.79,0),(.78,.185),(.62,.284),(.566,.45),(.422,.728),(.399,1.25),
             (.559,1.495),(.639,1.52),(.622,1.748),(.32,1.81)],t,20)
    for i in range(5):
        ring(W,.454,.15,.117,t @ place(z=.783+.121*i),18)
    lathe(G,[(.34,1.798),(.26,1.982),(.124,2.069)],t,10)
    rod(W,(6.582,-6.537,2.87),(3.883,-6.35,3.593),.069,10)
    rod(D,(-.91,0,1.645),(.91,0,1.645),.093,8,t)
    rod(D,(0,-.93,1.645),(0,.93,1.645),.091,8,t)
    install('Miter gate | fork and windlass',PAIR+[t @ Matrix.Diagonal((-1,1,1,1)) for t in PAIR])


def bridge():
    # High elliptical soffit, tessellated spandrel wall, stair and carved
    # parapets. The underside is continuous, with no hidden block closing it.
    w=6.4
    half=12.13
    r=37
    def level(x):
        return 9.34-7.35*(abs(x)/half)**1.55
    pts=[]
    fs=[]
    for i in range(r+1):
        th=pi*i/r
        x,z=-w*cos(th),2.26+4.94*sin(th)
        top=level(x)
        pts.extend(((x,-1.765,z),(x,1.765,z),(x,1.765,top),(x,-1.765,top)))
        if i:
            k=i*4
            for j in range(4):
                l=(j+1)%4
                fs.append((k-4+j,k-4+l,k+l,k+j))
    fs.extend([(3,2,1,0),(4*r,4*r+1,4*r+2,4*r+3)])
    solid(B,pts,fs)
    for s in SIDES:
        # Buttress from waterline up to the first corbel.
        coords=[(6.04,.147),(12.24,.147),(12.24,1.812)]
        coords += [(x,level(x)) for x in (11.84,10.5,9.44,8.1,7.35,6.14)]
        poly(B,coords,3.586,place(angle=0 if s>0 else pi) @ rotation(pi/2))
        box(M,(6.152*s,0,.717),(.476,3.787,.963),I,.076)
        box(L,(6.267*s,0,2.156),(.763,3.928,.427),I,.125)
    for i in range(53):
        x=-half+(i+.5)*2*half/53
        box(L,(x,0,level(x)-.094),(.49,3.841,.512),I,.021)
    install('Bridge | brick spandrels')
    # Individually set voussoirs with lime joints and a large central key.
    face=place(0,-1.78,0) @ rotation(pi/2)
    for i in range(25):
        def pt(t,m):
            return ((6.21+m)*cos(t),2.26+(4.852+m)*sin(t))
        a=(i+.018)*pi/25
        b=(i+.982)*pi/25
        k=.556 if i!=12 else .782
        poly(L,[pt(a,0),pt(a,k),pt(b,k),pt(b,0)],.342,face)
    for i in range(30):
        x=-11.6+23.2*i/29
        t=place(x,-1.68,level(x)+.017)
        lathe(L,[(.15,-.404),(.15,.24),(.079,.401),(.104,.685),(.078,.828),
                 (.157,.901),(.153,1.241)],t,8,smooth=False)
        if i in (0,6,14,15,23,29):
            box(L,(0,0,.505),(.378,.477,1.584),t,.055)
    line=[(x,level(x)+1.17) for x in [i*.58 for i in range(-20,21)]]
    rib(L,line,.174,place(0,-1.68),8,False)
    rib(G,[(x,z+.139) for x,z in line],.078,place(0,-1.68),6)
    # Moss grows thickest on the damp abutment and hides in the joints.
    for i in range(16):
        x=6.659+.39*hash2(i,88)
        z=2.28+.201*i
        x-=.127*i*i/24
        w=.068+.13*hash2(i,78)
        poly(M,[(x-w,z),(x-.63*w,z-.297),(x+w,z+.114),(x+.75*w,z+.279),(x-.3*w,z+.326)],.288,place(0,-1.892,0) @ rotation(pi/2))
    install('Bridge | balustrades and keystones',PAIR)


def striped_posts():
    for i in range(7):
        rod(S if i%2 else G,(0,0,.15+.576*i),(0,0,.744+.576*i),.203+.008*(i%2),12)
    lathe(D,[(.201,4.148),(.289,4.261),(.197,4.374),(.046,4.657)],I,12)
    for z in (1.02,1.563):
        box(D,(.272,0,z),(.693,.155,.162),I,.036)
    install('Mooring | enamel poles',[place(5.538*s,y,0,0 if s>0 else pi) for s in SIDES for y in (-12.3,-3.2,3.2,12.3)])


def lanterns():
    lathe(D,[(.311,0),(.29,.18),(.145,.354),(.105,.87),(.064,2.25),(.22,2.48)],I,10)
    lathe(G,[(.261,2.438),(.288,2.56),(.219,2.604)],I,8)
    lathe(C,[(.192,2.593),(.312,3.195)],I,6,smooth=False)
    for i in range(6):
        rod(D,(.185,0,2.53),(.336,0,3.226),.029,5,place(angle=i*pi/3))
    lathe(D,[(.41,3.171),(.238,3.415),(.084,3.455),(.03,3.661)],I,6,smooth=False)
    install('Lanterns | hexagonal metalwork',[place(s*x,y,z) for s in SIDES for x,y,z in
        ((6.52,-3.27,1.689),(6.52,3.27,1.689),(7.77,11.71,1.689),(.4,1.68,10.537),(.4,-1.68,10.537))])


def lockhouse():
    # A high brick warden's house and its tiled roof. Local -Y faces the water.
    t=place(10.51,-7.96,0,-pi/2)
    box(B,(0,0,6.896),(9.441,3.999,10.462),t,.14)
    for z in (2.347,5.178,8.486,11.85):
        box(L,(0,0,z),(9.76,4.228,.177),t,.097)
    for s in SIDES:
        strut(A,(0,0,13.927),(0,s*2.441,12.108),10.131,.306,t)
    roof=[(-2.31,12.013),(2.31,12.013),(0,13.951)]
    poly(A,roof,9.558,t @ place(angle=pi/2) @ rotation(pi/2))
    for x in (-3.58,2.83):
        box(B,(x,0,13.566),(.887,.822,2.964),t,.06)
        box(L,(x,0,15.046),(1.14,1.041,.227),t,.057)
        lathe(A,[(.357,15.155),(.278,15.494),(.443,15.711),(.448,15.818)],t @ place(x,0),8,smooth=False)
    for i in range(21):
        box(L,(-4.61+i*.462,-2.056,11.691),(.231,.496,.369),t,.032)
    install('Lock keeper | tiled eaves',PAIR)
    # Three paired arches, fanlights and slatted shutters on every floor.
    box(F,(0,0,1.02),(1.75,.254,2.11),I,.041)
    poly(F,[(-.84,1.935),(.84,1.935),(.72,2.42),(.16,2.836),(-.16,2.836),(-.72,2.42)],.225,rotation(pi/2))
    for s in SIDES:
        rod(L,(s*.883,0,0),(s*.883,0,2.032),.141,8)
        box(S,(s*1.214,-.081,1.04),(.523,.16,1.895),I,.036)
        for i in range(6):
            box(D,(s*1.218,-.157,.269+.298*i),(.406,.086,.087))
        strut(G,(0,-.135,1.934),(.6*s,-.135,2.516),.036,.04)
    ring(L,.89,.216,.325,place(0,0,1.971) @ rotation(pi/2),16,0,pi)
    box(L,(0,0,.036),(2.294,.59,.185),I,.061)
    box(L,(0,-.043,1.949),(2.112,.316,.134),I,.026)
    box(W,(0,-.136,1.201),(.134,.134,2.493))
    for z in (.6,1.242):
        box(G,(0,-.124,z),(1.81,.066,.043))
    inside=[p @ t @ place(x,-2.023,z) for p in PAIR for x in (-3.049,0,3.049) for z in (2.067,5.325,8.627)]
    outside=[p @ t @ place(x,2.023,z,pi) for p in PAIR for x in (-3.049,0,3.049) for z in (2.067,5.325,8.627)]
    install('Lock keeper | shuttered bifora',inside+outside)


def storehouse():
    # The smaller shaded arcade serves as an open freight store. It shares
    # the old port's green shutters and a half-round ermine roof moulding.
    t=place(-10.9,-8.219,0,pi/2)
    box(B,(0,0,3.132),(8.431,2.879,2.943),t,.105)
    for x in (-4.17,-1.39,1.39,4.17):
        box(L,(x,-1.929,2.798),(.434,1.413,2.426),t,.072)
        box(M,(x,-1.872,1.996),(.532,1.762,.53),t,.071)
        box(L,(x,-1.79,3.845),(.551,1.841,.25),t,.038)
    for x in (-2.78,0,2.78):
        a=t @ place(x,-1.609,0)
        box(F,(0,0,2.894),(2.585,.51,2.398),a)
        ring(B,1.362,.491,1.447,a @ place(0,-.425,3.767) @ rotation(pi/2),18,0,pi)
        ring(L,1.125,.163,1.578,a @ place(0,-.419,3.767) @ rotation(pi/2),18,0,pi)
        for i in range(7):
            box(W,((i-3)*.34,-.32,2.899),(.319,.18,2.342),a)
        box(D,(0,-.441,3.414),(2.456,.1,.126),a)
        box(G,(0,-.453,2.626),(2.392,.11,.104),a)
    box(B,(0,-.432,4.739),(8.843,3.478,1.07),t,.043)
    box(L,(0,-.46,5.288),(9.05,4.426,.168),t,.087)
    strut(A,(0,-2.867,5.392),(0,2.18,6.593),9.33,.269,t)
    # Fill the wedge under the raking tiles, with a cedar fascia and
    # ventilated shutters to the towpath.
    poly(W,[(-2.16,5.282),(1.72,5.282),(1.72,6.347),(-2.16,5.421)],8.559,t @ place(angle=pi/2) @ rotation(pi/2))
    for x in (-2.667,0,2.667):
        u=t @ place(x,1.423,3.49,pi)
        box(W,(0,0,0),(1.95,.168,1.637),u)
        box(S,(0,-.084,0),(1.691,.072,1.51),u)
        for j in range(5):
            box(D,(0,-.127,-.497+.251*j),(1.598,.055,.071),u)
        box(L,(0,-.069,-.828),(2.04,.329,.127),u)
        box(L,(0,-.049,.84),(2.183,.292,.217),u)
        box(W,(0,-.129,0),(.097,.069,1.46),u)
    for i in range(25):
        x=(i-12)*.372
        rod(A,(x,-2.87,5.515),(x,2.18,6.709),.079,7,t)
    for s in SIDES:
        x=4.151*s
        strut(W,(x,1.19,5.292),(x,1.19,6.231),.21,.24,t)
        strut(W,(x,-.33,5.341),(x,1.28,6.288),.15,.23,t)
    install('Store | recessed doors and lean-to',PAIR)


def landing():
    # The open workboat is built from a sequence of narrowing frames. An
    # upturned prow, gilt tholepins and oars follow the curve of the gunwale.
    t=place(-4.26,-3.31,.37,-.075)
    for s in SIDES:
        points=[]
        faces=[]
        for i in range(17):
            a=i/16
            width=.098+.91*(sin(a*pi)**.745)
            z=.59+.39*(2*a-1)**4+.17*a**7
            y=(a-.5)*5.10
            points.extend(((.57*width*s,y,.041),(width*s,y,z),
                           ((width-.064)*s,y,z),((width*.57-.023)*s,y,.11)))
            if i:
                k=4*i
                for j in range(4):
                    l=(j+1)%4
                    f=(k-4+j,k-4+l,k+l,k+j)
                    faces.append(f if s<0 else f[::-1])
                p,q=points[k-3],points[k+1]
                strut(G,p,q,.059,.087,t)
        faces.extend([(3,2,1,0),(64,65,66,67)])
        solid(S,points,faces,t)
    for k in SIDES:
        rod(W,(0,2.56*k,-.02),(0,2.56*k,1.007),.133,10,t)
    for i in range(9):
        y=(i-4)*.504
        box(W,(0,y,.213),(1.457-.148*max(0,abs(i-4)-1),.521,.133),t,.043)
    for y in (-1.16,0,1.16):
        box(W,(0,y,.571),(1.957-.316*abs(y),.31,.111),t,.037)
    for x in (-.153,.153):
        rod(L,(x,-1.946,.675),(x,1.774,.717),.054,8,t)
        box(W,(x,-1.49,.671),(.221,.883,.082),t,.074)
    install('Workboat | lagoon blue')


def balcony():
    # A narrow balcony with a curved cast-iron guardrail.
    box(L,(0,-.477,0),(3.911,1.006,.172),I,.067)
    for x in (-1.38,1.38):
        strut(L,(x,.17,-.772),(x,-.794,-.036),.237,.31)
        box(D,(x,-.925,.553),(.094,.11,1.104))
    for z in (.209,1.063):
        box(D,(0,-.938,z),(3.901,.084,.095))
        for x in SIDES:
            box(D,(1.908*x,-.487,z),(.084,.958,.09))
    for i in range(12):
        box(D,((i-5.5)*.338,-.94,.574),(.072,.069,1.017))
    for i in range(11):
        t=place((i-5)*.338,-.944,.638) @ rotation(pi/2)
        poly(G,[(0,-.312),(.181,0),(0,.312),(-.181,0)],.077,t)
    install('Balcony | brass lozenges',[p @ place(12.534,-7.96,5.221,pi/2) for p in PAIR])


def build():
    materials({'limestone':('ashlar',.76,.02,384),'brick':('brick',.85,.016,384),
               'wood':('wood',.64,.02,256),'iron':('metal',.303,.77,192),
               'weed':('stone',.85,.02,208),'canal':('water',.139,.16,256)},
              {L:('limestone','EBDDBD',3.77),B:('brick','BC6641',3.25),
               W:('wood','8F5938',2.51),D:('iron','464845',1.78),
               M:('weed','686638',1.271),P:('canal','26655B',4.11),
               C:('weed','FF9F3A',1.39,2.76,.18),G:('iron','D1AA70',2.54,.075,.268),
               A:('brick','A23823',3.218,.015,.60),S:('weed','246A64',2.4,.016,.58),
               F:('canal','253E47',2.31,.067,.187)})
    canal()
    gate()
    bridge()
    striped_posts()
    lanterns()
    lockhouse()
    storehouse()
    landing()
    balcony()


if __name__ == "__main__":
    build()
