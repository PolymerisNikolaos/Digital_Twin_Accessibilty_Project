# Build campus digital twin (draft) from scene.json
# Usage in Blender: set DATA path then run. Works in background bpy too.
import bpy, bmesh, json, math, os, sys

DATA = os.environ.get("CAMPUS_JSON") or (os.path.join(os.path.dirname(bpy.data.filepath), "scene.json") if bpy.data.filepath else "scene.json")
if "DATA_OVERRIDE" in globals():
    DATA = DATA_OVERRIDE
D = json.load(open(DATA, encoding="utf-8"))

FLOOR = 3.5          # floor-to-floor (assumption, fix from scan)
SLAB = 0.25
HALL_Z = 0.0        # K classrooms are on the same level (the -2.50 was a dimension)
SILL, HEAD = 0.9, 2.9

# ---------- scene reset ----------
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
for c in list(bpy.data.collections):
    bpy.data.collections.remove(c)
for blk in (bpy.data.meshes, bpy.data.curves, bpy.data.materials):
    for b in list(blk):
        if b.users == 0:
            blk.remove(b)
sc = bpy.context.scene
sc.unit_settings.system = 'METRIC'
sc.unit_settings.scale_length = 1.0

def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or sc.collection).children.link(c)
    return c

# ---------- materials ----------
def mat_basic(name, rgb, rough=0.8, alpha=1.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
        try: m.surface_render_method = 'BLENDED'
        except Exception: pass
    m.diffuse_color = (*rgb, alpha)
    return m

def mat_cobble():
    m = bpy.data.materials.new("Petrostroto_Cobblestone"); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links
    b = N.get("Principled BSDF")
    uv = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (7, 7, 7)   # ~14 cm stones (UV = metres)
    L.new(uv.outputs["UV"], mp.inputs["Vector"])
    vor = N.new("ShaderNodeTexVoronoi"); vor.feature = 'DISTANCE_TO_EDGE'
    vor.inputs["Randomness"].default_value = 0.85
    L.new(mp.outputs["Vector"], vor.inputs["Vector"])
    vorc = N.new("ShaderNodeTexVoronoi"); vorc.inputs["Randomness"].default_value = 0.85
    L.new(mp.outputs["Vector"], vorc.inputs["Vector"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.33, 0.31, 0.28, 1)
    ramp.color_ramp.elements[1].color = (0.62, 0.58, 0.52, 1)
    L.new(vorc.outputs["Color"], ramp.inputs["Fac"])
    gap = N.new("ShaderNodeMapRange")
    gap.inputs["From Min"].default_value = 0.0; gap.inputs["From Max"].default_value = 0.08
    L.new(vor.outputs["Distance"], gap.inputs["Value"])
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'
    mix.inputs["B"].default_value = (0.18, 0.17, 0.15, 1)
    L.new(gap.outputs["Result"], mix.inputs["Factor"])
    L.new(ramp.outputs["Color"], mix.inputs["A"])
    # swap so gaps are dark: factor 0 -> B? Mix: factor=0 gives A. We want gap(0)=dark -> invert
    inv = N.new("ShaderNodeMath"); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0
    L.new(gap.outputs["Result"], inv.inputs[1])
    nt.links.remove(mix.inputs["Factor"].links[0]); L.new(inv.outputs[0], mix.inputs["Factor"])
    L.new(mix.outputs["Result"], b.inputs["Base Color"])
    noise = N.new("ShaderNodeTexNoise"); noise.inputs["Scale"].default_value = 40
    L.new(mp.outputs["Vector"], noise.inputs["Vector"])
    add = N.new("ShaderNodeMath"); add.operation = 'MULTIPLY_ADD'
    add.inputs[1].default_value = 0.15
    L.new(noise.outputs["Fac"], add.inputs[0]); L.new(gap.outputs["Result"], add.inputs[2])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.9; bump.inputs["Distance"].default_value = 0.03
    L.new(add.outputs[0], bump.inputs["Height"])
    L.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.92
    m.diffuse_color = (0.5, 0.47, 0.42, 1)
    return m

def mat_asphalt():
    m = bpy.data.materials.new("Asfaltos_Asphalt"); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links; b = N.get("Principled BSDF")
    uv = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 60; nz.inputs["Detail"].default_value = 8
    L.new(uv.outputs["UV"], nz.inputs["Vector"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.17, 0.17, 0.17, 1); ramp.color_ramp.elements[1].color = (0.32, 0.32, 0.31, 1)
    L.new(nz.outputs["Fac"], ramp.inputs["Fac"]); L.new(ramp.outputs["Color"], b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.3
    L.new(nz.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.85
    m.diffuse_color = (0.25, 0.25, 0.25, 1)
    return m

def mat_flag():
    m = bpy.data.materials.new("Plakostroto_Flagstone"); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links; b = N.get("Principled BSDF")
    uv = N.new("ShaderNodeTexCoord"); mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (2.6, 2.6, 2.6)
    L.new(uv.outputs["UV"], mp.inputs["Vector"])
    ve = N.new("ShaderNodeTexVoronoi"); ve.feature = 'DISTANCE_TO_EDGE'; L.new(mp.outputs["Vector"], ve.inputs["Vector"])
    vc = N.new("ShaderNodeTexVoronoi"); L.new(mp.outputs["Vector"], vc.inputs["Vector"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.55, 0.53, 0.50, 1); ramp.color_ramp.elements[1].color = (0.80, 0.77, 0.70, 1)
    L.new(vc.outputs["Color"], ramp.inputs["Fac"])
    gap = N.new("ShaderNodeMapRange"); gap.inputs["From Min"].default_value = 0.0; gap.inputs["From Max"].default_value = 0.035
    L.new(ve.outputs["Distance"], gap.inputs["Value"])
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.inputs["A"].default_value = (0.32, 0.31, 0.29, 1)
    L.new(gap.outputs["Result"], mix.inputs["Factor"]); L.new(ramp.outputs["Color"], mix.inputs["B"])
    L.new(mix.outputs["Result"], b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.6; bump.inputs["Distance"].default_value = 0.01
    L.new(gap.outputs["Result"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.9; m.diffuse_color = (0.68, 0.66, 0.6, 1); return m

def mat_parking():
    m = bpy.data.materials.new("Parking_Xaliki_Grammes"); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links; b = N.get("Principled BSDF")
    uv = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(uv.outputs["UV"], sep.inputs["Vector"])
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 90; nz.inputs["Detail"].default_value = 10
    L.new(uv.outputs["UV"], nz.inputs["Vector"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.38, 0.36, 0.33, 1); ramp.color_ramp.elements[1].color = (0.62, 0.59, 0.54, 1)
    L.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    def math(op, a=None, b_=None):
        n = N.new("ShaderNodeMath"); n.operation = op
        if a is not None:
            if isinstance(a, float): n.inputs[0].default_value = a
            else: L.new(a, n.inputs[0])
        if b_ is not None:
            if isinstance(b_, float): n.inputs[1].default_value = b_
            else: L.new(b_, n.inputs[1])
        return n.outputs[0]
    # stall rows: m = |mod(v+8,16)-8| in [3,8]
    mv = math('ABSOLUTE', math('SUBTRACT', math('FLOORED_MODULO', math('ADD', sep.outputs["Y"], 8.0), 16.0), 8.0))
    inrow = math('MULTIPLY', math('GREATER_THAN', mv, 3.0), math('LESS_THAN', mv, 7.9))
    fu = math('FRACT', math('DIVIDE', sep.outputs["X"], 2.5))
    line = math('LESS_THAN', fu, 0.04)
    edge = math('MULTIPLY', math('GREATER_THAN', mv, 2.95), math('LESS_THAN', mv, 3.07))
    paint = math('MAXIMUM', math('MULTIPLY', line, inrow), edge)
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.inputs["B"].default_value = (0.85, 0.85, 0.82, 1)
    L.new(paint, mix.inputs["Factor"]); L.new(ramp.outputs["Color"], mix.inputs["A"]); L.new(mix.outputs["Result"], b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.4
    L.new(nz.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.95; m.diffuse_color = (0.52, 0.5, 0.46, 1); return m

def mat_brick_tex():
    m = bpy.data.materials.new("Touvlo_Brick"); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links; b = N.get("Principled BSDF")
    geo = N.new("ShaderNodeNewGeometry"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Position"], sep.inputs["Vector"])
    ad = N.new("ShaderNodeMath"); ad.operation = 'ADD'; L.new(sep.outputs["X"], ad.inputs[0]); L.new(sep.outputs["Y"], ad.inputs[1])
    cmb = N.new("ShaderNodeCombineXYZ"); L.new(ad.outputs[0], cmb.inputs["X"]); L.new(sep.outputs["Z"], cmb.inputs["Y"])
    br = N.new("ShaderNodeTexBrick"); br.inputs["Scale"].default_value = 3.4
    br.inputs["Color1"].default_value = (0.50, 0.19, 0.12, 1); br.inputs["Color2"].default_value = (0.60, 0.26, 0.17, 1)
    br.inputs["Mortar"].default_value = (0.72, 0.68, 0.62, 1); br.inputs["Mortar Size"].default_value = 0.012
    L.new(cmb.outputs["Vector"], br.inputs["Vector"]); L.new(br.outputs["Color"], b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.3; L.new(br.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.9; m.diffuse_color = (0.56, 0.24, 0.16, 1); return m

def mat_brick(plaster=False):
    m = bpy.data.materials.new("Lefkos_sovas_me_parathyra" if plaster else "Toixos_Touvlo_me_lefkes_zones"); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links; b = N.get("Principled BSDF")
    geo = N.new("ShaderNodeNewGeometry"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Position"], sep.inputs["Vector"])
    br = N.new("ShaderNodeTexBrick"); br.inputs["Scale"].default_value = 4.0
    br.inputs["Color1"].default_value = (0.55, 0.22, 0.15, 1); br.inputs["Color2"].default_value = (0.62, 0.28, 0.2, 1)
    br.inputs["Mortar"].default_value = (0.7, 0.66, 0.6, 1); br.inputs["Mortar Size"].default_value = 0.01
    ad = N.new("ShaderNodeMath"); ad.operation = 'ADD'; L.new(sep.outputs["X"], ad.inputs[0]); L.new(sep.outputs["Y"], ad.inputs[1])
    cmb = N.new("ShaderNodeCombineXYZ"); L.new(ad.outputs[0], cmb.inputs["X"]); L.new(sep.outputs["Z"], cmb.inputs["Y"])
    L.new(cmb.outputs["Vector"], br.inputs["Vector"])
    fz = N.new("ShaderNodeMath"); fz.operation = 'FLOORED_MODULO'; fz.inputs[1].default_value = 3.5
    L.new(sep.outputs["Z"], fz.inputs[0])
    fd = N.new("ShaderNodeMath"); fd.operation = 'DIVIDE'; fd.inputs[1].default_value = 3.5; L.new(fz.outputs[0], fd.inputs[0])
    WHITE = (0.85, 0.84, 0.8, 1); GLASS = (0.18, 0.24, 0.28, 1)
    rc = N.new("ShaderNodeValToRGB"); rc.color_ramp.interpolation = 'CONSTANT'
    rc.color_ramp.elements[0].position = 0.0; rc.color_ramp.elements[0].color = WHITE
    rc.color_ramp.elements[1].position = 0.6; rc.color_ramp.elements[1].color = GLASS
    e = rc.color_ramp.elements.new(0.86); e.color = WHITE
    L.new(fd.outputs[0], rc.inputs["Fac"])
    rb = N.new("ShaderNodeValToRGB"); rb.color_ramp.interpolation = 'CONSTANT'
    rb.color_ramp.elements[0].position = 0.0; rb.color_ramp.elements[0].color = (0, 0, 0, 1)
    rb.color_ramp.elements[1].position = 0.1; rb.color_ramp.elements[1].color = (1, 1, 1, 1)
    e = rb.color_ramp.elements.new(0.55); e.color = (0, 0, 0, 1)
    L.new(fd.outputs[0], rb.inputs["Fac"])
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'
    L.new(rb.outputs["Color"], mix.inputs["Factor"]); L.new(rc.outputs["Color"], mix.inputs["A"])
    if plaster: mix.inputs["B"].default_value = (0.88, 0.86, 0.8, 1)
    else: L.new(br.outputs["Color"], mix.inputs["B"])
    L.new(mix.outputs["Result"], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = 0.85
    m.diffuse_color = (0.6, 0.3, 0.22, 1); return m

M = {
    "wall": mat_basic("Toixos_Wall", (0.86, 0.84, 0.80)),
    "glass": mat_basic("Tzami_Glass", (0.55, 0.7, 0.8), 0.05, 0.3),
    "slab": mat_basic("Plaka_Slab", (0.62, 0.62, 0.6)),
    "box": mat_basic("Ogkos_Box_placeholder", (0.75, 0.72, 0.68)),
    "brick": mat_brick(),
    "plaster": mat_brick(True), "frame": mat_basic("Skeletos_lefko_mpeton", (0.86, 0.85, 0.81), 0.8), "brick_plain": mat_brick_tex(), "kframe": mat_basic("K_Sovas_rodakini", (0.86, 0.70, 0.58), 0.85), "kspandrel": mat_basic("K_Panel_touvlo", (0.60, 0.24, 0.17), 0.85), "skylight": mat_basic("Fengitis_ftogkos", (0.82, 0.82, 0.8), 0.6), "pyrglass": mat_basic("Pyramida_mple_tzami", (0.12, 0.22, 0.45), 0.08), "city": mat_basic("Poli_ektos_campus", (0.62, 0.62, 0.6), 0.9), "dirt": mat_basic("Monopati_xomatodromos", (0.72, 0.64, 0.5), 0.95), "basket": mat_basic("Gipedo_basket", (0.25, 0.45, 0.55), 0.8), "tennis": mat_basic("Gipedo_tennis", (0.62, 0.3, 0.2), 0.8), "kroof": mat_basic("K_Taratsa_lefki", (0.92, 0.91, 0.88), 0.9), "stairmat": mat_basic("Skala_Mpeton", (0.72, 0.71, 0.68), 0.8),
    "flag": mat_flag(), "parking": mat_parking(),
    "curb": mat_basic("Kraspedo_Curb", (0.7, 0.69, 0.66), 0.85),
    "canopy": mat_basic("Stegastro_Canopy", (0.2, 0.22, 0.24), 0.6),
    "steel": mat_basic("Metallo_Steel", (0.5, 0.5, 0.52), 0.4),
    "tile": mat_basic("Keramidi_Roof_tile", (0.55, 0.22, 0.13), 0.7),
    "grass": mat_basic("Edafos_Ground", (0.36, 0.42, 0.25), 0.95),
    "cobble": mat_cobble(),
    "asphalt": mat_asphalt(),

}

# ---------- geometry helpers ----------
def ring_ok(r):
    return r is not None and len(r) >= 3

def poly_obj(name, outer, holes, z0, z1, mat, col, uv_world=False):
    """Extruded polygon (with holes) from z0 to z1 using a filled 2D curve."""
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '2D'; cu.fill_mode = 'BOTH'
    for r in [outer] + [h for h in holes if ring_ok(h)]:
        sp = cu.splines.new('POLY'); sp.points.add(len(r) - 1)
        for i, (x, y) in enumerate(r):
            sp.points[i].co = (x, y, 0, 1)
        sp.use_cyclic_u = True
    h = z1 - z0
    cu.extrude = h / 2 if h > 0 else 0
    tmp = bpy.data.objects.new(name + "_tmp", cu); col.objects.link(tmp)
    tmp.location.z = z0 + max(h, 0) / 2
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp, do_unlink=True); bpy.data.curves.remove(cu)
    for v in me.vertices:
        v.co.z += z0 + max(h, 0) / 2
    if h <= 1e-6:
        bm_ = bmesh.new(); bm_.from_mesh(me)
        bmesh.ops.delete(bm_, geom=[f for f in bm_.faces if f.normal.z < 0], context='FACES')
        bm_.to_mesh(me); bm_.free()
    ob = bpy.data.objects.new(name, me); col.objects.link(ob)
    me.materials.append(mat)
    if uv_world:
        set_uv_world(me)
    return ob

def set_uv_world(me):
    uvl = me.uv_layers.new(name="UVMap") if not me.uv_layers else me.uv_layers[0]
    for poly in me.polygons:
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uvl.data[li].uv = (co.x, co.y)

def join(objs, name):
    objs = [o for o in objs if o]
    if not objs: return None
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    mats = []
    for o in objs:
        tb = bmesh.new(); tb.from_mesh(o.data)
        mi_map = {}
        for i, mt in enumerate(o.data.materials):
            if mt not in mats: mats.append(mt)
            mi_map[i] = mats.index(mt)
        for f in tb.faces: f.material_index = mi_map.get(f.material_index, 0)
        tmpm = bpy.data.meshes.new("t"); tb.to_mesh(tmpm); tb.free()
        bm.from_mesh(tmpm); bpy.data.meshes.remove(tmpm)
    bm.to_mesh(me); bm.free()
    for mt in mats: me.materials.append(mt)
    col = objs[0].users_collection[0]
    for o in objs:
        d = o.data; bpy.data.objects.remove(o, do_unlink=True); bpy.data.meshes.remove(d)
    ob = bpy.data.objects.new(name, me); col.objects.link(ob)
    return ob

def side_of(pt, a, b):
    return (b[0]-a[0])*(pt[1]-a[1]) - (b[1]-a[1])*(pt[0]-a[0])

def centroid(r):
    return (sum(p[0] for p in r)/len(r), sum(p[1] for p in r)/len(r))

# ---------- K building ----------
cK = coll("Ktirio_K")
A, B = D["K_split"]; low_sign = math.copysign(1, side_of(D["K_lowside"], A, B))
levels = {"GROUND": 0.0, "FIRST": FLOOR, "SECOND": 2*FLOOR}
for fl, z in levels.items():
    c = coll(f"K_{fl}", cK); d = D["K"][fl]
    walls, glass = [], []
    for i, (o, hs) in enumerate(d["walls"]):
        z0 = z
        if fl == "GROUND" and math.copysign(1, side_of(centroid(o), A, B)) == low_sign:
            z0 = HALL_Z
        walls.append(poly_obj(f"w{i}", o, hs, z0, z + FLOOR - (0.06 if fl == "SECOND" else 0), M["wall"], c))
    for i, (o, hs) in enumerate(d["windows"]):
        z0 = z
        if fl == "GROUND" and math.copysign(1, side_of(centroid(o), A, B)) == low_sign:
            z0 = HALL_Z
        walls.append(poly_obj(f"s{i}", o, hs, z0, z + SILL, M["wall"], c))
        walls.append(poly_obj(f"h{i}", o, hs, z + HEAD, z + FLOOR, M["wall"], c))
        glass.append(poly_obj(f"g{i}", o, hs, z + SILL, z + HEAD, M["glass"], c))
    join(walls, f"K_{fl}_Toixoi")
    join(glass, f"K_{fl}_Tzamia")
    # slab
    s = poly_obj(f"K_{fl}_Plaka", d["foot"], [], z - SLAB, z, M["slab"], c)
    if fl == "GROUND":
        # split: lower-block slab goes down to hall level
        me = s.data; bm = bmesh.new(); bm.from_mesh(me)
        nrm = (B[1]-A[1], -(B[0]-A[0]), 0)  # normal of split line
        L = math.hypot(nrm[0], nrm[1]); nrm = (nrm[0]/L, nrm[1]/L, 0)
        # orient normal towards low side
        if math.copysign(1, side_of((A[0]+nrm[0], A[1]+nrm[1]), A, B)) != low_sign:
            nrm = (-nrm[0], -nrm[1], 0)
        bm2 = bm.copy()
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:]+bm.edges[:]+bm.faces[:], plane_co=(A[0], A[1], 0), plane_no=nrm, clear_outer=True)
        bmesh.ops.bisect_plane(bm2, geom=bm2.verts[:]+bm2.edges[:]+bm2.faces[:], plane_co=(A[0], A[1], 0), plane_no=nrm, clear_inner=True)
        bmesh.ops.holes_fill(bm, edges=bm.edges[:]); bmesh.ops.holes_fill(bm2, edges=bm2.edges[:])
        bm.to_mesh(me); bm.free()
        me2 = bpy.data.meshes.new("K_GROUND_Plaka_Amfitheatra"); bm2.to_mesh(me2); bm2.free()
        for v in me2.vertices: v.co.z += HALL_Z
        me2.materials.append(M["slab"])
        o2 = bpy.data.objects.new("K_GROUND_Plaka_Aithouses_-2.50", me2); c.objects.link(o2)
roofc = coll("K_Stegi", cK)
kr_o, kr_h = D["K_roof"]
poly_obj("K_Taratsa", kr_o, kr_h, 3*FLOOR - 0.05, 3*FLOOR + 0.25, M["kroof"], roofc)
pbm = bmesh.new()
for i in range(len(kr_o)):
    a_ = __import__("mathutils").Vector(kr_o[i]); b_ = __import__("mathutils").Vector(kr_o[(i + 1) % len(kr_o)])
    t_ = (b_ - a_)
    if t_.length < 0.05: continue
    t_.normalize(); n_ = __import__("mathutils").Vector((-t_.y, t_.x)) * 0.25
    p = [a_, b_, b_ + n_, a_ + n_]
    vs = [pbm.verts.new((q.x, q.y, 3*FLOOR + 0.25)) for q in p] + [pbm.verts.new((q.x, q.y, 3*FLOOR + 0.9)) for q in p]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]: pbm.faces.new([vs[k] for k in f])
me = bpy.data.meshes.new("K_Stithaio"); pbm.to_mesh(me); pbm.free(); me.materials.append(M["kframe"])
roofc.objects.link(bpy.data.objects.new("K_Stithaio_parapet", me))
poly_obj("K_Stegastro_eisodou", D["K_canopy"], [], 3.1, 3.4, M["kframe"], roofc)
cp = D["K_canopy"]
for q in (cp[2], cp[3]):
    poly_obj("K_kolona", [[q[0]-.15,q[1]-.15],[q[0]+.15,q[1]-.15],[q[0]+.15,q[1]+.15],[q[0]-.15,q[1]+.15]], [], 0, 3.1, M["frame"], roofc)

# ---------- Central complex (wings traced from satellite + photos) ----------
import mathutils as mu
C5 = D["central"]; E1, E2 = C5["eave1"], C5["eave2"]
cC = coll("Kentriko_Synkrotima")
cCi = coll("Kentriko_Tmima_B_esoteriko", cC)
for fl, z, hgt in (("C0", 0.0, E1), ("C1", E1, E2 - E1)):
    ws = [poly_obj(f"w{i}", o, hs, z, z + hgt, M["wall"], cCi) for i, (o, hs) in enumerate(D["C"][fl]["walls"])]
    join(ws, f"Kentriko_{fl}_Esoterikoi_toixoi")
for k, (o, hs) in enumerate(C5["floor1"]): poly_obj(f"Kentriko_Patoma_isogeiou_{k}", o, hs, -0.15, 0.05, M["slab"], cC)
for k, (o, hs) in enumerate(C5["floor2"]): poly_obj(f"Kentriko_Patoma_orofou_{k}", o, hs, E1 - 0.3, E1, M["slab"], cC)
for k, (o, hs) in enumerate(C5["floor1"]): poly_obj(f"Kentriko_Tavani_{k}", o, hs, E1 - 0.05, E1 + 0.0, M["slab"], cC) if False else None
WHITE = M["frame"]; BR = M["brick_plain"]; GL = M["glass"]
def quadbox(bm, a, b, n, d0, d1, z0, z1):
    # box between points a,b (2D) offset along normal n from d0 to d1, z0..z1
    p = [a + n * d0, b + n * d0, b + n * d1, a + n * d1]
    vs = [bm.verts.new((q.x, q.y, z0)) for q in p] + [bm.verts.new((q.x, q.y, z1)) for q in p]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]:
        bm.faces.new([vs[i] for i in f])
T = 0.3; BAY = 4.0
def build_facade(SEGS, style, prefix, col):
    fb = {"brick": bmesh.new(), "white": bmesh.new(), "glass": bmesh.new(), "door": bmesh.new()}
    for sg in SEGS:
        a = mu.Vector(sg["a"]); b = mu.Vector(sg["b"]); t = (b - a); Ln = t.length
        if Ln < 0.05: continue
        t.normalize(); n = mu.Vector((-t.y, t.x))
        z0, z1, si, he = sg["z0"], sg["z1"], sg["sill"], sg["head"]
        zb = z0 - 0.7 if z0 == 0 else z0
        if sg["kind"] == "door":
            quadbox(fb["white" if style == "K" else "brick"], a, b, n, 0, T, 2.9 + z0, z1)
            quadbox(fb["white"], a, b, n, -0.06, 0.02, 2.7 + z0, 2.9 + z0)
            quadbox(fb["door"], a + t * 0.05, b - t * 0.05, n, 0.12, 0.17, z0, 2.7 + z0)
            quadbox(fb["white"], a, b, n, 0, T, z0 - 0.7, z0 - 0.05)
            if style == "central":
                quadbox(fb["white"], a, b, n, -1.2, 0.0, z0 - 0.05, z0 + 0.15)
            continue
        if style == "central":
            quadbox(fb["brick"], a, b, n, 0, T, zb, si)
            quadbox(fb["brick"], a, b, n, 0, T, he, z1)
            quadbox(fb["white"], a, b, n, -0.06, 0.02, zb, z0 + 0.35)
            quadbox(fb["white"], a, b, n, -0.1, 0.02, z1 - 0.5, z1)
        else:   # K: red brick spandrel under windows, peach band above, peach frame
            quadbox(fb["brick"], a, b, n, 0, T, zb, si)
            quadbox(fb["white"], a, b, n, -0.05, T, he, z1)
        quadbox(fb["glass"], a, b, n, 0.1, 0.14, si, he)
        quadbox(fb["white"], a, b, n, -0.04, 0.12, si - 0.08, si)
        bay = BAY if style == "central" else 3.6
        nb = max(1, round(Ln / bay))
        for k in range(nb + 1):
            c = a + t * (Ln * k / nb)
            quadbox(fb["white"], c - t * 0.18, c + t * 0.18, n, -0.12, 0.2, zb, z1)
        for k in range(nb):
            c = a + t * (Ln * (k + 0.5) / nb)
            quadbox(fb["white"], c - t * 0.04, c + t * 0.04, n, 0.08, 0.16, si, he)
    mats = (("brick", BR if style == "central" else M["kspandrel"], "Toixoi_touvlo"), ("white", WHITE if style == "central" else M["kframe"], "Skeletos"),
            ("glass", GL, "Parathyra"), ("door", GL, "Portes"))
    for key, mat, nm in mats:
        me = bpy.data.meshes.new(prefix + nm); fb[key].to_mesh(me); fb[key].free(); me.materials.append(mat)
        if key == "brick": set_uv_world(me)
        ob = bpy.data.objects.new(prefix + nm, me); col.objects.link(ob)
build_facade(C5["segs"], "central", "Kentriko_", cC)
for i, lw in enumerate(C5.get("low", [])):
    poly_obj(f"Kentriko_mikro_ktisma_{lw['name']}", lw["poly"], [], -0.5, lw["h"], M["brick_plain"], cC)
    poly_obj(f"Kentriko_mikro_ktisma_{lw['name']}_stegi", lw["poly"], [], lw["h"], lw["h"] + 0.2, M["frame"], cC)
build_facade(D["K_skin"], "K", "K_Opsi_", cK)


# ---------- pitched roofs (from satellite red roofs) + shells ----------
PITCH = math.radians(20); OVER = 0.6
cX = coll("Kentriko_kai_alla_ktiria")
cRf = coll("Keramoskepes")
def box_obj(name, rect, z0, z1, mat, col):
    return poly_obj(name, rect, [], z0, z1, mat, col)
def hip_roof(name, rect, z, mat, col, pitch=None):
    import mathutils as mu
    P = [mu.Vector((p[0], p[1], 0)) for p in rect]
    e1 = P[1] - P[0]; e2 = P[3] - P[0]
    if e1.length < e2.length: P = [P[1], P[2], P[3], P[0]]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    L, Wd = e1.length, e2.length; u = e1.normalized(); v = e2.normalized()
    o = P[0] - u*OVER - v*OVER; L += 2*OVER; Wd += 2*OVER
    h = min((Wd/2) * math.tan(math.radians(pitch) if pitch else PITCH), 4.5)
    c0 = o; c1 = o + u*L; c2 = o + u*L + v*Wd; c3 = o + v*Wd
    r0 = o + u*(Wd/2) + v*(Wd/2); r1 = o + u*(L - Wd/2) + v*(Wd/2)
    if L - Wd < 0.01: r1 = r0
    V = [c0, c1, c2, c3, r0, r1]
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    vs = [bm.verts.new((p.x, p.y, z + (h if i >= 4 else 0))) for i, p in enumerate(V)]
    faces = [(0, 1, 5, 4), (1, 2, 5), (2, 3, 4, 5), (3, 0, 4)]
    if r1 is r0: faces = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]; bm.verts.remove(vs[5])
    for f in faces:
        try: bm.faces.new([vs[i] for i in f])
        except Exception: pass
    bm.faces.new([vs[0], vs[3], vs[2], vs[1]])  # soffit
    bm.normal_update(); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); col.objects.link(ob); set_uv_world(me); return ob
def hollow(name, poly, z0, z1, mat, col, t=0.3, nfl=1, roof=False):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z0)) for x, y in poly]
    try: f = bm.faces.new(vs)
    except Exception: bm.free(); return []
    bmesh.ops.recalc_face_normals(bm, faces=[f])
    if f.normal.z < 0: f.normal_flip()
    res = bmesh.ops.inset_individual(bm, faces=[f], thickness=t, use_even_offset=True)
    bmesh.ops.delete(bm, geom=[f], context='FACES')
    ring = list(bm.faces)
    ex = bmesh.ops.extrude_face_region(bm, geom=ring)
    nv = [e for e in ex["geom"] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=nv, vec=(0, 0, z1 - z0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); col.objects.link(ob); out = [ob]
    for k in range(nfl):
        out.append(poly_obj(name + f"_fl{k}", poly, [], z0 + k * FLOOR - SLAB + (SLAB if k == 0 else 0), z0 + k * FLOOR + (0.05 if k == 0 else 0), M["slab"], col))
    if roof: out.append(poly_obj(name + "_roof", poly, [], z1 - SLAB, z1, M["slab"], col))
    return out
shell, roofsL, floorsL = [], [], []
for i, r in enumerate(D["roofs"]):
    if r["wall_from"] is not None:
        hs = hollow(f"s{i}", r["rect"], r["wall_from"], r["eave"], M["brick"], cX, nfl=max(1, round(r["eave"] / FLOOR)))
        if hs: shell.append(hs[0]); floorsL += hs[1:]
    roofsL.append(hip_roof(f"rf{i}", r["rect"], r["eave"], M["tile"], cRf))
join(shell, "Kentriko_Kelyfos_Toixoi"); join(floorsL, "Kentriko_Kelyfos_Patomata")
def hip_trunc(name, rect, z, pitch, cut):
    import mathutils as mu
    P = [mu.Vector((p[0], p[1])) for p in rect]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    if e1.length < e2.length: P = [P[1], P[2], P[3], P[0]]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    L, Wd = e1.length + 2 * OVER, e2.length + 2 * OVER; u = e1.normalized(); v = e2.normalized(); o = P[0] - u * OVER - v * OVER
    k = cut / math.tan(math.radians(pitch))
    bm = bmesh.new()
    outer = [o, o + u * L, o + u * L + v * Wd, o + v * Wd]
    inner = [o + u * k + v * k, o + u * (L - k) + v * k, o + u * (L - k) + v * (Wd - k), o + u * k + v * (Wd - k)]
    vo = [bm.verts.new((q.x, q.y, z)) for q in outer]; vi = [bm.verts.new((q.x, q.y, z + cut)) for q in inner]
    for i in range(4): bm.faces.new([vo[i], vo[(i + 1) % 4], vi[(i + 1) % 4], vi[i]])
    bm.faces.new(vi); bm.faces.new(vo[::-1])
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(M["tile"])
    ob = bpy.data.objects.new(name, me); cRf.objects.link(ob); set_uv_world(me); return ob, z + cut
pyr_z = None
for i, r in enumerate(C5["roofs"]):
    if r.get("type") == "hiptrunc":
        ob, pyr_z = hip_trunc(f"cr{i}", r["rect"], r["eave"], r["pitch"], 3.2); roofsL.append(ob)
    else:
        roofsL.append(hip_roof(f"cr{i}", r["rect"], r["eave"], M["tile"], cRf, r["pitch"]))
join(roofsL, "Keramoskepes_Stegi")
def roof_z(pt, r):
    P = [mu.Vector(p) for p in r["rect"]]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    L1, L2 = e1.length, e2.length; q = mu.Vector(pt) - P[0]
    s1 = q.dot(e1.normalized()); s2 = q.dot(e2.normalized())
    d = min(s1, L1 - s1, s2, L2 - s2) + 0.6; W = min(L1, L2) + 1.2
    h = min((W / 2) * math.tan(math.radians(r["pitch"])), 4.5)
    return r["eave"] + min(h, d * h / (W / 2))
hall = [r for r in C5["roofs"] if r["name"] in ("TmB_hall", "HALL")][0]
sk = bmesh.new()
for sq in C5["sky"]:
    c = sum((mu.Vector(p) for p in sq), mu.Vector((0, 0))) / 4; z = roof_z(c, hall)
    vs = [sk.verts.new((p[0], p[1], z - 0.4)) for p in sq] + [sk.verts.new((p[0], p[1], z + 0.15)) for p in sq]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]: sk.faces.new([vs[i] for i in f])
pr = [r for r in C5["roofs"] if r.get("type") == "hiptrunc"][0]
pc = mu.Vector(C5["pyr"]["c"]); zb = (pyr_z if pyr_z else roof_z(pc, pr)) - 0.05
vb = [sk.verts.new((p[0], p[1], zb)) for p in C5["pyr"]["base"]]; ap = sk.verts.new((pc.x, pc.y, zb + 2.6))
for k in range(4): sk.faces.new([vb[k], vb[(k + 1) % 4], ap]).material_index = 1
sk.faces.new(vb[::-1]).material_index = 1
me = bpy.data.meshes.new("Fengites"); sk.to_mesh(me); sk.free(); me.materials.append(M["skylight"]); me.materials.append(M["pyrglass"])
ob = bpy.data.objects.new("Fengites_kai_Pyramida", me); cRf.objects.link(ob)
fw, ff = [], []
for i, b in enumerate(D["flat_buildings"]):
    hs = hollow(f"f{i}", b["poly"], 0, b["h"], M["plaster"], cX, nfl=max(1, round(b["h"] / FLOOR)), roof=True)
    if hs: fw.append(hs[0]); ff += hs[1:]
join(fw, "Alla_ktiria_Toixoi"); join(ff, "Alla_ktiria_Patomata_kai_Taratsa")
def boxv(bm, p0, u, v, L, W, z0, z1):
    c = [p0, p0 + u * L, p0 + u * L + v * W, p0 + v * W]
    vs = [bm.verts.new((q.x, q.y, z0)) for q in c] + [bm.verts.new((q.x, q.y, z1)) for q in c]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]:
        bm.faces.new([vs[i] for i in f])
# ---------- ground, roads, parking (with terrain slope) ----------
sp = D["spots"]
# least-squares plane z = a + b x + c y
n = len(sp); sx = sum(p[0] for p in sp); sy = sum(p[1] for p in sp)
sxx = sum(p[0]**2 for p in sp); syy = sum(p[1]**2 for p in sp); sxy = sum(p[0]*p[1] for p in sp)
sz = sum(p[2] for p in sp); sxz = sum(p[0]*p[2] for p in sp); syz = sum(p[1]*p[2] for p in sp)
import itertools
def solve3(Mx, v):
    def det(m): return (m[0][0]*(m[1][1]*m[2][2]-m[1][2]*m[2][1]) - m[0][1]*(m[1][0]*m[2][2]-m[1][2]*m[2][0]) + m[0][2]*(m[1][0]*m[2][1]-m[1][1]*m[2][0]))
    d0 = det(Mx); res = []
    for k in range(3):
        mk = [row[:] for row in Mx]
        for r in range(3): mk[r][k] = v[r]
        res.append(det(mk)/d0)
    return res
a, b, cc = solve3([[n, sx, sy], [sx, sxx, sxy], [sy, sxy, syy]], [sz, sxz, syz])
def terrain(x, y): return max(-0.5, min(0.3, a + b*x + cc*y))

cG = coll("Perivallon")
def flat(name, rec, mat, dz, uv=True):
    ob = poly_obj(name, rec["poly"], rec["holes"], 0, 0, mat, cG, uv_world=uv)
    for v in ob.data.vertices:
        v.co.z = terrain(v.co.x, v.co.y) + dz
    return ob
def inside(pt, poly):
    x, y = pt; c = False; j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]; xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi: c = not c
        j = i
    return c
gx0, gy0, gx1, gy1 = D["ground_box"]
STEP = 4.0
me = bpy.data.meshes.new("Edafos_Campus"); bm = bmesh.new()
nx = int((gx1 - gx0) / STEP) + 2; ny = int((gy1 - gy0) / STEP) + 2
grid = {}
for i in range(nx):
    for j in range(ny):
        x = gx0 + i * STEP; y = gy0 + j * STEP
        grid[i, j] = bm.verts.new((x, y, terrain(x, y) - 0.03))
CAMP = D.get("campus")
for i in range(nx - 1):
    for j in range(ny - 1):
        f = bm.faces.new([grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]])
        cxx = gx0 + (i + 0.5) * STEP; cyy = gy0 + (j + 0.5) * STEP
        f.material_index = 1 if CAMP else 0
bm.to_mesh(me); bm.free(); me.materials.append(M["grass"]); me.materials.append(M["city"])
go = bpy.data.objects.new("Edafos_Poli", me); cG.objects.link(go)
for v in me.vertices: v.co.z -= 0.08
if CAMP:
    cg = flat("Edafos_Campus", {"poly": CAMP, "holes": []}, M["grass"], -0.02, False)
    me2 = cg.data
    bm_ = bmesh.new(); bm_.from_mesh(me2)
    bmesh.ops.triangulate(bm_, faces=bm_.faces[:])
    bmesh.ops.subdivide_edges(bm_, edges=bm_.edges[:], cuts=3, use_grid_fill=True)
    for v in bm_.verts: v.co.z = terrain(v.co.x, v.co.y) - 0.02
    bm_.to_mesh(me2); bm_.free(); cg.name = "Edafos_Campus"
def curbs(ob, name, h=0.12, w=0.15):
    me = ob.data; bm = bmesh.new(); bm.from_mesh(me)
    edges = [e for e in bm.edges if e.is_boundary]
    out = bmesh.new()
    for e in edges:
        a_, b_ = e.verts[0].co.copy(), e.verts[1].co.copy()
        d = (b_ - a_); d.z = 0
        if d.length < 0.05: continue
        n = d.normalized().cross(__import__("mathutils").Vector((0, 0, 1))) * (w / 2)
        p = [a_ - n, b_ - n, b_ + n, a_ + n]
        vs = [out.verts.new((q.x, q.y, q.z)) for q in p] + [out.verts.new((q.x, q.y, q.z + h)) for q in p]
        for f in [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]:
            out.faces.new([vs[i] for i in f])
    bm.free(); m2 = bpy.data.meshes.new(name); out.to_mesh(m2); out.free(); m2.materials.append(M["curb"])
    o2 = bpy.data.objects.new(name, m2); cG.objects.link(o2); return o2
asp = join([flat(f"a{i}", r, M["asphalt"], 0.02) for i, r in enumerate(D["roads_asphalt"])], "Dromoi_Asfaltos")
if asp: curbs(asp, "Dromoi_Kraspeda")
join([flat(f"p{i}", r, M["flag"], 0.06) for i, r in enumerate(D["paths_flag"])], "Monopatia_Plakostrota")
import mathutils as mu
PV = D["parking_v5"]; ua = mu.Vector(PV["axis_u"]).normalized(); va = mu.Vector((-ua.y, ua.x)); o0 = mu.Vector(PV["origin"])
pks = []
for i, r in enumerate(D["parking"] + PV["surf"]):
    ob = flat(f"k{i}", r, M["parking"], 0.03, uv=False); me = ob.data; uvl = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co; uvl.data[li].uv = ((mu.Vector((co.x, co.y)) - o0).dot(ua), 0.0)
    pks.append(ob)
join(pks, "Parking")
cbm = bmesh.new(); pbm = bmesh.new(); lbm = bmesh.new()
for cn in PV["canopies"]:
    P = [mu.Vector(p) for p in cn]; e1 = P[1] - P[0]; e2 = P[3] - P[0]; L1 = e1.length; u_ = e1.normalized(); v_ = e2.normalized(); W2 = e2.length
    c = sum(P, mu.Vector((0, 0))) / 4; z = terrain(c.x, c.y) + 0.03
    vs = [cbm.verts.new((p.x, p.y, z + 2.5 + (0.25 if k in (2, 3) else 0))) for k, p in enumerate(P)] + [cbm.verts.new((p.x, p.y, z + 2.42 + (0.25 if k in (2, 3) else 0))) for k, p in enumerate(P)]
    for f in [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]: cbm.faces.new([vs[k] for k in f])
    nposts = int(L1 / 5) + 1
    for k in range(nposts + 1):
        for side, hh in ((0.4, 2.45), (W2 - 0.4, 2.7)):
            q = P[0] + u_ * (0.3 + (L1 - 0.6) * k / nposts) + v_ * side
            boxv(pbm, q - u_ * 0.05 - v_ * 0.05, u_, v_, 0.1, 0.1, z - 0.03, z + hh)
    x = 0.0
    while x <= L1 + 0.01:
        q = P[0] + u_ * x
        boxv(lbm, q - u_ * 0.06, u_, v_, 0.12, W2, z + 0.005, z + 0.015); x += 2.5
for row in PV.get("rows", []):
    P = [mu.Vector(p) for p in row]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    if e1.length < e2.length: P = [P[1], P[2], P[3], P[0]]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    L1 = e1.length; u_ = e1.normalized(); v_ = e2.normalized(); W2 = e2.length; x = 0.0
    while x <= L1:
        q = P[0] + u_ * x; z = terrain(q.x, q.y) + 0.03
        boxv(lbm, q - u_ * 0.06, u_, v_, 0.12, W2, z + 0.005, z + 0.015); x += 2.5
for bmx, mat, nm in ((cbm, M["canopy"], "Parking_Stegastra"), (pbm, M["steel"], "Parking_Kolones"), (lbm, M["curb"], "Parking_Grammes")):
    me = bpy.data.meshes.new(nm); bmx.to_mesh(me); bmx.free(); me.materials.append(mat)
    ob = bpy.data.objects.new(nm, me); cG.objects.link(ob)

# ---------- stairs, ramps, entrance steps ----------
import mathutils as mu
cA = coll("Prosvasimotita_Skales_Rampes")
def boxv(bm, p0, u, v, L, W, z0, z1):
    c = [p0, p0 + u * L, p0 + u * L + v * W, p0 + v * W]
    vs = [bm.verts.new((q.x, q.y, z0)) for q in c] + [bm.verts.new((q.x, q.y, z1)) for q in c]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]:
        bm.faces.new([vs[i] for i in f])
def rect_frame(poly):
    P = [mu.Vector(p) for p in poly]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    if e1.length < e2.length: P = [P[1], P[2], P[3], P[0]]; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    return P[0], e1.normalized(), e2.normalized(), e1.length, e2.length
def stair(name, poly, z0, z1, rise=0.175):
    p0, u, v, L, W = rect_frame(poly); H = z1 - z0; bm = bmesh.new()
    if W >= 2.6:   # U-stair: two flights side by side + landing at far end
        n = max(2, round(H / rise)); n1 = n // 2; rr = H / n; land = min(1.5, L * 0.3); tread = (L - land) / n1; w2 = W / 2
        for k in range(n1):
            boxv(bm, p0 + u * (k * tread), u, v, tread, w2 - 0.05, z0, z0 + (k + 1) * rr)
        boxv(bm, p0 + u * (L - land), u, v, land, W, z0 + n1 * rr - 0.2, z0 + n1 * rr)
        for k in range(n - n1):
            boxv(bm, p0 + u * (L - land - (k + 1) * tread) + v * (w2 + 0.05), u, v, tread, w2 - 0.05, z0 + n1 * rr + k * rr, z0 + n1 * rr + (k + 1) * rr)
    else:
        n = max(2, round(H / rise)); rr = H / n; tread = L / n
        for k in range(n): boxv(bm, p0 + u * (k * tread), u, v, tread, W, z0, z0 + (k + 1) * rr)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(M["stairmat"])
    ob = bpy.data.objects.new(name, me); cA.objects.link(ob); return ob
st = [stair(f"st{i}", s_["poly"], s_["z0"], s_["z1"]) for i, s_ in enumerate(D["stairs"])]
join(st, "Skales_esoterikes")
def rails(bm, p0, u, L, za, zb, side):
    for h in (0.7, 0.9):
        a_ = p0 + side; b_ = p0 + side + u * L
        boxv(bm, a_, u, mu.Vector((-u.y, u.x)), L, 0.04, za + h, za + h + 0.04) if abs(za - zb) < 1e-6 else None
    n = max(2, int(L / 1.5) + 1)
    for k in range(n):
        q = p0 + side + u * (L * k / (n - 1)); z = za + (zb - za) * k / (n - 1)
        boxv(bm, q, u, mu.Vector((-u.y, u.x)), 0.05, 0.05, z, z + 0.92)
for i, r in enumerate(D["ramps"]):
    P = [mu.Vector(p) for p in r["poly"]]
    bm = bmesh.new()
    za, zb = r["z_start"], r["z_end"]
    top = [bm.verts.new((P[0].x, P[0].y, za)), bm.verts.new((P[1].x, P[1].y, za)), bm.verts.new((P[2].x, P[2].y, zb)), bm.verts.new((P[3].x, P[3].y, zb))]
    bot = [bm.verts.new((q.co.x, q.co.y, min(za, zb) - 0.6)) for q in top]
    bm.faces.new(top); bm.faces.new(bot[::-1])
    for k in range(4): bm.faces.new([top[k], bot[k], bot[(k + 1) % 4], top[(k + 1) % 4]])
    u = (P[3] - P[0]); L = u.length; u.normalize(); w = (P[1] - P[0])
    # handrails along both long sides (sloped): posts + two rails as thin quads
    for side in (mu.Vector((0, 0)), w):
        for h in (0.7, 0.9):
            a0 = P[0] + side; a1 = P[3] + side
            vs = [bm.verts.new((a0.x, a0.y, za + h)), bm.verts.new((a1.x, a1.y, zb + h)), bm.verts.new((a1.x, a1.y, zb + h + 0.05)), bm.verts.new((a0.x, a0.y, za + h + 0.05))]
            bm.faces.new(vs)
        n = int(L / 1.5) + 1
        for k in range(n + 1):
            q = P[0] + side + u * (L * k / n); z = za + (zb - za) * k / n
            boxv(bm, q - u * 0.025, u, (w.normalized()), 0.05, 0.05, z, z + 0.95)
    me = bpy.data.meshes.new(f"Rampa_K_{i}"); bm.to_mesh(me); bm.free(); me.materials.append(M["stairmat"])
    ob = bpy.data.objects.new(f"Rampa_K_5pososto_{i}", me); cA.objects.link(ob)
def outside_steps(name, c, n_out, width, z_top):
    zt = terrain(c.x, c.y); H = z_top - zt
    if H <= 0.05: return None
    k = max(1, round(H / 0.16)); rr = H / k; bm = bmesh.new(); v = mu.Vector((-n_out.y, n_out.x))
    boxv(bm, c - v * (width / 2), n_out, v, 1.2, width, zt - 0.2, z_top)       # landing
    for j in range(k - 1):
        boxv(bm, c - v * (width / 2) + n_out * (1.2 + j * 0.3), n_out, v, 0.3, width, zt - 0.2, z_top - (j + 1) * rr)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(M["stairmat"])
    ob = bpy.data.objects.new(name, me); cA.objects.link(ob); return ob
kc = mu.Vector(D["k_center"]); kaxis = mu.Vector(D["K_split"][1]) - mu.Vector(D["K_split"][0]); kaxis.normalize(); kperp = mu.Vector((-kaxis.y, kaxis.x))
ks = []
for e in D["k_entr"]:
    p = mu.Vector(e["pt"]); d = p - kc
    n = kaxis * math.copysign(1, d.dot(kaxis)) if abs(d.dot(kaxis)) / 2.4 > abs(d.dot(kperp)) else kperp * math.copysign(1, d.dot(kperp))
    # walk outward until outside footprint
    q = p.copy()
    for _ in range(60):
        if not inside((q.x, q.y), D["K"]["GROUND"]["foot"]): break
        q += n * 0.5
    ks.append(outside_steps(f"Skalia_eisodou_K_{e['name']}", q, n, 3.0, 0.0))
join([o for o in ks if o], "Skalia_eisodon_K")


join([flat(f"d{i}", r, M["dirt"], 0.04) for i, r in enumerate(D.get("paths_dirt", []))], "Monopatia_parkou")
cbm2 = bmesh.new(); cts = []
for i, ct in enumerate(D.get("courts", [])):
    ob = flat(f"ct{i}", {"poly": ct["poly"], "holes": []}, M[ct["kind"]], 0.05); cts.append(ob)
    P = [mu.Vector(p) for p in ct["poly"]]
    for k in range(4):
        a_, b_ = P[k], P[(k + 1) % 4]; t_ = (b_ - a_); L_ = t_.length; t_.normalize(); n_ = mu.Vector((-t_.y, t_.x))
        z = terrain(a_.x, a_.y) + 0.06
        boxv(cbm2, a_ + n_ * 0.6, t_, n_, L_, 0.08, z, z + 0.01)
    c_ = sum(P, mu.Vector((0, 0))) / 4; e1 = P[1] - P[0]; e2 = P[3] - P[0]
    if e1.length < e2.length: e1, e2 = e2, e1
    m_ = c_ - e2 * 0.5 + e2.normalized() * 0.6; z = terrain(c_.x, c_.y) + 0.06
    boxv(cbm2, m_ - e1.normalized() * 0.04, e1.normalized(), e2.normalized(), 0.08, e2.length - 1.2, z, z + 0.01)
join(cts, "Gipeda")
me = bpy.data.meshes.new("Gipeda_grammes"); cbm2.to_mesh(me); cbm2.free(); me.materials.append(M["curb"])
cG.objects.link(bpy.data.objects.new("Gipeda_grammes", me))
# reference markers for spot heights
cR = coll("Anafores")
for x, y, z in sp:
    e = bpy.data.objects.new(f"Ypsometro_{z+38.85:.2f}", None); e.empty_display_type = 'SINGLE_ARROW'
    e.location = (x, y, z); e.empty_display_size = 2; cR.objects.link(e)

sc["origin_lat"], sc["origin_lon"] = D["origin_latlon"]
result = {"terrain_plane": [a, b, cc], "objects": len(bpy.data.objects)}
print(result)
