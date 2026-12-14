"""Locked side_lock camera, photo plane, GP/curve trace, file renders, silhouette referee.

Does not rebuild the AK parts. Muzzle stays left. Snapshots go through the camera, not view_axis.
"""
from pathlib import Path
import json
import shutil

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(r"C:\Users\afifuddined\valocker\blender")
REF = ROOT / "ref" / "ak47-type2.png"
OUT = ROOT / "out"

GUN_LEN = 0.880
BORE_Z = 0.050
CAM_NAME = "side_lock"
TRACE_NAME = "trace_ak47"
PART_TRACES = (
    "trace_catch",
    "trace_guard",
    "trace_trigger",
    "trace_mag_body",
    "trace_stock_comb",
    "trace_stock_belly",
    "trace_stock_plate",
    "trace_recv_top",
    "trace_recv_cut",
    "trace_grip_front",
    "trace_grip_back",
)
PLANE_NAME = "ref_plane"
PARTS = ("muzzle", "barrel", "receiver", "mag", "stock", "grip")
HIDE = ("Camera", "Light", "Cube", "ref_ak47")
OUTLINE_PATH = ROOT / "trigger_outline.json"
MAG_OUTLINE_PATH = ROOT / "mag_outline.json"
STOCK_OUTLINE_PATH = ROOT / "stock_outline.json"
RECEIVER_OUTLINE_PATH = ROOT / "receiver_outline.json"
GRIP_OUTLINE_PATH = ROOT / "grip_outline.json"


def px_to_world(px, py, xmin, bore_y, scale):
    return (px - xmin) * scale, BORE_Z - (py - bore_y) * scale


def image_bottom_rgba(img):
    w, h = img.size
    ch = img.channels
    px = np.empty(w * h * ch, dtype=np.float32)
    img.pixels.foreach_get(px)
    arr = px.reshape(h, w, ch)
    if ch == 4:
        return arr
    a = np.ones((h, w, 1), dtype=np.float32)
    return np.concatenate([arr[:, :, :3], a], axis=2)


def erode_mask(mask, n=2):
    out = mask.copy()
    for _ in range(n):
        up = np.roll(out, 1, 0)
        down = np.roll(out, -1, 0)
        left = np.roll(out, 1, 1)
        right = np.roll(out, -1, 1)
        up[0] = False
        down[-1] = False
        left[:, 0] = False
        right[:, -1] = False
        out = out & up & down & left & right
    return out


def photo_mask_top(rgba_bottom):
    top = rgba_bottom[::-1]
    rgb = top[:, :, :3]
    a = top[:, :, 3]
    dark = (rgb[:, :, 0] < 0.08) & (rgb[:, :, 1] < 0.08) & (rgb[:, :, 2] < 0.08)
    loose = (a > 0.12) & ~dark
    tight = erode_mask(loose, 1)
    return loose, tight, top


def crush_halo(photo, loose):
    keep = erode_mask(loose, 6)
    out = photo.copy()
    out[~keep, :3] = 0.0
    return out


def bbox_xy(mask):
    ys, xs = np.where(mask)
    return int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())


def bore_from_mask(mask, xmin, xmax):
    x0 = xmin + int(0.18 * (xmax - xmin))
    x1 = xmin + int(0.32 * (xmax - xmin))
    ys = np.where(mask[:, x0:x1])[0]
    if len(ys) == 0:
        ys = np.where(mask)[0]
    return int(np.median(ys))


def hide_ob(ob, hide):
    ob.hide_set(hide)
    ob.hide_viewport = hide
    ob.hide_render = hide


def set_hide_name(name, hide):
    ob = bpy.data.objects.get(name)
    if ob:
        hide_ob(ob, hide)


def unlink_object(name):
    ob = bpy.data.objects.get(name)
    if not ob:
        return
    data = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if data is None or data.users:
        return
    if isinstance(data, bpy.types.GreasePencil):
        bpy.data.grease_pencils.remove(data)
    elif isinstance(data, bpy.types.Curve):
        bpy.data.curves.remove(data)
    elif isinstance(data, bpy.types.Mesh) and name == PLANE_NAME:
        bpy.data.meshes.remove(data)


