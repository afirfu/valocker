# Type 2 AK-47 block-out. Shape only. Muzzle at x=0 (left), bore z=0.05.
import bpy
import bmesh
from math import pi, cos, sin
from mathutils import Vector

BORE = 0.050
COLL = "ak47"
PARTS = ("muzzle", "barrel", "receiver", "mag", "stock", "grip")
ORIGINS = {
    "muzzle": (0.018, 0.0, BORE),
    "barrel": (0.310, 0.0, BORE),
    "receiver": (0.430, 0.0, BORE),
    "mag": (0.380, 0.0, 0.018),
    "stock": (0.552, 0.0, BORE),
    "grip": (0.518, 0.0, 0.022),
}
S, W, G, M = 0, 1, 2, 3


def mats():
    specs = {
        "ak_steel": (0.14, 0.15, 0.16, 1),
        "ak_wood": (0.52, 0.34, 0.18, 1),
        "ak_grip": (0.40, 0.22, 0.12, 1),
        "ak_mag": (0.22, 0.20, 0.18, 1),
    }
    out = []
    for name, col in specs.items():
        mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        mat.use_nodes = False
        mat.diffuse_color = col
        out.append(mat)
    return out


def wipe():
    for name in PARTS:
        ob = bpy.data.objects.get(name)
        if ob:
            bpy.data.objects.remove(ob, do_unlink=True)
        me = bpy.data.meshes.get(name)
        if me:
            bpy.data.meshes.remove(me)


def collection():
    col = bpy.data.collections.get(COLL)
    if not col:
        col = bpy.data.collections.new(COLL)
        bpy.context.scene.collection.children.link(col)
    return col


def new_obj(name, col, materials):
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    for mat in materials:
        ob.data.materials.append(mat)
    return ob


def add_box(bm, x0, x1, y0, y1, z0, z1, mat=0):
    vs = [
        bm.verts.new((x0, y0, z0)),
        bm.verts.new((x1, y0, z0)),
        bm.verts.new((x1, y1, z0)),
        bm.verts.new((x0, y1, z0)),
        bm.verts.new((x0, y0, z1)),
        bm.verts.new((x1, y0, z1)),
        bm.verts.new((x1, y1, z1)),
        bm.verts.new((x0, y1, z1)),
    ]
    for idx in (
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (0, 3, 7, 4),
    ):
        f = bm.faces.new([vs[i] for i in idx])
        f.material_index = mat


def add_cyl_x(bm, x0, x1, cy, cz, r, mat=0, segs=16):
    a0, a1 = [], []
    for i in range(segs):
        ang = 2 * pi * i / segs
        y = cy + r * cos(ang)
        z = cz + r * sin(ang)
        a0.append(bm.verts.new((x0, y, z)))
        a1.append(bm.verts.new((x1, y, z)))
    f = bm.faces.new(a0)
    f.material_index = mat
    f = bm.faces.new(list(reversed(a1)))
    f.material_index = mat
    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new([a0[i], a0[j], a1[j], a1[i]])
        f.material_index = mat


def add_cyl_y(bm, y0, y1, cx, cz, r, mat=0, segs=12):
    a0, a1 = [], []
    for i in range(segs):
        ang = 2 * pi * i / segs
        x = cx + r * cos(ang)
        z = cz + r * sin(ang)
        a0.append(bm.verts.new((x, y0, z)))
        a1.append(bm.verts.new((x, y1, z)))
    f = bm.faces.new(list(reversed(a0)))
    f.material_index = mat
    f = bm.faces.new(a1)
    f.material_index = mat
    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new([a0[i], a1[i], a1[j], a0[j]])
        f.material_index = mat


def _face(bm, verts, mat):
    try:
        f = bm.faces.new(verts)
        f.material_index = mat
    except ValueError:
        pass


