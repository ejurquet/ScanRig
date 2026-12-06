"""
End-to-end test of the ScanRig add-on, run inside Blender (no UI).

It builds a ScanRig scene with a test object at the origin, renders it with
every pass enabled, then checks the rendered images and the camera exports.

Usage (see run_tests.sh):
    blender -b --factory-startup --python-exit-code 1 --python tests/test_render.py -- <shape> <mode> [format] [output_dir]

    shape : S (spinning arc), I (icosahedron), U (UV sphere) or T (trajectory)
    mode  : S shape: A (ambiant), P (photometry) or AP (both)
            T shape: ORBIT, SPIRAL, SPHERE, RANDOM or CUSTOM
    format: PNG (8 bit, default), PNG16 or OPEN_EXR
"""

import os
import sys
import json
import tempfile

import bpy
import numpy as np
import OpenImageIO as oiio
from mathutils import Matrix, Vector

ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ADDON_DIR)
import scanRigAddon  # noqa: E402

PASSES = ['albedo', 'depth', 'normal', 'id']
OBJECT_PASS_INDEX = 128
ROT_ANGLE = 180
STEP_DIVIDER = 2
NB_FLASHES = 6
NB_FRAMES = 6
CAM_DISTANCE = 0.5
MIN_ELEVATION, MAX_ELEVATION, ORBIT_ELEVATION = -20, 60, 20
CUSTOM_POSITIONS = [(0.5, 0, 0.1), (0, 0.5, 0.2), (-0.4, -0.2, 0.3)]


# ---------- Helpers ----------#
def check(condition, message):
    if not condition:
        raise AssertionError(message)


def load_pixels(path):
    img = bpy.data.images.load(path)
    img.colorspace_settings.name = 'Non-Color'  # read the stored values, without conversion
    w, h = img.size
    px = np.array(img.pixels[:]).reshape(h, w, 4)
    bpy.data.images.remove(img)
    return px


def parse_args():
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    shape = args[0] if len(args) > 0 else 'S'
    mode = args[1] if len(args) > 1 else 'AP'
    fmt = args[2] if len(args) > 2 else 'PNG'
    out = args[3] if len(args) > 3 else tempfile.mkdtemp(prefix=f'scanrig_{shape}_{mode}_{fmt}_')
    return shape, mode, fmt, out


# ---------- Scene ----------#
def build_and_render(shape, mode, fmt, out):
    scanRigAddon.register()

    bpy.ops.object.scanrig_clean()
    bpy.ops.object.scanrig_settings()

    scene = bpy.context.scene
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 4
    scene.render.resolution_percentage = 5

    prop = scene.RenderPropertyGroup
    prop.domeShape = shape
    if shape == 'T':
        bpy.ops.object.scanrig_setup(trajectoryType=mode, nbFrames=NB_FRAMES, camDistance=CAM_DISTANCE,
                                     orbitElevation=ORBIT_ELEVATION, minElevation=MIN_ELEVATION,
                                     maxElevation=MAX_ELEVATION, nbTurns=2, randomSeed=3)
        if mode == 'CUSTOM':
            # Animate the camera by hand, as a user would
            cam = scene.objects['Camera_0']
            for frame, position in enumerate(CUSTOM_POSITIONS, start=1):
                cam.location = position
                cam.keyframe_insert(data_path='location', frame=frame)
            scene.frame_start, scene.frame_end = 1, len(CUSTOM_POSITIONS)
    else:
        bpy.ops.object.scanrig_setup(nbCamera=2, nbSegment=4, nbRing=3)

    bpy.ops.mesh.primitive_monkey_add(size=0.25)
    monkey = bpy.context.object
    monkey.pass_index = OBJECT_PASS_INDEX
    prop.bool_export_visp = True
    prop.bool_exif = True
    prop.outputFormat = 'OPEN_EXR' if fmt == 'OPEN_EXR' else 'PNG'
    prop.pngColorDepth = '16' if fmt == 'PNG16' else '8'
    prop.vispObject = monkey

    prop.rotAngle = ROT_ANGLE
    prop.stepDividerPhotometry = STEP_DIVIDER
    if shape == 'S':
        prop.renderMode = mode

    # The add-on writes next to the saved .blend file
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, 'test.blend'))
    bpy.ops.object.scanrig_render()

    return scene, os.path.join(out, prop.exportFolder)