def save_rgba_top(path, top_rgba):
    arr = np.ascontiguousarray(top_rgba[::-1], dtype=np.float32)
    h, w, _c = arr.shape
    img = bpy.data.images.new("_pipe_out", width=w, height=h, alpha=True, float_buffer=True)
    img.pixels.foreach_set(arr.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def setup_camera(w, h, xmin, bore_y, scale):
    cx = ((w * 0.5) - xmin) * scale
    cz = BORE_Z - ((h * 0.5) - bore_y) * scale
    cam_data = bpy.data.cameras.get(CAM_NAME) or bpy.data.cameras.new(CAM_NAME)
    cam_data.type = "ORTHO"
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.ortho_scale = w * scale
    cam_data.clip_start = 0.01
    cam_data.clip_end = 100.0
    cam_data.shift_x = 0.0
    cam_data.shift_y = 0.0
    cam_data.display_size = 0.08
    ob = bpy.data.objects.get(CAM_NAME)
    if ob is None:
        ob = bpy.data.objects.new(CAM_NAME, cam_data)
        bpy.context.scene.collection.objects.link(ob)
    else:
        ob.data = cam_data
    # Sit on -Y looking +Y so local X = world +X (muzzle left) and local Y = world +Z (mag down).
    ob.location = (cx, -2.4, cz)
    look = Vector((0.0, 1.0, 0.0))
    ob.rotation_euler = look.to_track_quat("-Z", "Y").to_euler()
    ob.scale = (1.0, 1.0, 1.0)
    ob.hide_select = True
    ob.hide_render = False
    ob.hide_viewport = False
    ob.hide_set(False)

    old = bpy.data.objects.get("Camera")
    if old is not None and old != ob:
        hide_ob(old, True)

    scene = bpy.context.scene
    scene.camera = ob
    scene.render.resolution_x = int(w)
    scene.render.resolution_y = int(h)
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.0
    scene.render.pixel_aspect_y = 1.0
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    for window in bpy.context.window_manager.windows:
        screen = window.screen
        if screen is None:
            continue
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.camera = ob
            space.region_3d.view_perspective = "CAMERA"
            space.shading.type = "SOLID"
            space.shading.light = "STUDIO"
            space.shading.color_type = "MATERIAL"
            space.overlay.show_overlays = True
            space.show_object_viewport_camera = False
            space.show_object_viewport_light = False

    return ob, cx, cz


def setup_ref_plane(img, w, h, xmin, bore_y, scale):
    x0, z1 = px_to_world(0, 0, xmin, bore_y, scale)
    x1, z0 = px_to_world(w, h, xmin, bore_y, scale)
    y = 0.12
    verts = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
    faces = [(0, 1, 2, 3)]

    mesh = bpy.data.meshes.get(PLANE_NAME)
    if mesh is None:
        mesh = bpy.data.meshes.new(PLANE_NAME)
    else:
        mesh.clear_geometry()
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.active
    if uv_layer is None:
        uv_layer = mesh.uv_layers.new(name="UVMap")
    uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    for i, loop in enumerate(mesh.loops):
        uv_layer.data[i].uv = uvs[loop.vertex_index]

    ob = bpy.data.objects.get(PLANE_NAME)
    if ob is None:
        ob = bpy.data.objects.new(PLANE_NAME, mesh)
        bpy.context.scene.collection.objects.link(ob)
    else:
        ob.data = mesh
    ob.location = (0.0, 0.0, 0.0)
    ob.rotation_euler = (0.0, 0.0, 0.0)
    ob.scale = (1.0, 1.0, 1.0)
    ob.hide_select = True
    ob.hide_viewport = True
    ob.hide_render = True
    ob.hide_set(True)

    mat = bpy.data.materials.get("ref_plane_mat") or bpy.data.materials.new("ref_plane_mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Closest"
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    if not ob.data.materials:
        ob.data.materials.append(mat)
    else:
        ob.data.materials[0] = mat

    set_hide_name("ref_ak47", True)
    return ob


def silhouette_ring(mask, step=2):
    h, _w = mask.shape
    left = []
    right = []
    for y in range(0, h, step):
        xs = np.where(mask[y])[0]
        if len(xs) == 0:
            continue
        left.append((int(xs[0]), int(y)))
        right.append((int(xs[-1]), int(y)))
    if len(left) < 8:
        return []
    return left + list(reversed(right))


def _set_stroke_points(drawing, pts):
    n = len(pts)
    drawing.add_strokes(sizes=[n])
    stroke = drawing.strokes[0]
    points = stroke.points
    if hasattr(points[0], "position"):
        for i, (x, y, z) in enumerate(pts):
            points[i].position = (x, y, z)
        drawing.tag_positions_changed()
        return
    pos = drawing.attributes["position"]
    for i, (x, y, z) in enumerate(pts):
        pos.data[i].vector = (x, y, z)
    drawing.tag_positions_changed()


def _gp_from_points(pts, name, opacity=0.12, hide_view=True):
    gp = bpy.data.grease_pencils.new(name)
    ob = bpy.data.objects.new(name, gp)
    bpy.context.scene.collection.objects.link(ob)
    mat = bpy.data.materials.get("trace_mat") or bpy.data.materials.new("trace_mat")
    if hasattr(bpy.data.materials, "create_gpencil_data"):
        try:
            if getattr(mat, "grease_pencil", None) is None:
                bpy.data.materials.create_gpencil_data(mat)
        except Exception:
            pass
    if mat.name not in [m.name for m in gp.materials]:
        gp.materials.append(mat)
    layer = gp.layers.new(name="silhouette")
    frame = layer.frames.new(bpy.context.scene.frame_current)
    _set_stroke_points(frame.drawing, pts)
    layer.radius_offset = -0.0008
    layer.opacity = opacity
    ob.hide_render = True
    ob.hide_viewport = hide_view
    ob.hide_set(hide_view)
    return ob


def _curve_from_points(pts):
    curve = bpy.data.curves.new(TRACE_NAME, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.0012
    curve.bevel_resolution = 2
    spline = curve.splines.new("POLY")
    spline.use_cyclic_u = True
    spline.points.add(len(pts) - 1)
    for i, (x, y, z) in enumerate(pts):
        spline.points[i].co = (x, y, z, 1.0)
    ob = bpy.data.objects.new(TRACE_NAME, curve)
    bpy.context.scene.collection.objects.link(ob)
    ob.hide_render = True
    ob.hide_viewport = True
    ob.hide_set(True)
    return ob


def setup_trace(ring, xmin, bore_y, scale):
    unlink_object(TRACE_NAME)
    pts = []
    for px, py in ring:
        x, z = px_to_world(px, py, xmin, bore_y, scale)
        pts.append((x, -0.04, z))
    err = None
    try:
        ob = _gp_from_points(pts, TRACE_NAME, opacity=0.12, hide_view=True)
        kind = "grease_pencil"
    except Exception as e:
        err = str(e)
        unlink_object(TRACE_NAME)
        ob = _curve_from_points(pts)
        kind = "curve"
    return ob, kind, err, len(pts)


def _xz_pts(pairs, y=-0.04):
    return [(p[0], y, p[1]) for p in pairs]


def setup_part_traces():
    for name in PART_TRACES:
        unlink_object(name)
    data = json.loads(OUTLINE_PATH.read_text(encoding="utf-8"))
    pad = data["catch_paddle"]
    blade = data["trigger_blade"]
    catch = _xz_pts(pad["left"] + list(reversed(pad["right"])))
    guard = _xz_pts(data["guard_strap"]["center"])
    trig = _xz_pts(blade["left"] + list(reversed(blade["right"])))
    mag = json.loads(MAG_OUTLINE_PATH.read_text(encoding="utf-8"))
    mag_body = _xz_pts(mag["center"])
    st = json.loads(STOCK_OUTLINE_PATH.read_text(encoding="utf-8"))
    stock_comb = _xz_pts(st["boot"]["top"] + st["wood"]["top"])
    stock_belly = _xz_pts(st["boot"]["bot"] + st["wood"]["bot"])
    stock_plate = _xz_pts(st["buttplate"]["top"] + list(reversed(st["buttplate"]["bot"])))
    rec = json.loads(RECEIVER_OUTLINE_PATH.read_text(encoding="utf-8"))
    up = rec["upper"]
    cut = rec["lightening"]
    recv_top = _xz_pts(up["top"])
    recv_cut = _xz_pts(
        [
            [cut["x0"], cut["z0"]],
            [cut["x1"], cut["z0"]],
            [cut["x1"], cut["z1"]],
            [cut["x0"], cut["z1"]],
        ]
    )
    gp = json.loads(GRIP_OUTLINE_PATH.read_text(encoding="utf-8"))
    grip_front = _xz_pts([[s[0], s[2]] for s in gp["stations"]])
    grip_back = _xz_pts([[s[1], s[2]] for s in gp["stations"]])
    specs = (
        ("trace_catch", catch),
        ("trace_guard", guard),
        ("trace_trigger", trig),
        ("trace_mag_body", mag_body),
        ("trace_stock_comb", stock_comb),
        ("trace_stock_belly", stock_belly),
        ("trace_stock_plate", stock_plate),
        ("trace_recv_top", recv_top),
        ("trace_recv_cut", recv_cut),
        ("trace_grip_front", grip_front),
        ("trace_grip_back", grip_back),
    )
    made = []
    for name, pts in specs:
        try:
            _gp_from_points(pts, name, opacity=0.12, hide_view=True)
            made.append(name)
        except Exception:
            unlink_object(name)
    return made


def workbench_mesh():
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_shadows = False
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "BOTH"
    scene.display.shading.curvature_ridge_factor = 0.8
    scene.display.shading.curvature_valley_factor = 1.2
    scene.display.shading.show_object_outline = False
    scene.render.film_transparent = True


def workbench_white():
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "FLAT"
    scene.display.shading.color_type = "SINGLE"
    scene.display.shading.single_color = (1.0, 1.0, 1.0)
    scene.display.shading.show_shadows = False
    scene.display.shading.show_cavity = False
    scene.display.shading.show_object_outline = False
    scene.render.film_transparent = True


def render_still(path):
    scene = bpy.context.scene
    scene.render.filepath = str(path)
    bpy.context.view_layer.update()
    for window in bpy.context.window_manager.windows:
        screen = window.screen
        if screen is None:
            continue
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            if region is None:
                continue
            with bpy.context.temp_override(window=window, screen=screen, area=area, region=region, scene=scene):
                bpy.ops.render.render(write_still=True)
            return
    bpy.ops.render.render(write_still=True)


def load_png_top(path):
    img = bpy.data.images.load(str(path), check_existing=False)
    img.reload()
    rgba = image_bottom_rgba(img)
    bpy.data.images.remove(img)
    return rgba[::-1]


def mesh_alpha_mask(rgba):
    return rgba[:, :, 3] > 0.15


def overlay_top(photo, mesh, loose):
    photo = crush_halo(photo, loose)
    a = mesh[:, :, 3:4]
    rgb = mesh[:, :, :3] * a + photo[:, :, :3] * (1.0 - a)
    return np.concatenate([rgb, np.ones_like(a)], axis=2)


def heatmap_top(photo_m, mesh_m):
    h, w = photo_m.shape
    out = np.zeros((h, w, 4), dtype=np.float32)
    extra = mesh_m & ~photo_m
    miss = photo_m & ~mesh_m
    both = photo_m & mesh_m
    out[extra] = (0.95, 0.18, 0.12, 1.0)
    out[miss] = (0.18, 0.42, 1.0, 1.0)
    out[both] = (0.18, 0.82, 0.28, 1.0)
    return out


def _px(x, xmin, scale):
    return int(round(x / scale + xmin))


def _py(z, bore_y, scale):
    return int(round(bore_y - (z - BORE_Z) / scale))


def trigger_px(xmin, bore_y, scale, w, h):
    return world_box_px(0.438, 0.565, 0.028, -0.048, xmin, bore_y, scale, w, h)


def world_box_px(x0, x1, z0, z1, xmin, bore_y, scale, w, h):
    px0 = max(0, _px(x0, xmin, scale))
    px1 = min(w, _px(x1, xmin, scale))
    py0 = max(0, _py(z0, bore_y, scale))
    py1 = min(h, _py(z1, bore_y, scale))
    if py0 > py1:
        py0, py1 = py1, py0
    return px0, py0, px1, py1


PART_CROPS = {
    "catch": (0.472, 0.510, 0.022, -0.030),
    "guard": (0.492, 0.560, 0.012, -0.030),
    "trigj": (0.512, 0.556, 0.016, -0.022),
    "mag": (0.318, 0.490, 0.024, -0.185),
    "stock": (0.548, 0.890, 0.092, -0.120),
    "recv": (0.318, 0.568, 0.102, -0.028),
    "grip": (0.528, 0.640, 0.024, -0.100),
}


def save_crop(path, top_rgba, px0, py0, px1, py1, zoom=4):
    crop = np.ascontiguousarray(top_rgba[py0:py1, px0:px1])
    if zoom > 1:
        crop = np.repeat(np.repeat(crop, zoom, axis=0), zoom, axis=1)
    save_rgba_top(path, crop)


def score_masks(photo_m, mesh_m):
    overlap = int(np.logical_and(photo_m, mesh_m).sum())
    extra = int((mesh_m & ~photo_m).sum())
    miss = int((photo_m & ~mesh_m).sum())
    photo_n = int(photo_m.sum())
    mesh_n = int(mesh_m.sum())
    union = overlap + extra + miss
    return {
        "iou": (overlap / union) if union else 0.0,
        "precision": (overlap / mesh_n) if mesh_n else 0.0,
        "recall": (overlap / photo_n) if photo_n else 0.0,
        "photo_pixels": photo_n,
        "mesh_pixels": mesh_n,
        "overlap": overlap,
        "mesh_not_photo": extra,
        "photo_not_mesh": miss,
    }


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    if not REF.is_file():
        raise FileNotFoundError(REF)

    img = bpy.data.images.load(str(REF), check_existing=True)
    img.reload()
    w, h = img.size
    rgba_bottom = image_bottom_rgba(img)
    mask, tight, photo_top = photo_mask_top(rgba_bottom)
    xmin, xmax, ymin, ymax = bbox_xy(mask)
    scale = GUN_LEN / float(xmax - xmin)
    bore_y = bore_from_mask(mask, xmin, xmax)

    for name in HIDE:
        set_hide_name(name, True)
    for name in PARTS:
        ob = bpy.data.objects.get(name)
        if ob is None:
            continue
        ob.hide_viewport = False
        ob.hide_render = False
        ob.hide_set(False)

    cam, cx, cz = setup_camera(w, h, xmin, bore_y, scale)
    plane = setup_ref_plane(img, w, h, xmin, bore_y, scale)
    ring = silhouette_ring(tight, step=2)
    trace_ob, trace_kind, trace_err, n_pts = setup_trace(ring, xmin, bore_y, scale)
    part_traces = setup_part_traces()

    shutil.copyfile(REF, OUT / "photo.png")

    workbench_mesh()
    render_still(OUT / "mesh.png")
    workbench_white()
    render_still(OUT / "mesh_sil.png")
    workbench_mesh()

    mesh_top = load_png_top(OUT / "mesh.png")
    sil_top = load_png_top(OUT / "mesh_sil.png")
    if mesh_top.shape[0] != h or mesh_top.shape[1] != w:
        raise RuntimeError(f"mesh render size {mesh_top.shape[:2]} != photo {(h, w)}")
    mesh_m = mesh_alpha_mask(sil_top)
    overlay = overlay_top(photo_top, mesh_top, mask)
    heat = heatmap_top(tight, mesh_m)
    save_rgba_top(OUT / "overlay.png", overlay)
    save_rgba_top(OUT / "heatmap.png", heat)

    score = score_masks(tight, mesh_m)
    tx0, ty0, tx1, ty1 = trigger_px(xmin, bore_y, scale, w, h)
    trig = score_masks(tight[ty0:ty1, tx0:tx1], mesh_m[ty0:ty1, tx0:tx1])
    raw_c = photo_top[ty0:ty1, tx0:tx1]
    mesh_c = mesh_top[ty0:ty1, tx0:tx1]
    a = mesh_c[:, :, 3:4] * 0.55
    mix = np.concatenate([mesh_c[:, :, :3] * a + raw_c[:, :, :3] * (1.0 - a), np.ones_like(a)], axis=2)
    save_crop(OUT / "trigger_photo.png", photo_top, tx0, ty0, tx1, ty1)
    save_crop(OUT / "trigger_mesh.png", mesh_top, tx0, ty0, tx1, ty1)
    save_crop(OUT / "trigger_overlay.png", mix, 0, 0, mix.shape[1], mix.shape[0])
    save_crop(OUT / "trigger_heatmap.png", heat, tx0, ty0, tx1, ty1)
    score["trigger"] = trig
    for name, box in PART_CROPS.items():
        cx0, cy0, cx1, cy1 = world_box_px(*box, xmin, bore_y, scale, w, h)
        raw_p = photo_top[cy0:cy1, cx0:cx1]
        mesh_p = mesh_top[cy0:cy1, cx0:cx1]
        ap = mesh_p[:, :, 3:4] * 0.55
        mix_p = np.concatenate(
            [mesh_p[:, :, :3] * ap + raw_p[:, :, :3] * (1.0 - ap), np.ones_like(ap)],
            axis=2,
        )
        save_crop(OUT / f"{name}_overlay.png", mix_p, 0, 0, mix_p.shape[1], mix_p.shape[0], zoom=5)
        save_crop(OUT / f"{name}_photo.png", photo_top, cx0, cy0, cx1, cy1, zoom=5)
    score.update(
        {
            "scale": scale,
            "xmin": xmin,
            "xmax": xmax,
            "ymin": ymin,
            "ymax": ymax,
            "bore_y": bore_y,
            "cx": cx,
            "cz": cz,
            "ortho_scale": w * scale,
            "resolution": [int(w), int(h)],
            "trace": trace_kind,
            "trace_points": n_pts,
            "trace_error": trace_err,
            "part_traces": part_traces,
            "camera": CAM_NAME,
            "plane": plane.name,
            "out": str(OUT),
        }
    )
    (OUT / "score.json").write_text(json.dumps(score, indent=2), encoding="utf-8")
    bpy.ops.wm.save_mainfile()
    return score


RESULT = run()
