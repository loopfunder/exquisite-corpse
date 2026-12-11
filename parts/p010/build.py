"""Alpine Cableway Machinery Hall  /  ~loopfunder-team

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


# Two counter-running cars share a transfer hall. Each line has its own
# cast wheel, outboard bearings, tension cable, grip and dispatch box.
D='Cast graphite'
R='Vermilion enamel'
G='Mountain green'
L='Ivory paint'
B='Nickel'
A='Foundation'
W='Larch'
M='Station glass'
YEL='Signal yellow'
C='Incandescent'
PAIR=[I,place(angle=pi)]
SIDES=(-1,1)
AXIS=place(6.37,0,5.92,-pi/2) @ rotation(pi/2)
RADIUS=4.418


def platform():
    box(A,(0,0,.274),(26.908,28.934,.548),I,.77)
    box(G,(0,0,.543),(26.647,28.84,.156),I,.729)
    box(A,(0,0,.684),(26.301,28.796,.228),I,.661)
    install('Mountain transfer | plinth')
    # Timber dispatch apron flanked by a yellow band and a ribbed channel.
    for i in range(36):
        y=-14.196+.4*i
        box(W,(0,y,.817),(4.882,.388,.136))
        box(D,(2.596,y,.839),(.391,.268,.146))
        box(D,(-2.596,y,.839),(.391,.268,.146))
    for s in SIDES:
        box(YEL,(s*2.282,-7.213,.887),(.113,14.319,.016))
        box(B,(s*2.752,-7.208,.891),(.067,14.331,.094))
    # Grooved track for lifting the haul-line rollers out of the pits.
    for x in (5.614,7.134):
        box(D,(x,0,.94),(.296,28.52,.324),I,.061)
        box(B,(x,0,1.124),(.187,28.48,.056))
    for i in range(20):
        box(W,(6.371,-13.49+i*1.42,.832),(2.34,.34,.178))
    install('Tracks | apron and ties',PAIR)


def tower():
    a=place(8.88,0,.794)
    box(A,(0,0,.428),(3.694,7.61,.886),a,.323)
    box(G,(0,0,.96),(3.445,7.518,.249),a,.233)
    for s in SIDES:
        strut(G,(.763,s*3.25,1),(.763,0,5.47),.635,.826,a,.071)
        strut(G,(-.92,s*3.25,1),(-.92,0,5.47),.635,.826,a,.071)
        for x in (-.92,.763):
            box(D,(x,s*3.23,1.18),(.993,.94,.33),a,.066)
            for z,y in ((2.08,2.52),(3.26,1.635),(4.428,.798)):
                if s>0: box(G,(x,0,z),(.567,2*y,.187),a)
    # Turned bearing shoulders extend past the trusses. Separate oiler.
    lathe(D,[(.846,-4.762),(.925,-4.52),(.874,-1.31),(.564,-.75),(.552,.37)],AXIS,28)
    for x in (-4.47,-3.285,-1.60):
        lathe(G,[(1.113,x-.23),(1.25,x-.186),(1.25,x+.186),(1.121,x+.23)],AXIS,28)
    lathe(B,[(.206,5.47),(.241,5.95),(.24,6.799),(.433,6.816),(.237,7.29)],a,12)
    install('Bearing stand | feet and axle',PAIR)


def wheel():
    # Flared double lip with a deep relieved centre for the passing rope.
    lathe(D,[(4.527,-.45),(4.56,-.38),(4.538,-.164),(4.303,-.08),(4.303,.08),
             (4.54,.196),(4.539,.37),(4.47,.451),(4.031,.452),(4.032,-.451)],AXIS,64,True)
    ring(R,4.257,.389,.087,AXIS @ place(z=.47),64)
    ring(L,4.198,.069,.026,AXIS @ place(z=.515),64)
    ring(R,3.062,.172,.29,AXIS,52)
    lathe(R,[(1.046,-.553),(1.286,-.24),(1.287,.236),(1.047,.539),(.91,.61)],AXIS,40)
    lathe(D,[(.92,.441),(.865,.67),(.806,.71),(.792,.794),(.65,.905)],AXIS,32)
    lathe(B,[(.421,.85),(.422,.965),(.312,1.081)],AXIS,16)
    rod(R,(0,0,1.019),(0,0,1.11),.219,6,AXIS,False)
    install('Bullwheel | graphite rim',PAIR)
    poly(R,[(.89,-.45),(1.546,-.243),(3.69,-.142),(4.191,-.283),
            (4.191,.321),(3.507,.163),(1.448,.264),(.906,.417)],.427)
    strut(B,(1.308,.007,.222),(4.154,.006,.222),.077,.061)
    for r,z,radius in ((1.033,.444,.098),(4.33,.492,.08),(3.06,.205,.066)):
        rod(D,(r,0,z-.144),(r,0,z+.076),radius,6,I,False)
    install('Bullwheel | web spokes',[p @ AXIS @ place(angle=k*tau/12+.117) for p in PAIR for k in range(12)])


def braid():
    # Lay three strands about a travelling normal. Cable moves straight in,
    # wraps 180 degrees along the rim and returns under the platform edge.
    arc=RADIUS*pi
    run=13.93
    path=[]
    for i in range(193):
        u=(2*run+arc)*i/192-run
        angle=pi*.5+max(0,min(pi,u/RADIUS))
        ex=Vector((cos(angle),sin(angle),0))
        pt=RADIUS*ex+Vector((max(0,-u,u-arc),0,0))
        path.append((u,pt,ex))
    for strand in range(3):
        pts,fs=[],[]
        for i,(u,pt,ex) in enumerate(path):
            a=strand*tau/3+u*4.69
            origin=pt+.074*(cos(a)*ex+sin(a)*Z)
            for j in range(5):
                t=j*tau/5
                pts.append(origin+.08*(cos(t)*ex+sin(t)*Z))
                if i:
                    k,l=5*i+j,5*i+(j+1)%5
                    fs.append((k-5,k,l,l-5))
        fs += [tuple(range(5)),tuple(reversed(range(len(pts)-5,len(pts))))]
        solid(B if strand else D,pts,fs,AXIS,range(len(fs)-2))
    install('Running gear | three-strand wire',PAIR)


def handling():
    # Wheels guiding haul cable onto its centre line.
    for z,sgn in ((9.753,1),(2.066,-1)):
        a=place(6.37,-12.677,z,-pi/2) @ rotation(pi/2)
        rod(D,(0,0,-.563),(0,0,.466),.204,10,a)
        rod(R,(0,0,-.266),(0,0,.265),.454,18,a)
        ring(B,.433,.061,.269,a @ place(z=.18),18)
        for s in SIDES:
            rod(B,(0,0,s*.417),(0,0,s*.606),.103,6,a,False)
            strut(G,(-.48,-sgn*1.663,s*.372),(0,0,s*.372),.146,.237,a)
    box(G,(6.37,-12.197,1.299),(1.151,.388,.712),I,.096)
    box(G,(6.994,-12.197,9.562),(.356,.314,3.655),I,.102)
    box(G,(6.491,-12.197,8.161),(1.435,.317,.349),I,.058)
    install('Running gear | return rollers',PAIR)


def cabin():
    # Chamfered plan and a curved return below the sills. The body is
    # narrower than the running gear so the outbound car clears the rail.
    t=place(4.463,-8.921,1.763)
    box(D,(0,0,.184),(2.839,3.984,.343),t,.31)
    box(R,(0,0,.718),(2.999,4.218,1.01),t,.357)
    box(L,(0,0,1.241),(3.107,4.334,.224),t,.387)
    box(M,(0,0,2.201),(2.989,4.208,1.796),t,.346)
    box(L,(0,0,3.17),(3.069,4.289,.278),t,.378)
    box(R,(0,0,3.418),(3.231,4.422,.235),t,.453)
    box(R,(0,0,3.588),(2.861,4.027,.17),t,.352)
    for s in SIDES:
        for x in (-1.15,0,1.15):
            box(L,(x,2.086*s,2.194),(.111,.109,1.794),t)
        for y in (-1.744,-.63,.63,1.744):
            box(R,(1.478*s,y,2.16),(.135,.106,1.86),t)
        # Brushed aluminium sliding frames and emblem on the end panel.
        for x in (-.93,.93):
            rod(D,(x,2.019*s,.839),(x,2.148*s,.839),.174,16,t)
            rod(C,(x,2.105*s,.839),(x,2.177*s,.839),.118,16,t)
        f=t @ place(0,2.106*s,.727) @ rotation(pi/2)
        poly(L,[(-.616,-.244),(-.122,.35),(.09,.083),(.272,.262),(.578,-.244)],.029,f)
        box(D,(1.494*s,0,.718),(.027,.046,1.006),t)
        box(B,(1.545*s,0,1.704),(.095,3.573,.076),t)
        for y in (-1.73,.64,1.73,-.64):
            box(B,(1.537*s,y,1.708),(.115,.109,.106),t)
        for j in range(3):
            box(D,(1.503*s,1.223,.536+j*.098),(.02,.687,.04),t)
        box(YEL,(0,1.429*s,3.697),(1.893,.211,.22),t,.096)
    # Yoke forged off-centre to meet the guide rail.
    box(D,(0,0,3.796),(.65,3.154,.282),t,.073)
    for y in (-1.354,1.354):
        strut(D,(0,y,3.711),(0,0,4.973),.257,.269,t)
    for y in (-.157,.157):
        strut(D,(0,y,4.69),(.229,y,7.23),.307,.143,t)
        strut(D,(.214,y,7.106),(1.932,y,8.59),.325,.151,t)
    box(YEL,(1.907,0,8.56),(.58,1.604,.461),t,.121)
    for y in (-.72,-.41,.41,.72):
        rod(D,(1.907,y-.067,8.57),(1.907,y+.067,8.57),.375,14,t)
    for x,z in ((0,4.885),(.243,7.14),(1.902,8.582)):
        rod(B,(x,-.293,z),(x,.293,z),.177,10,t)
    install('Cars | articulated grips',PAIR)


def box_office():
    # Slatted timber booth, setback mullions and a projecting eave.
    t=place(10.21,-8.863,.772,pi/2)
    box(A,(0,0,.227),(6.136,4.552,.474),t,.132)
    box(W,(0,0,1.402),(5.902,4.032,2.13),t,.144)
    box(M,(0,0,3.09),(5.783,3.988,1.722),t,.138)
    for s in SIDES:
        for i in range(19):
            x=(i-9)*.301
            box(W,(x,s*2.012,1.376),(.278,.143,1.829),t)
        for i in range(7):
            x=(i-3)*.956
            box(L,(x,2*s,3.191),(.106,.173,1.879),t)
        for i in range(1,4):
            box(L,(2.888*s,i-2,3.222),(.147,.118,1.871),t)
        box(B,(0,2.086*s,3.679),(5.836,.105,.058),t)
        box(W,(2.89*s,0,3.659),(.144,4.086,.094),t)
        for y in (-2,2):
            box(W,(2.886*s,y,2.376),(.213,.201,3.871),t,.042)
        for x in (-2.355,0,2.355):
            strut(W,(x,1.976*s,3.737),(x,2.627*s,4.347),.119,.111,t)
    box(W,(0,0,2.276),(6.182,4.469,.193),t,.095)
    box(W,(0,0,4.09),(6.106,4.278,.441),t,.101)
    box(G,(0,0,4.396),(6.747,5.473,.252),t,.159)
    box(R,(0,0,4.535),(6.578,5.358,.096),t)
    # The dispatch console faces the car. Two toggles and a lozenge of light.
    box(G,(0,2.476,.958),(1.75,.625,1.513),t,.092)
    p=t @ place(0,2.479,1.706) @ rotation(-.309)
    box(D,(0,0,0),(1.808,.74,.188),p,.052)
    for i in range(7):
        x=.084+.104*i
        rod(C if i<5 else R,(x,-.152,.081),(x,-.152,.145),.039,8,p)
    for x in (-.624,-.316):
        rod(B,(x,0,.051),(x,.12,.415),.045,8,p)
        rod(R,(x,.108,.387),(x,.143,.51),.087,8,p)
    box(C,(0,2.433,4.226),(3.488,.136,.135),t)
    install('Signal boxes | larch and monitor',PAIR)


def gantries():
    # One riveted lattice truss spans both tracks.
    for s in SIDES:
        x=11.986*s
        box(A,(x,0,1.317),(1.809,1.936,1.44),I,.191)
        box(D,(x,0,2.124),(1.615,1.669,.329),I,.063)
        box(G,(x,0,6.912),(.245,.815,9.596))
        for y in (-.407,.407):
            box(G,(x,y,6.938),(.812,.168,9.696))
            strut(G,(x,y,7.954),(8.814*s,y,11.394),.391,.187)
        box(G,(x,0,11.75),(1.473,1.28,.891),I,.124)
        strut(G,(x,0,11.78),(0,0,16.85),.574,.706)
        strut(R,(x*1.027,0,12.108),(0,0,17.321),.178,.788)
        for i in range(1,6):
            k=1.997*i
            strut(G,(k*s,0,11.37),(k*s,0,16.9-.426*k),.193,.233)
        for i in range(6):
            x=1.997*i
            strut(D,(x*s,0,11.38),((x+1.997)*s,0,16.881-.423*(x+1.997)),.158,.219)
    box(G,(0,0,11.355),(25.63,.558,.366))
    for z in (11.179,11.557):
        box(G,(0,0,z),(25.773,.783,.116))
    for i in range(-6,7):
        x=i*1.996
        box(D,(x,0,11.583),(.528,.825,.852))
        for z in (11.389,11.859):
            rod(B,(x,-.459,z),(x,.466,z),.086,6,I,False)
    box(G,(0,0,14.401),(.307,.437,5.671))
    install('Gantry | lattice and gussets',[place(y=k) for k in (-12.439,-4.13,4.13,12.439)])
    # Long roof runs leave a clear strip of sky over the platform.
    for x in (2.96,6.976,11.93):
        box(G,(x,0,16.896-x*.423),(.277,27.988,.476))
    box(D,(11.995,0,11.344),(.644,27.201,.501))
    for i in range(3):
        y=-12.47+i*8.312
        strut(G,(11.977,y,5.988),(11.977,y+8.324,11.391),.225,.153)
        strut(G,(11.952,y,11.368),(11.952,y+8.324,5.983),.244,.163)
    t=place(8.195,0,13.986) @ rotation(.399,'Y')
    box(G,(0,0,0),(10.253,28.243,.199),t)
    for i in range(31):
        box(D,(0,(i-15)*.936,.091),(10.306,.079,.136),t)
    for y in (-14.123,14.123):
        box(R,(0,y,.077),(10.479,.207,.359),t)
    install('Roof | standing seams and ridge light',PAIR)


def wayfinding():
    # Leave the communal portal clock unobstructed. A double-sided enamel
    # pictogram is readable across the room, even in the low detail viewer.
    t=place(0,-12.476,10.086) @ rotation(pi/2)
    for x in (-1.766,1.766):
        box(D,(x,-12.472,10.966),(.116,.195,1.269))
    box(YEL,(0,0,0),(5.216,1.465,.276),t,.196)
    box(D,(0,0,0),(5.018,1.292,.311),t,.154)
    for s in SIDES:
        f=t @ place(z=.164*s)
        for x in (-1.092,1.092):
            box(B,(x,0,0),(.036,1.054,.041),f)
        for v in (-1,1):
            f1=f @ place(v*1.739,0,0,pi if v==-1 else 0)
            poly(C,[(-.368,-.076),(.052,-.076),(.052,-.266),(.443,0),
                    (.052,.266),(.052,.076),(-.368,.076)],.044,f1)
        strut(L,(-.762,.257,0),(.762,.528,0),.057,.06,f)
        strut(L,(0,.366,0),(0,.125,0),.077,.064,f)
        box(L,(0,-.146,0),(.737,.626,.061),f,.088)
        for x in (-.151,.151):
            box(M,(x,-.052,.038*s),(.262,.232,.041),f)
        box(R,(0,-.323,.036*s),(.679,.165,.041),f)
    install('Dispatch | cable car sign',PAIR)
    # Conical shades and porcelain bulbs along the platform.
    rod(D,(0,0,9.457),(0,0,11.375),.058,8)
    lathe(G,[(.594,9.316),(.592,9.436),(.174,9.802),(.157,10.117)],I,16)
    lathe(C,[(.121,9.004),(.239,9.129),(.248,9.352)],I,12)
    install('Lighting | platform pendants',[place(3.114*s,y) for s in SIDES for y in (-12.412,-4.13,4.13,12.412)])



def guards():
    # Low stanchions keep passengers away from the open rim. Each sling
    # hangs between two turned collars and ends well outside the camera rail.
    ps=[place(3.526,-5.48+i*1.826,.785) for i in range(7)]
    lathe(D,[(.251,-.05),(.237,.101),(.121,.168),(.088,1.181),
             (.149,1.248),(.14,1.348),(.077,1.41)],I,10)
    rod(R,(0,0,.275),(0,0,.917),.134,10)
    rod(L,(0,0,.712),(0,0,.889),.139,10)
    lathe(B,[(.094,1.387),(.13,1.439),(.112,1.505),(.046,1.554)],I,10)
    install('Platform guards | marker posts',[p @ q for p in PAIR for q in ps])
    for h in (.734,1.27):
        path=[]
        for i in range(11):
            f=i/10
            path.append((f*1.826,h-.184*4*f*(1-f)))
        rib(B if h>1 else D,path,.038,place(angle=pi/2),6)
    install('Platform guards | braided swags',[p @ q for p in PAIR for q in ps[:-1]])
    # Ribbed nosing strips and light wells in the timber approach.
    for y in (-1.854,-.758,.758,1.854):
        box(B,(y,0,.891),(.033,.064,.021))
    box(D,(2.054,0,.876),(.185,.361,.058),I,.023)
    box(C,(2.054,0,.901),(.118,.262,.023))
    install('Platform | step lights',[p @ place(y=-13.22+2.4*i) for p in PAIR for i in range(12)])


def gables():
    # A deep folded canopy high on the eaves gives the handling crew
    # shelter. The louvres admit light even with the roller doors shut.
    t=place(8.421,0,14.26)
    for y in (-11.67,-6.1,0,6.1,11.67):
        box(G,(1.939,y,-.23),(.279,.26,2.821),t)
        strut(G,(-1.952,y,1.046),(1.986,y,.94),.214,.265,t)
        strut(D,(.103,y,.942),(1.937,y,-.377),.119,.116,t)
    for i in range(5):
        z=.7-.303*i
        box(L,(0,0,0),(.359,23.592,.096),t @ place(2.117,0,z) @ rotation(.44,'Y'))
    box(G,(.098,0,1.142),(4.996,24.215,.235),t)
    box(R,(2.545,0,1.147),(.214,24.322,.291),t,.041)
    for i in range(19):
        box(B,(.153,(i-9)*1.334,1.265),(4.981,.047,.071),t)
    for y in (-11.966,11.966):
        poly(W,[(-1.871,.268),(2.058,-1.424),(2.058,1.111),(-1.871,1.111)],.224,t @ place(y=y) @ rotation(pi/2))
    # Timber windbreak on the return bay, with a diagonal fastener rail.
    for i in range(23):
        y=4.738+.315*i
        box(W,(11.648,y,2.437),(.219,.301,3.46+.21*hash2(i,8)))
    for z in (1.318,3.819):
        box(G,(11.763,8.276,z),(.251,8.405,.226))
        box(G,(11.523,8.276,z),(.203,8.257,.227))
    for i in range(2):
        y=4.293+4.026*i
        strut(G,(11.849,y,1.324),(11.849,y+4.122,3.829),.231,.201)
        strut(G,(11.483,y,3.828),(11.483,y+4.123,1.307),.221,.21)
    # A pair of low lanterns under the eaves.
    for s in SIDES:
        p=place(10.919,12.427*s,6.793)
        strut(G,(0,0,0),(.947,0,0),.152,.181,p)
        lathe(G,[(.381,-.233),(.23,-.054),(.142,.15)],p,10)
        lathe(C,[(.159,-.727),(.253,-.634),(.252,-.184)],p,10)
        lathe(G,[(.171,-.815),(.309,-.68),(.303,-.593)],p,10)
    install('Windbreaks | ventilated roof bays',PAIR)


def waymarks():
    # Relief cast into both bridge ends. The stepped mountain motif is
    # repeated at pocket scale on the enamel panel of each car.
    for s in SIDES:
        t=place(3.362*s,-12.795,12.486) @ rotation(pi/2)
        box(D,(0,0,0),(3.994,1.687,.208),t,.134)
        box(R,(0,0,.099),(3.822,1.553,.07),t,.126)
        poly(L,[(-1.602,-.487),(-.264,.651),(.058,.177),(.537,.42),(1.54,-.487)],.078,t @ place(z=.147))
        poly(R,[(-1.476,-.492),(-.592,.062),(-.31,-.223),(.162,-.087),(.65,-.493)],.042,t @ place(z=.192))
        for y in (-.629,.628):
            for x in (-1.787,1.787):
                rod(B,(x,y,.105),(x,y,.172),.056,6,t,False)
    install('Roof truss | mountain lozenges',PAIR)


def build():
    materials({'iron':('metal',.41,.69,224),'red':('ceramic',.267,.328,192),
               'green':('metal',.47,.366,224),'wood':('wood',.731,.012,256),
               'metal':('titanium',.227,.836,192),'stone':('paving',.786,.012,320)},
              {D:('iron','414649',1.47),R:('red','DE3B23',2.281),
               G:('green','42736B',2.227),W:('wood','B27B45',1.995),
               B:('metal','BECDD1',1.377),A:('stone','9C9A88',4.195),
               L:('red','F4EAD1',1.458,.029,.362),M:('red','1C3E51',1.235,.071,.108),
               C:('red','FFB644',1.085,3.12,.121),YEL:('red','FFB718',1.554,.032,.468)})
    platform()
    tower()
    wheel()
    braid()
    handling()
    cabin()
    box_office()
    gantries()
    wayfinding()
    guards()
    gables()
    waymarks()


if __name__ == "__main__":
    build()