def expected_counts(shape, mode, nb_cam):
    """ Return (number of images, number of distinct poses). """
    if shape == 'T':
        n = len(CUSTOM_POSITIONS) if mode == 'CUSTOM' else NB_FRAMES
        return n, n
    if shape != 'S':
        return nb_cam, nb_cam
    ambiant_steps = 360 // ROT_ANGLE
    photo_steps = 360 // (ROT_ANGLE * STEP_DIVIDER)
    images = poses = 0
    if 'A' in mode:
        images += nb_cam * ambiant_steps
        poses = nb_cam * ambiant_steps
    if 'P' in mode:
        images += nb_cam * photo_steps * NB_FLASHES
        poses = max(poses, nb_cam * photo_steps)
    return images, poses


# ---------- Checks ----------#
def check_images(img_dir, cameras, fmt):
    exr = fmt == 'OPEN_EXR'
    max_value = 1 if exr else 2 ** (16 if fmt == 'PNG16' else 8) - 1
    for img in cameras['images']:
        check(img['image'].endswith('.exr' if exr else '.png'), f"{img['image']}: wrong file format")
        check(img['image'] is not None, f"Missing beauty image for {img}")
        beauty = load_pixels(os.path.join(img_dir, img['image']))
        check(beauty[..., :3].max() > 0.1, f"{img['image']}: beauty image is black")
        check(beauty[0, 0, :3].max() < 0.02, f"{img['image']}: background is not black")

        check(sorted(img['passes']) == sorted(PASSES),
              f"{img['image']}: passes {sorted(img['passes'])} instead of {PASSES}")
        for p, f in img['passes'].items():
            px = load_pixels(os.path.join(img_dir, f))
            check(len(np.unique(px[..., 0].round(3))) > 1, f"{f}: pass image is uniform")

        # Object index: stored value = pass index
        id_px = load_pixels(os.path.join(img_dir, img['passes']['id']))
        stored_id = id_px[..., 0].max() * max_value
        check(abs(stored_id - OBJECT_PASS_INDEX) < 0.01,
              f"{img['passes']['id']}: object index stored as {stored_id} instead of {OBJECT_PASS_INDEX}")

        # Depth: metric in EXR, remapped (with gray levels) in PNG
        depth_px = load_pixels(os.path.join(img_dir, img['passes']['depth']))[..., 0]
        if exr:
            distance = np.linalg.norm(img['blender']['centre'])
            check(distance - 0.3 < depth_px.min() < distance,
                  f"{img['passes']['depth']}: nearest depth {depth_px.min():.3f} m, camera at {distance:.3f} m")
        else:
            check(len(np.unique(depth_px.round(3))) > 10,
                  f"{img['passes']['depth']}: depth map has almost no gray levels")

        # Normals: raw values, the background normal (0, 0, 0) is stored as 0.5 in PNG
        normal_px = load_pixels(os.path.join(img_dir, img['passes']['normal']))[..., :3]
        background = normal_px[0, 0]
        if exr:
            check(np.allclose(background, 0, atol=1e-6), f"{img['passes']['normal']}: background normal {background}")
            check(normal_px.min() < -0.1 and normal_px.max() <= 1.001,
                  f"{img['passes']['normal']}: normals not in [-1, 1]")
        else:
            check(np.allclose(background, 0.5, atol=1.0 / max_value),
                  f"{img['passes']['normal']}: background stored as {background} instead of 0.5 "
                  f"(color management applied to the data map?)")


def check_exif(img_dir, cameras):
    for img in cameras['images']:
        intr = cameras['intrinsics'][img['intrinsics_id']]
        inp = oiio.ImageInput.open(os.path.join(img_dir, img['image']))
        check(inp is not None, f"{img['image']}: cannot open with OpenImageIO")
        spec = inp.spec()
        inp.close()
        check(spec.getattribute('Make') == 'ScanRig', f"{img['image']}: EXIF Make missing")
        focal = spec.getattribute('Exif:FocalLength')
        check(focal is not None and abs(focal - intr['focal_length_mm']) < 1e-3,
              f"{img['image']}: EXIF focal length {focal} instead of {intr['focal_length_mm']}")
        x_res = spec.getattribute('Exif:FocalPlaneXResolution')
        sensor_width_mm = intr['width'] / x_res * 10 if x_res else None
        check(sensor_width_mm is not None and abs(sensor_width_mm - intr['sensor_width_mm']) < 1e-3,
              f"{img['image']}: sensor width from EXIF {sensor_width_mm} instead of {intr['sensor_width_mm']}")