def add_loft(bm, top, bot, y0, y1, mat=0):
    n = min(len(top), len(bot))
    t0 = [bm.verts.new((top[i][0], y0, top[i][1])) for i in range(n)]
    b0 = [bm.verts.new((bot[i][0], y0, bot[i][1])) for i in range(n)]
    t1 = [bm.verts.new((top[i][0], y1, top[i][1])) for i in range(n)]
    b1 = [bm.verts.new((bot[i][0], y1, bot[i][1])) for i in range(n)]
    for i in range(n - 1):
        _face(bm, [t0[i], t0[i + 1], b0[i + 1], b0[i]], mat)
        _face(bm, [t1[i], b1[i], b1[i + 1], t1[i + 1]], mat)
        _face(bm, [t0[i], t1[i], t1[i + 1], t0[i + 1]], mat)
        _face(bm, [b0[i], b0[i + 1], b1[i + 1], b1[i]], mat)
    _face(bm, [t0[0], b0[0], b1[0], t1[0]], mat)
    _face(bm, [t0[-1], t1[-1], b1[-1], b0[-1]], mat)


def add_strip(bm, stations, y0, y1, mat=0):
    front = [(s[0], s[2]) for s in stations]
    back = [(s[1], s[2]) for s in stations]
    add_loft(bm, front, back, y0, y1, mat)


def _centerline_sides(pts, half_w):
    """pts: (x, z) along the mag. half_w: float or per-point list. Returns front, back."""
    n = len(pts)
    fronts, backs = [], []
    for i, (x, z) in enumerate(pts):
        if i == 0:
            dx, dz = pts[1][0] - x, pts[1][1] - z
        elif i == n - 1:
            dx, dz = x - pts[i - 1][0], z - pts[i - 1][1]
        else:
            dx, dz = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        length = (dx * dx + dz * dz) ** 0.5 or 1.0
        nx, nz = -dz / length, dx / length
        hw = half_w[i] if isinstance(half_w, (list, tuple)) else half_w
        f = (x + nx * hw, z + nz * hw)
        b = (x - nx * hw, z - nz * hw)
        if f[0] > b[0]:
            f, b = b, f
        fronts.append(f)
        backs.append(b)
    return fronts, backs


def add_sweep(bm, pts, half_w, y0, y1, mat=0):
    fronts, backs = _centerline_sides(pts, half_w)
    add_loft(bm, fronts, backs, y0, y1, mat)
    return fronts, backs


def finish(ob, bm, origin, bevel_w=0.0005, segments=1, ang=55):
    o = Vector(origin)
    for v in bm.verts:
        v.co -= o
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00012)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bevel_w > 0 and bm.edges:
        try:
            bmesh.ops.bevel(
                bm,
                geom=list(bm.edges),
                offset=bevel_w,
                segments=segments,
                affect="EDGES",
                offset_type="OFFSET",
                profile=0.5,
                clamp_overlap=True,
            )
        except Exception:
            pass
    bm.to_mesh(ob.data)
    bm.free()
    ob.location = origin
    ob.data.update()
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=ang * pi / 180)
    except Exception:
        pass


def paint_x(ob, origin, lo, hi, mat_in, mat_out=0):
    ox = origin[0]
    for p in ob.data.polygons:
        p.material_index = mat_in if lo <= (p.center.x + ox) <= hi else mat_out


def build_muzzle(col, materials):
    ob = new_obj("muzzle", col, materials)
    bm = bmesh.new()
    add_cyl_x(bm, 0.000, 0.020, 0.0, BORE, 0.0115, S, 18)
    finish(ob, bm, ORIGINS["muzzle"], 0.0004, 1, 50)
    return ob


