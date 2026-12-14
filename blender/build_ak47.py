# Type 2 AK-47 block-out. Shape only. Muzzle at x=0 (left), bore z=0.05.
import json
from pathlib import Path

import bpy
import bmesh
from math import pi, cos, sin
from mathutils import Vector

OUTLINE_PATH = Path(r"C:\Users\afifuddined\valocker\blender\trigger_outline.json")
MAG_OUTLINE_PATH = Path(r"C:\Users\afifuddined\valocker\blender\mag_outline.json")
STOCK_OUTLINE_PATH = Path(r"C:\Users\afifuddined\valocker\blender\stock_outline.json")
RECEIVER_OUTLINE_PATH = Path(r"C:\Users\afifuddined\valocker\blender\receiver_outline.json")
GRIP_OUTLINE_PATH = Path(r"C:\Users\afifuddined\valocker\blender\grip_outline.json")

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


def add_ribbon(bm, pts, half_w, y0, y1, mat=0):
    """XZ centerline strip. Does not sort by x, so a D-guard stays a D."""
    n = len(pts)
    a, b = [], []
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
        a.append((x + nx * hw, z + nz * hw))
        b.append((x - nx * hw, z - nz * hw))
    add_loft(bm, a, b, y0, y1, mat)


def append_tube(bm, pts, radius=0.003, mat=0, cyclic=False):
    """Round tube along XZ points (Blender curve bevel), appended into bm."""
    n0 = len(bm.faces)
    curve = bpy.data.curves.new("_ak_tube", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 4
    curve.resolution_u = 8
    spline = curve.splines.new("POLY")
    spline.use_cyclic_u = cyclic
    spline.points.add(len(pts) - 1)
    for i, (x, z) in enumerate(pts):
        spline.points[i].co = (x, 0.0, z, 1.0)
    tmp = bpy.data.objects.new("_ak_tube", curve)
    bpy.context.scene.collection.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = tmp.evaluated_get(dg)
    mesh = ev.to_mesh()
    bm.from_mesh(mesh)
    ev.to_mesh_clear()
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(curve)
    for f in list(bm.faces)[n0:]:
        f.material_index = mat


def round_body(ob, width=0.0034, segments=6, angle=28):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    mod = ob.modifiers.new("round_body", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = angle * pi / 180
    mod.profile = 0.7
    mod.use_clamp_overlap = True
    try:
        mod.miter_outer = "ARC"
    except Exception:
        pass
    bpy.ops.object.modifier_apply(modifier=mod.name)
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=55 * pi / 180)
    except Exception:
        pass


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
    add_cyl_x(bm, 0.022, 0.280, 0.0, 0.022, 0.0038, S, 10)
    add_loft(
        bm,
        [(0.016, 0.098), (0.026, 0.100), (0.036, 0.088), (0.046, 0.068)],
        [(0.016, 0.046), (0.026, 0.046), (0.036, 0.046), (0.046, 0.046)],
        -0.010,
        0.010,
        S,
    )
    add_box(bm, 0.018, 0.036, -0.008, 0.008, 0.092, 0.100, S)
    add_box(bm, 0.094, 0.126, -0.012, 0.012, 0.018, 0.066, S)
    add_box(bm, 0.100, 0.120, -0.008, 0.008, 0.014, 0.022, S)
    add_cyl_x(bm, 0.118, 0.328, 0.0, BORE + 0.018, 0.0055, S, 14)
    add_box(bm, 0.108, 0.126, -0.018, 0.018, 0.014, 0.064, S)
    add_loft(
        bm,
        [(0.122, 0.066), (0.180, 0.068), (0.250, 0.070), (0.310, 0.070), (0.332, 0.068)],
        [(0.122, 0.014), (0.180, 0.017), (0.240, 0.008), (0.280, 0.006), (0.332, 0.004)],
        -0.020,
        0.020,
        W,
    )
    add_loft(
        bm,
        [(0.148, 0.083), (0.210, 0.085), (0.270, 0.091), (0.308, 0.092)],
        [(0.148, 0.066), (0.210, 0.068), (0.270, 0.070), (0.308, 0.070)],
        -0.014,
        0.014,
        W,
    )
    add_box(bm, 0.314, 0.348, -0.012, 0.012, 0.068, 0.092, S)
    add_box(bm, 0.324, 0.342, -0.005, 0.005, 0.090, 0.097, S)
    finish(ob, bm, ORIGINS["barrel"], 0.0005, 1, 50)
    ox, _, oz = ORIGINS["barrel"]
    for p in ob.data.polygons:
        x = p.center.x + ox
        z = p.center.z + oz
        upper = 0.146 <= x <= 0.310 and z >= 0.064
        lower = 0.118 <= x <= 0.334 and 0.002 <= z <= 0.072
        p.material_index = W if (upper or lower) else S
    return ob


def load_trigger_outline():
    return json.loads(OUTLINE_PATH.read_text(encoding="utf-8"))


def load_receiver_outline():
    return json.loads(RECEIVER_OUTLINE_PATH.read_text(encoding="utf-8"))


def load_grip_outline():
    return json.loads(GRIP_OUTLINE_PATH.read_text(encoding="utf-8"))


def _box(spec, mat=0):
    return (
        spec["x0"],
        spec["x1"],
        spec["y0"],
        spec["y1"],
        spec["z0"],
        spec["z1"],
        mat,
    )


def _face_skin(bm, x0, x1, y0, y1, z0, z1, holes, mat=0):
    xs = sorted({x0, x1} | {h[0] for h in holes} | {h[1] for h in holes})
    xs = [x for x in xs if x0 - 1e-9 <= x <= x1 + 1e-9]
    for i in range(len(xs) - 1):
        a, b = xs[i], xs[i + 1]
        if b - a < 1e-6:
            continue
        mid = 0.5 * (a + b)
        blocked = []
        for hx0, hx1, hz0, hz1 in holes:
            if hx0 < mid < hx1:
                blocked.append((max(z0, hz0), min(z1, hz1)))
        blocked.sort()
        z = z0
        for hz0, hz1 in blocked:
            if hz0 > z + 1e-6:
                add_box(bm, a, b, y0, y1, z, min(hz0, z1), mat)
            z = max(z, hz1)
        if z1 - z > 1e-6:
            add_box(bm, a, b, y0, y1, z, z1, mat)


def _pocket_rim(bm, cut, rim):
    pad, y0, y1 = rim["pad"], rim["y0"], rim["y1"]
    x0, x1, z0, z1 = cut["x0"], cut["x1"], cut["z0"], cut["z1"]
    add_box(bm, x0 - pad, x1 + pad, y0, y1, z1, z1 + pad, S)
    add_box(bm, x0 - pad, x1 + pad, y0, y1, z0 - pad, z0, S)
    add_box(bm, x0 - pad, x0, y0, y1, z0, z1, S)
    add_box(bm, x1, x1 + pad, y0, y1, z0, z1, S)


def build_receiver(col, materials):
    ob = new_obj("receiver", col, materials)
    bm = bmesh.new()
    rec = load_receiver_outline()
    up = rec["upper"]
    add_loft(
        bm,
        [tuple(p) for p in up["top"]],
        [tuple(p) for p in up["bot"]],
        up["y0"],
        up["y1"],
        S,
    )
    add_box(bm, *_box(rec["leaf"]))
    low = rec["lower"]
    add_loft(
        bm,
        [tuple(p) for p in low["top"]],
        [tuple(p) for p in low["bot"]],
        low["y0"],
        low["y1"],
        S,
    )
    cut = rec["lightening"]
    rail = rec["rail"]
    x0, x1 = low["top"][0][0], low["top"][-1][0]
    z_floor = min(p[1] for p in low["bot"])
    _face_skin(
        bm,
        x0,
        x1,
        low["y_face"],
        low["y0"],
        z_floor,
        rail["z0"],
        [(cut["x0"], cut["x1"], cut["z0"], cut["z1"])],
        S,
    )
    _pocket_rim(bm, cut, rec["pocket_rim"])
    add_box(bm, *_box(rail))
    pins = rec["pins"]
    for px, pz in pins["points"]:
        add_cyl_y(bm, pins["y0"], pins["y1"], px, pz, pins["r"], S, 12)
    add_box(bm, *_box(rec["magwell"]))
    tr = load_trigger_outline()
    pad = tr["catch_paddle"]
    add_loft(bm, [tuple(p) for p in pad["left"]], [tuple(p) for p in pad["right"]], -0.007, 0.007, S)
    fing = tr["catch_finger"]
    add_loft(bm, [tuple(p) for p in fing["left"]], [tuple(p) for p in fing["right"]], -0.0022, 0.0022, S)
    pin_x, pin_z = tr["catch_pin"]["xz"]
    add_cyl_y(bm, 0.006, 0.011, pin_x, pin_z, 0.0032, S, 10)
    blade = tr["trigger_blade"]
    add_loft(bm, [tuple(p) for p in blade["left"]], [tuple(p) for p in blade["right"]], -0.003, 0.003, S)
    strap = tr["guard_strap"]
    add_ribbon(bm, [tuple(p) for p in strap["center"]], strap["half_w"], -0.007, 0.007, S)
    finish(ob, bm, ORIGINS["receiver"], 0.0, 1, 80)
    round_body(ob)
    return ob


def _punch_y(ob, wx, wz, r):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.mesh.primitive_cylinder_add(
        radius=r,
        depth=0.05,
        location=(wx, 0.0, wz),
        rotation=(pi / 2.0, 0.0, 0.0),
    )
    cutter = bpy.context.object
    cutter.name = "_ak_punch"
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    mod = ob.modifiers.new("punch", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    try:
        bpy.ops.object.modifier_apply(modifier=mod.name)
    except Exception:
        ob.modifiers.remove(mod)
    bpy.data.objects.remove(cutter, do_unlink=True)


def load_mag_outline():
    return json.loads(MAG_OUTLINE_PATH.read_text(encoding="utf-8"))


def _lerp_xz(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _ribbon_sides(pts, half_w, n_straight=6):
    n = len(pts)
    a, b = [], []
    tail_dx = pts[-1][0] - pts[-n_straight][0]
    tail_dz = pts[-1][1] - pts[-n_straight][1]
    for i, (x, z) in enumerate(pts):
        if i == 0:
            dx, dz = pts[1][0] - x, pts[1][1] - z
        elif i >= n - n_straight:
            dx, dz = tail_dx, tail_dz
        else:
            dx, dz = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        length = (dx * dx + dz * dz) ** 0.5 or 1.0
        nx, nz = -dz / length, dx / length
        hw = half_w[i] if isinstance(half_w, (list, tuple)) else half_w
        a.append((x + nx * hw, z + nz * hw))
        b.append((x - nx * hw, z - nz * hw))
    return a, b


def build_mag(col, materials):
    ob = new_obj("mag", col, materials)
    bm = bmesh.new()
    mag = load_mag_outline()
    center = [tuple(p) for p in mag["center"]]
    hw = mag["half_w"]
    fronts, backs = _ribbon_sides(center, hw)
    add_loft(bm, fronts, backs, -0.013, 0.013, M)
    n_ribs = int(mag["ribs"]["count"])
    y0, y1 = mag["ribs"]["y0"], mag["ribs"]["y1"]
    rib_h = 0.032
    for k in range(n_ribs):
        t = (k + 1) / (n_ribs + 1)
        left = [_lerp_xz(f, b, t - rib_h) for f, b in zip(fronts, backs)]
        right = [_lerp_xz(f, b, t + rib_h) for f, b in zip(fronts, backs)]
        add_loft(bm, left, right, y0, y1, M)
        add_loft(bm, left, right, -y1, -y0, M)
    n = len(fronts)
    n_floor = int(mag["floor_ribs"]["from_end"])
    for i in range(n - n_floor, n - 1):
        add_loft(bm, fronts[i : i + 2], backs[i : i + 2], y0, y1, M)
        add_loft(bm, fronts[i : i + 2], backs[i : i + 2], -y1, -y0, M)
    finish(ob, bm, ORIGINS["mag"], 0.00025, 1, 75)
    return ob


def load_stock_outline():
    return json.loads(STOCK_OUTLINE_PATH.read_text(encoding="utf-8"))


def _densify_pair(top, bot, extra=2):
    t2, b2 = [top[0]], [bot[0]]
    for i in range(len(top) - 1):
        for k in range(1, extra + 1):
            u = k / (extra + 1)
            t2.append(_lerp_xz(top[i], top[i + 1], u))
            b2.append(_lerp_xz(bot[i], bot[i + 1], u))
        t2.append(top[i + 1])
        b2.append(bot[i + 1])
    return t2, b2


def build_stock(col, materials):
    ob = new_obj("stock", col, materials)
    bm = bmesh.new()
    st = load_stock_outline()
    boot = st["boot"]
    btop, bbot = _densify_pair(
        [tuple(p) for p in boot["top"]],
        [tuple(p) for p in boot["bot"]],
        2,
    )
    add_loft(bm, btop, bbot, boot["y0"], boot["y1"], S)
    for sx, sz in boot["screws"]:
        add_cyl_y(bm, -0.022, -0.016, sx, sz, 0.0034, S, 8)
    wood = st["wood"]
    wtop, wbot = _densify_pair(
        [tuple(p) for p in wood["top"]],
        [tuple(p) for p in wood["bot"]],
        2,
    )
    add_loft(bm, wtop, wbot, wood["y0"], wood["y1"], W)
    plate = st["buttplate"]
    add_loft(
        bm,
        [tuple(p) for p in plate["top"]],
        [tuple(p) for p in plate["bot"]],
        plate["y0"],
        plate["y1"],
        S,
    )
    sling = st["sling"]
    ring = []
    for i in range(20):
        ang = 2 * pi * i / 20
        ring.append(
            (
                sling["cx"] + sling["rx"] * cos(ang),
                sling["cz"] + sling["rz"] * sin(ang),
            )
        )
    old_verts = set(bm.verts)
    append_tube(bm, ring, sling["tube"], S, True)
    for v in bm.verts:
        if v not in old_verts:
            v.co.y += sling["y_shift"]
    sx, sz = sling["screw"]
    add_cyl_y(bm, -0.023, -0.016, sx, sz, 0.0032, S, 8)
    finish(ob, bm, ORIGINS["stock"], 0.0, 1, 80)
    return ob


def build_grip(col, materials):
    ob = new_obj("grip", col, materials)
    bm = bmesh.new()
    g = load_grip_outline()
    st = [tuple(s) for s in g["stations"]]
    add_strip(bm, st, g["y0"], g["y1"], G)
    add_box(bm, *_box(g["screw"], S))
    finish(ob, bm, ORIGINS["grip"], 0.0, 1, 80)
    round_body(ob, width=0.0026, segments=5, angle=62)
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
    if bpy.data.objects.get("side_lock"):
        return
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