def check_generic_json(cameras):
    for img in cameras['images']:
        intr = cameras['intrinsics'][img['intrinsics_id']]
        rot = np.array(img['rotation'])
        check(np.allclose(rot @ rot.T, np.eye(3), atol=1e-5), "rotation is not orthonormal")

        # The test object is at the origin: it must be in front of the camera
        # (OpenGL: -Z) and project close to the image centre.
        p = np.array(img['view_matrix']) @ np.array([0, 0, 0, 1])
        check(p[2] < 0, f"{img['image']}: origin behind the camera")
        u = intr['cx'] + intr['fx'] * p[0] / -p[2]
        v = intr['cy'] - intr['fy'] * p[1] / -p[2]
        check(abs(u - intr['cx']) < 1 and abs(v - intr['cy']) < 1,
              f"{img['image']}: origin projects to ({u:.1f}, {v:.1f}) instead of the centre")


def check_trajectory(cameras, mode):
    centres = [Vector(img['blender']['centre']) for img in cameras['images']]
    check([img['frame'] for img in cameras['images']] == list(range(1, len(centres) + 1)),
          "trajectory frames are not 1..N")
    if mode == 'CUSTOM':
        for c, expected in zip(centres, CUSTOM_POSITIONS):
            check((c - Vector(expected)).length < 1e-4, f"custom camera at {tuple(c)} instead of {expected}")
        return

    elevations = []
    for c in centres:
        check(abs(c.length - CAM_DISTANCE) < 1e-4, f"camera at distance {c.length:.4f} instead of {CAM_DISTANCE}")
        elevations.append(np.degrees(np.arcsin(c.z / c.length)))
    if mode == 'ORBIT':
        check(np.allclose(elevations, ORBIT_ELEVATION, atol=1e-3), f"orbit elevations {elevations}")
    else:
        check(min(elevations) >= MIN_ELEVATION - 1e-3 and max(elevations) <= MAX_ELEVATION + 1e-3,
              f"elevations {elevations} outside [{MIN_ELEVATION}, {MAX_ELEVATION}]")
    if mode == 'SPIRAL':
        check(abs(elevations[0] - MIN_ELEVATION) < 1e-3 and abs(elevations[-1] - MAX_ELEVATION) < 1e-3,
              "spiral does not go from the min to the max elevation")
    check(len({tuple(np.round(c, 4)) for c in centres}) == len(centres), "two images at the same position")