def build_barrel(col, materials):
    ob = new_obj("barrel", col, materials)
    bm = bmesh.new()
    add_cyl_x(bm, 0.018, 0.332, 0.0, BORE, 0.0082, S, 18)
    add_cyl_x(bm, 0.040, 0.270, 0.0, BORE - 0.017, 0.0026, S, 10)
    add_box(bm, 0.012, 0.048, -0.012, 0.012, 0.034, 0.082, S)
    add_box(bm, 0.016, 0.042, -0.008, 0.008, 0.080, 0.114, S)
    add_box(bm, 0.014, 0.044, -0.010, 0.010, 0.108, 0.122, S)
    add_box(bm, 0.088, 0.128, -0.013, 0.013, 0.034, 0.080, S)
    add_box(bm, 0.098, 0.120, -0.008, 0.008, 0.020, 0.036, S)
    add_cyl_x(bm, 0.118, 0.330, 0.0, BORE + 0.023, 0.0062, S, 14)
    add_box(bm, 0.108, 0.126, -0.020, 0.020, 0.016, 0.072, S)
    add_loft(
        bm,
        [(0.120, 0.070), (0.180, 0.072), (0.250, 0.073), (0.310, 0.072), (0.332, 0.070)],
        [(0.120, 0.018), (0.170, 0.016), (0.250, 0.015), (0.310, 0.016), (0.332, 0.018)],
        -0.020,
        0.020,
        W,
    )
    add_loft(
        bm,
        [(0.150, 0.098), (0.210, 0.100), (0.270, 0.100), (0.308, 0.096)],
        [(0.150, 0.070), (0.210, 0.070), (0.270, 0.070), (0.308, 0.070)],
        -0.014,
        0.014,
        W,
    )
    add_box(bm, 0.316, 0.350, -0.013, 0.013, 0.068, 0.102, S)
    add_box(bm, 0.326, 0.346, -0.006, 0.006, 0.100, 0.112, S)
    finish(ob, bm, ORIGINS["barrel"], 0.0005, 1, 50)
    ox, _, oz = ORIGINS["barrel"]
    for p in ob.data.polygons:
        x = p.center.x + ox
        z = p.center.z + oz
        upper = 0.148 <= x <= 0.310 and z >= 0.068
        lower = 0.118 <= x <= 0.334 and 0.014 <= z <= 0.074
        p.material_index = W if (upper or lower) else S
    return ob


def build_receiver(col, materials):
    ob = new_obj("receiver", col, materials)
    bm = bmesh.new()
    add_box(bm, 0.328, 0.556, -0.021, 0.021, 0.018, 0.084, S)
    add_box(bm, 0.348, 0.542, -0.017, 0.017, 0.082, 0.092, S)
    add_box(bm, 0.372, 0.452, -0.017, 0.017, 0.006, 0.020, S)
    add_box(bm, 0.454, 0.466, -0.006, 0.006, -0.008, 0.018, S)
    add_box(bm, 0.488, 0.500, -0.006, 0.006, -0.008, 0.018, S)
    add_box(bm, 0.454, 0.500, -0.006, 0.006, -0.010, -0.002, S)
    add_box(bm, 0.470, 0.486, -0.004, 0.004, -0.002, 0.018, S)
    add_box(bm, 0.508, 0.544, 0.019, 0.023, 0.046, 0.058, S)
    finish(ob, bm, ORIGINS["receiver"], 0.0004, 1, 60)
    return ob


def build_mag(col, materials):
    ob = new_obj("mag", col, materials)
    bm = bmesh.new()
    # Rectangle swept along the Type 2 banana — constant mag body, not a sheared slab.
    spine = [
        (0.433, 0.016),
        (0.436, 0.002),
        (0.434, -0.014),
        (0.428, -0.030),
        (0.420, -0.046),
        (0.410, -0.062),
        (0.400, -0.078),
        (0.390, -0.094),
        (0.378, -0.110),
        (0.368, -0.124),
        (0.360, -0.136),
        (0.356, -0.148),
        (0.354, -0.156),
    ]
    half_w = [
        0.033,
        0.026,
        0.022,
        0.021,
        0.021,
        0.021,
        0.021,
        0.020,
        0.020,
        0.019,
        0.018,
        0.017,
        0.016,
    ]
    fronts, backs = add_sweep(bm, spine, half_w, -0.013, 0.013, M)
    # Raised ribs on the side we see in Front ortho
    n = len(fronts)
    n_ribs = 8
    for k in range(n_ribs):
        i0 = int(k * (n - 1) / n_ribs)
        i1 = int((k + 0.55) * (n - 1) / n_ribs)
        i1 = min(n - 1, max(i0 + 1, i1))
        add_loft(bm, fronts[i0 : i1 + 1], backs[i0 : i1 + 1], 0.013, 0.0165, M)
        add_loft(bm, fronts[i0 : i1 + 1], backs[i0 : i1 + 1], -0.0165, -0.013, M)
    # Floor plate — last segment, slightly fatter, follows the mag angle
    add_loft(bm, [fronts[-2], fronts[-1]], [backs[-2], backs[-1]], -0.017, 0.017, M)
    finish(ob, bm, ORIGINS["mag"], 0.00025, 1, 75)
    return ob


def build_stock(col, materials):
    ob = new_obj("stock", col, materials)
    bm = bmesh.new()
    add_loft(
        bm,
        [(0.552, 0.082), (0.590, 0.080), (0.620, 0.062), (0.638, 0.054)],
        [(0.552, 0.024), (0.590, 0.022), (0.620, 0.016), (0.638, 0.008)],
        -0.017,
        0.017,
        S,
    )
    add_loft(
        bm,
        [
            (0.636, 0.060),
            (0.680, 0.056),
            (0.720, 0.054),
            (0.760, 0.050),
            (0.800, 0.046),
            (0.840, 0.042),
            (0.868, 0.036),
            (0.886, 0.032),
        ],
        [
            (0.636, 0.006),
            (0.680, -0.010),
            (0.720, -0.028),
            (0.760, -0.048),
            (0.800, -0.068),
            (0.840, -0.084),
            (0.868, -0.094),
            (0.886, -0.072),
        ],
        -0.020,
        0.020,
        W,
    )
    add_box(bm, 0.878, 0.890, -0.021, 0.021, -0.094, 0.026, S)
    finish(ob, bm, ORIGINS["stock"], 0.0007, 1, 45)
    paint_x(ob, ORIGINS["stock"], 0.636, 0.878, W, S)
    return ob


def build_grip(col, materials):
    ob = new_obj("grip", col, materials)
    bm = bmesh.new()
    # Compact AK grip: sits behind the trigger, rakes back, rounded toe.
    add_strip(
        bm,
        [
            (0.552, 0.590, 0.018),
            (0.554, 0.600, 0.004),
            (0.556, 0.610, -0.010),
            (0.560, 0.618, -0.024),
            (0.566, 0.624, -0.038),
            (0.574, 0.628, -0.050),
            (0.582, 0.628, -0.060),
            (0.588, 0.624, -0.068),
            (0.590, 0.616, -0.074),
            (0.584, 0.604, -0.078),
        ],
        -0.018,
        0.018,
        G,
    )
    finish(ob, bm, ORIGINS["grip"], 0.0014, 2, 35)
    return ob


def hide_extras():
    for name in PARTS:
        ob = bpy.data.objects.get(name)
        if ob:
            ob.display_type = "TEXTURED"
    for name in ("Camera", "Light", "ref_ak47"):
        ob = bpy.data.objects.get(name)
        if ob:
            ob.hide_viewport = True
            ob.hide_render = True
            ob.hide_set(True)


def frame_front():
    for ob in bpy.data.objects:
        ob.select_set(ob.name in PARTS)
    bpy.context.view_layer.objects.active = bpy.data.objects["receiver"]
    for area in bpy.context.screen.areas:
        if area.type != "VIEW_3D":
            continue
        space = area.spaces.active
        if space and space.type == "VIEW_3D":
            space.region_3d.view_perspective = "ORTHO"
            ov = space.overlay
            ov.show_extras = False
            ov.show_object_origins = False
            ov.show_wireframes = False
            ov.show_relationship_lines = False
            ov.show_cursor = False
        for region in area.regions:
            if region.type != "WINDOW":
                continue
            with bpy.context.temp_override(
                window=bpy.context.window,
                screen=bpy.context.screen,
                area=area,
                region=region,
            ):
                bpy.ops.view3d.view_axis(type="FRONT")
                bpy.ops.view3d.view_selected()


def world_bbox(name):
    ob = bpy.data.objects[name]
    xs, zs = [], []
    for v in ob.data.vertices:
        w = ob.matrix_world @ v.co
        xs.append(w.x)
        zs.append(w.z)
    return {
        "xmin": round(min(xs), 3),
        "xmax": round(max(xs), 3),
        "zmin": round(min(zs), 3),
        "zmax": round(max(zs), 3),
    }


def main():
    wipe()
    col = collection()
    materials = mats()
    build_muzzle(col, materials)
    build_barrel(col, materials)
    build_receiver(col, materials)
    build_mag(col, materials)
    build_stock(col, materials)
    build_grip(col, materials)
    hide_extras()
    frame_front()
    bpy.ops.wm.save_mainfile()
    return {n: world_bbox(n) for n in PARTS}


result = main()