def check_visp(img_dir, cameras):
    """ The test object is at the origin with no rotation: cMo is the world-to-camera
    pose, its translation is the origin in the (computer vision) camera frame. """
    xml = open(os.path.join(img_dir, 'visp', 'camera.xml')).read()
    check('<px>' in xml and 'perspectiveProjWithoutDistortion' in xml, "camera.xml is incomplete")
    check(not any(f.endswith(('_vispdepth.exr',)) or '_vispdepth' in f for f in os.listdir(img_dir)),
          "temporary ViSP depth files left in the export folder")
    for index, img in enumerate(cameras['images'], start=1):
        # Same names and numbering as the ViSP tutorial reader (from 1, no gap)
        check(img['visp_image'] == os.path.join('visp', 'images', f"{index:04d}.jpg") and
              img['visp_depth'] == os.path.join('visp', 'depth', f"Image{index:04d}.exr") and
              img['visp_pose'] == os.path.join('visp', 'camera_poses', f"Camera_{index:03d}.txt"),
              f"ViSP file names of image {index}: {img['visp_image']}, {img['visp_depth']}, {img['visp_pose']}")

        jpg = oiio.ImageBuf(os.path.join(img_dir, img['visp_image']))
        check(jpg.nchannels == 3 and jpg.spec().format == oiio.UINT8, f"{img['visp_image']}: not an 8-bit RGB image")
        jpg_px = jpg.get_pixels(oiio.FLOAT)
        check(jpg_px.max() > 0.1, f"{img['visp_image']}: image is black")
        saturated = (jpg_px.min(axis=2) >= 0.999).mean()
        check(saturated < 0.01, f"{img['visp_image']}: {saturated:.1%} of white pixels (overexposed)")

        depth = oiio.ImageBuf(os.path.join(img_dir, img['visp_depth']))
        check(depth.nchannels == 3, f"{img['visp_depth']}: {depth.nchannels} channels instead of 3")
        z = depth.get_pixels(oiio.FLOAT)[..., 0]
        distance = np.linalg.norm(img['blender']['centre'])
        check(distance - 0.3 < z.min() < distance,
              f"{img['visp_depth']}: nearest depth {z.min():.3f} m, camera at {distance:.3f} m")

        c_m_o = np.loadtxt(os.path.join(img_dir, img['visp_pose']))
        check(c_m_o.shape == (4, 4), f"{img['visp_pose']}: not a 4x4 matrix")
        check(np.allclose(c_m_o[:3, :3] @ c_m_o[:3, :3].T, np.eye(3), atol=1e-5),
              f"{img['visp_pose']}: rotation is not orthonormal")
        t = c_m_o[:3, 3]
        distance = np.linalg.norm(img['blender']['centre'])
        check(abs(t[0]) < 1e-4 and abs(t[1]) < 1e-4 and abs(t[2] - distance) < 1e-4,
              f"{img['visp_pose']}: object at {t} in the camera frame instead of (0, 0, {distance:.3f})")


def check_sfm(sfm, nb_images, nb_poses):
    check(len(sfm['views']) == nb_images, f"{len(sfm['views'])} sfm views instead of {nb_images}")
    check(len(sfm['poses']) == nb_poses, f"{len(sfm['poses'])} sfm poses instead of {nb_poses}")

    intrinsics = {i['intrinsicId']: i for i in sfm['intrinsics']}
    poses = {p['poseId']: p['pose']['transform'] for p in sfm['poses']}
    for view in sfm['views']:
        check(os.path.isfile(view['path']), f"sfm view path does not exist: {view['path']}")
        intr = intrinsics[view['intrinsicId']]
        pose = poses[view['poseId']]

        # Computer vision convention: x_cam = R_c2w^T (X - C), camera looks along +Z
        r_c2w = np.array([float(x) for x in pose['rotation']]).reshape(3, 3)
        c = np.array([float(x) for x in pose['center']])
        x_cam = r_c2w.T @ (np.zeros(3) - c)
        check(x_cam[2] > 0, f"{view['path']}: origin behind the camera (sfm)")
        f = float(intr['pxFocalLength'])
        cx, cy = (float(x) for x in intr['principalPoint'])
        u, v = cx + f * x_cam[0] / x_cam[2], cy + f * x_cam[1] / x_cam[2]
        check(abs(u - cx) < 1 and abs(v - cy) < 1,
              f"{view['path']}: origin projects to ({u:.1f}, {v:.1f}) instead of the centre (sfm)")


# ---------- Main ----------#
def main():
    shape, mode, fmt, out = parse_args()
    os.makedirs(out, exist_ok=True)
    print(f"---------- ScanRig test: shape={shape} mode={mode} format={fmt} output={out} ----------")

    scene, img_dir = build_and_render(shape, mode, fmt, out)

    with open(os.path.join(img_dir, 'cameras.json')) as f:
        cameras = json.load(f)
    with open(os.path.join(img_dir, 'cameras.sfm')) as f:
        sfm = json.load(f)

    nb_images, nb_poses = expected_counts(shape, mode, scene.RenderPropertyGroup.nbCam)
    check(len(cameras['images']) == nb_images,
          f"{len(cameras['images'])} images in cameras.json instead of {nb_images}")
    check('pass_encoding' in cameras, "pass encoding missing from cameras.json")

    check_images(img_dir, cameras, fmt)
    check_exif(img_dir, cameras)
    check_generic_json(cameras)
    check_sfm(sfm, nb_images, nb_poses)
    check_visp(img_dir, cameras)
    if shape == 'T':
        check_trajectory(cameras, mode)

    print(f"---------- PASSED: shape={shape} mode={mode} format={fmt} ({nb_images} images, {nb_poses} poses) ----------")


main()
