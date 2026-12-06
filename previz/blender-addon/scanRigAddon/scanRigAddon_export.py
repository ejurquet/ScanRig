import os
import re
import json
import bpy
from mathutils import Matrix

# OpenImageIO is bundled with recent Blender versions: used to write EXIF metadata
try:
    import OpenImageIO as oiio
except ImportError:
    oiio = None

"""
Camera data export functions.

During a render, every rendered image is registered in a CameraExporter. At the
end of the render, the exporter writes:
    - cameras.json : generic JSON (OpenGL conventions), usable outside of Blender.
    - cameras.sfm  : AliceVision / Meshroom SfMData file with known intrinsics and poses.
    - visp/        : sequence readable by the ViSP Blender tutorial reader:
                     images/NNNN.jpg (color), depth/ImageNNNN.exr (metric depth),
                     camera_poses/Camera_NNN.txt (object pose in the camera frame, cMo)
                     and camera.xml (intrinsics). Numbered from 1.

Coordinate systems:
    - Blender world      : right-handed, Z up.
    - Blender camera     : looks along -Z, Y up, X right (same as the OpenGL camera).
    - OpenGL world       : right-handed, Y up  -> (x, y, z)_gl = (x, z, -y)_blender.
    - AliceVision camera : looks along +Z, Y down, X right (computer vision convention).
"""

# Blender world (Z up) -> OpenGL world (Y up)
BLENDER_TO_GL_WORLD = Matrix(((1, 0, 0),
                              (0, 0, 1),
                              (0, -1, 0)))

# Blender/OpenGL camera axes -> computer vision camera axes (flip Y and Z)
GL_TO_CV_CAMERA = Matrix(((1, 0, 0),
                          (0, -1, 0),
                          (0, 0, -1)))

PASSES = ['albedo', 'depth', 'normal', 'id']


# ---------- Helpers ----------#
def _matrix_to_list(m):
    return [[float(v) for v in row] for row in m]


def _render_size(scene):
    rdr = scene.render
    scale = rdr.resolution_percentage / 100.0
    return int(rdr.resolution_x * scale), int(rdr.resolution_y * scale)


def compute_intrinsics(scene, cam_data):
    """ Compute the pinhole intrinsics (in pixels) of a Blender camera.

    Args:
        scene : the scene (for the render resolution)
        cam_data (bpy.types.Camera): the camera data

    Returns:
        dict: width, height, fx, fy, cx, cy, focal length and sensor size in mm
    """

    rdr = scene.render
    width, height = _render_size(scene)
    aspect_x, aspect_y = rdr.pixel_aspect_x, rdr.pixel_aspect_y
    pixel_aspect_ratio = aspect_y / aspect_x

    # Sensor size along the fitted dimension (AUTO uses the sensor width)
    sensor_size_mm = cam_data.sensor_height if cam_data.sensor_fit == 'VERTICAL' else cam_data.sensor_width

    # Which image dimension the sensor size refers to
    sensor_fit = cam_data.sensor_fit
    if sensor_fit == 'AUTO':
        sensor_fit = 'HORIZONTAL' if aspect_x * width >= aspect_y * height else 'VERTICAL'
    view_fac_in_px = width if sensor_fit == 'HORIZONTAL' else pixel_aspect_ratio * height

    focal_mm = cam_data.lens
    fx = focal_mm / sensor_size_mm * view_fac_in_px
    fy = fx / pixel_aspect_ratio
    cx = width / 2.0 - cam_data.shift_x * view_fac_in_px
    cy = height / 2.0 + cam_data.shift_y * view_fac_in_px / pixel_aspect_ratio

    # Physical sensor size matching the full image
    sensor_width_mm = width * focal_mm / fx
    sensor_height_mm = height * focal_mm / fy

    return {
        'width': width,
        'height': height,
        'fx': fx,
        'fy': fy,
        'cx': cx,
        'cy': cy,
        'focal_length_mm': focal_mm,
        'sensor_width_mm': sensor_width_mm,
        'sensor_height_mm': sensor_height_mm,
    }


def _find_output(img_dir, img_name, suffix=''):
    """ Find a file written by the render ('<name><suffix>[frame].<ext>'). """
    pattern = re.compile(re.escape(img_name + suffix) + r'\d*\.\w+$')
    for f in sorted(os.listdir(img_dir)):
        if pattern.match(f):
            return f
    return None


def write_exif(path, intrinsics, maker, model, description):
    """ Add EXIF metadata (camera, focal length, sensor size) to a rendered image, in place.

    PNG and JPEG get standard EXIF tags; OpenEXR stores them as header attributes
    (read by OpenImageIO based tools such as AliceVision / Meshroom).

    Args:
        path (str): the image file
        intrinsics (dict): the camera intrinsics (see compute_intrinsics)
        maker, model, description (str): Make, Model and ImageDescription tags

    Returns:
        bool: True if the metadata was written
    """

    if oiio is None:
        return False

    buf = oiio.ImageBuf(path)
    if not buf.read(force=True):  # load the pixels before overwriting the file
        print(f"ScanRig EXIF: cannot read {path}: {buf.geterror()}")
        return False

    sensor_width_cm = intrinsics['sensor_width_mm'] / 10.0
    sensor_height_cm = intrinsics['sensor_height_mm'] / 10.0
    spec = buf.specmod()
    spec.attribute("Make", maker)
    spec.attribute("Model", model)
    spec.attribute("ImageDescription", description)
    spec.attribute("Software", "ScanRig Blender add-on")
    spec.attribute("Exif:FocalLength", float(intrinsics['focal_length_mm']))
    spec.attribute("Exif:FocalLengthIn35mmFilm",
                   int(round(intrinsics['focal_length_mm'] * 36.0 / intrinsics['sensor_width_mm'])))
    # Sensor size, as a focal plane resolution in pixels per centimeter
    spec.attribute("Exif:FocalPlaneXResolution", float(intrinsics['width'] / sensor_width_cm))
    spec.attribute("Exif:FocalPlaneYResolution", float(intrinsics['height'] / sensor_height_cm))
    spec.attribute("Exif:FocalPlaneResolutionUnit", 3)  # centimeters
    spec.attribute("Exif:PixelXDimension", int(intrinsics['width']))
    spec.attribute("Exif:PixelYDimension", int(intrinsics['height']))
    # Exact sensor width, read by AliceVision
    spec.attribute("AliceVision:SensorWidth", float(intrinsics['sensor_width_mm']))

    tmp_path = path + ".exif_tmp" + os.path.splitext(path)[1]
    if not buf.write(tmp_path):
        print(f"ScanRig EXIF: cannot write {path}: {buf.geterror()}")
        return False
    os.replace(tmp_path, path)
    return True


# ---------- Exporter ----------#
class CameraExporter:
    """ Collect the camera data of every rendered image and write the export files. """

    def __init__(self, img_dir, maker="ScanRig", model="Blender"):
        self.img_dir = img_dir
        self.maker = maker
        self.model = model
        self.images = []
        self.intrinsics = {}  # camera data name -> intrinsics dict
        self.pass_encoding = None  # how each image type is encoded, see set_output_format
        self.visp_object = None  # object whose pose is exported for ViSP (None = world origin)
        self.visp = False
        self.exif = False  # write EXIF metadata in the beauty images
        self.display_view = ("sRGB", "Standard")  # scene display transform, for the ViSP JPEG images

    def set_output_format(self, file_format, png_bits, depth_near, depth_far):
        """ Describe how the rendered images are encoded (written in cameras.json). """

        if file_format == 'OPEN_EXR':
            self.pass_encoding = {
                'format': 'OpenEXR',
                'beauty': 'half float RGBA, scene linear',
                'albedo': 'half float RGBA, scene linear (diffuse color pass)',
                'depth': 'float, depth in meters along the camera axis',
                'normal': 'float RGB, world space normal (Blender world, Z up) in [-1, 1]',
                'id': 'float, object pass index',
            }
        else:
            bits = int(png_bits)
            self.pass_encoding = {
                'format': f'PNG {bits} bit',
                'beauty': 'RGBA, sRGB with the scene view transform',
                'albedo': 'RGBA, sRGB (Standard view transform, diffuse color pass)',
                'depth': f'gray, raw values: value = (depth - near) / (far - near) clamped to [0, 1], '
                         f'depth in meters along the camera axis',
                'depth_near_m': depth_near,
                'depth_far_m': depth_far,
                'normal': 'RGB, raw values: value = normal * 0.5 + 0.5, world space normal (Blender world, Z up)',
                'id': f'gray, raw values: integer value = object pass index (0 to {2 ** bits - 1})',
            }

    def add(self, context, cam_obj, img_name, lighting=None, turntable_deg=None, frame=None):
        """ Register an image just rendered with the given camera.

        Args:
            context : the scene context
            cam_obj (bpy.types.Object): the camera object used for the render
            img_name (str): the image name (without extension) given to the render
            lighting (str): lighting description (ambiant, flash light name, ...)
            turntable_deg (int): rotation of the rig (in degrees) for this image
            frame (int): frame number for this image (moving camera)
        """

        context.view_layer.update()  # make sure matrix_world is up to date
        scene = context.scene
        self.display_view = (scene.display_settings.display_device, scene.view_settings.view_transform)

        cam_data = cam_obj.data
        if cam_data.name not in self.intrinsics:
            self.intrinsics[cam_data.name] = compute_intrinsics(scene, cam_data)

        # Camera to world, in Blender world coordinates (scale removed)
        loc, rot, _ = cam_obj.matrix_world.decompose()
        rot_c2w = rot.to_matrix()

        passes = {}
        for p in PASSES:
            f = _find_output(self.img_dir, img_name, '_' + p)
            if f:
                passes[p] = f

        match = re.search(r'(\d+)$', cam_obj.name)

        image = _find_output(self.img_dir, img_name)
        if self.exif and image is not None:
            description = f"{cam_obj.name}, lighting: {lighting}"
            if turntable_deg is not None:
                description += f", turntable: {turntable_deg} deg"
            if frame is not None:
                description += f", frame: {frame}"
            write_exif(os.path.join(self.img_dir, image), self.intrinsics[cam_data.name],
                       self.maker, f"{self.model} {cam_data.name}", description)

        # Object pose in world coordinates (scale removed), for ViSP
        if self.visp_object is not None:
            obj_loc, obj_rot, _ = self.visp_object.matrix_world.decompose()
            object_world = Matrix.Translation(obj_loc) @ obj_rot.to_matrix().to_4x4()
        else:
            object_world = Matrix.Identity(4)

        self.images.append({
            'image': image,
            'visp_depth': _find_output(self.img_dir, img_name, '_vispdepth'),
            'name': img_name,
            'camera_name': cam_obj.name,
            'camera_id': int(match.group(1)) if match else None,
            'intrinsics_id': cam_data.name,
            'lighting': lighting,
            'turntable_deg': turntable_deg,
            'frame': frame,
            'passes': passes,
            'center_blender': loc.copy(),
            'rotation_c2w_blender': rot_c2w.copy(),
            'object_world': object_world,
        })

    def write(self, generic_json=True, alicevision_sfm=True, visp=False):
        """ Write the export files. Returns the list of written file paths. """
        self.visp = visp
        written = []
        if visp:
            written.append(self._write_visp())
        if generic_json:
            written.append(self._write_generic_json())
        if alicevision_sfm:
            written.append(self._write_sfm())
        return written

    # - Generic JSON (OpenGL conventions)
    def _write_generic_json(self):
        images = []
        for i, img in enumerate(self.images):
            center_gl = BLENDER_TO_GL_WORLD @ img['center_blender']
            rot_c2w_gl = BLENDER_TO_GL_WORLD @ img['rotation_c2w_blender']

            # View matrix (world -> camera), ready to be used with OpenGL
            view = rot_c2w_gl.to_4x4()
            view.translation = center_gl
            view = view.inverted()

            images.append({
                'image': img['image'],
                'passes': img['passes'],
                'camera_id': img['camera_id'],
                'camera_name': img['camera_name'],
                'intrinsics_id': img['intrinsics_id'],
                'lighting': img['lighting'],
                'turntable_deg': img['turntable_deg'],
                'frame': img['frame'],
                'visp_pose': self._visp_pose_name(i) if self.visp else None,
                'visp_image': self._visp_image_name(i) if self.visp else None,
                'visp_depth': self._visp_depth_name(i) if self.visp else None,
                'centre': list(center_gl),
                'rotation': _matrix_to_list(rot_c2w_gl),
                'view_matrix': _matrix_to_list(view),
                'blender': {
                    'centre': list(img['center_blender']),
                    'rotation': _matrix_to_list(img['rotation_c2w_blender']),
                },
            })

        data = {
            'conventions': {
                'world': 'OpenGL: right-handed, Y up (x_gl, y_gl, z_gl) = (x_blender, z_blender, -y_blender), meters',
                'camera': 'OpenGL: looks along -Z, Y up, X right',
                'rotation': 'camera-to-world 3x3 rotation, row-major (columns are the camera axes in world coordinates)',
                'centre': 'camera centre in world coordinates',
                'view_matrix': 'world-to-camera 4x4 matrix, row-major (transpose it for glUniformMatrix4fv without transpose flag)',
                'intrinsics': 'pixels, origin at the top-left corner of the image',
                'blender': 'same pose in Blender world coordinates (Z up)',
            },
            'intrinsics': self.intrinsics,
            'images': images,
        }

        if self.pass_encoding:
            data['pass_encoding'] = self.pass_encoding

        path = os.path.join(self.img_dir, 'cameras.json')
        with open(path, 'w') as f:
            json.dump(data, f, indent=4)
        return path

    # - ViSP
    @staticmethod
    def _visp_pose_name(index):
        return os.path.join('visp', 'camera_poses', f"Camera_{index + 1:03d}.txt")

    @staticmethod
    def _visp_image_name(index):
        return os.path.join('visp', 'images', f"{index + 1:04d}.jpg")

    @staticmethod
    def _visp_depth_name(index):
        return os.path.join('visp', 'depth', f"Image{index + 1:04d}.exr")

    def _to_jpeg(self, src, dst):
        """ Convert a rendered image to an 8-bit JPEG.

        PNG renders already have the scene display transform applied. OpenEXR renders
        are scene linear: the scene display and view transform (e.g. sRGB / AgX) is applied,
        so the JPEG looks like the PNG render (the scene look and exposure are ignored).
        """
        buf = oiio.ImageBuf(src)
        if buf.nchannels > 3:
            buf = oiio.ImageBufAlgo.channels(buf, (0, 1, 2))
        if src.lower().endswith('.exr'):
            display, view = self.display_view
            converted = oiio.ImageBufAlgo.ociodisplay(buf, display, view, "Linear Rec.709")
            if converted.has_error:
                print(f"ScanRig ViSP: display transform {display} / {view} failed, plain sRGB used")
                converted = oiio.ImageBufAlgo.colorconvert(buf, "Linear Rec.709", "sRGB")
            buf = converted
        buf.specmod().attribute("compression", "jpeg:95")
        buf.set_write_format(oiio.UINT8)
        if not buf.write(dst):
            print(f"ScanRig ViSP: cannot write {dst}: {buf.geterror()}")

    def _write_visp(self):
        visp_dir = os.path.join(self.img_dir, 'visp')
        for sub in ('camera_poses', 'images', 'depth'):
            os.makedirs(os.path.join(visp_dir, sub), exist_ok=True)

        if oiio is None:
            print("ScanRig ViSP: OpenImageIO not available, images/*.jpg not written")
        for i, img in enumerate(self.images):
            # Color image, as JPEG
            if img['image'] is not None and oiio is not None:
                self._to_jpeg(os.path.join(self.img_dir, img['image']),
                              os.path.join(self.img_dir, self._visp_image_name(i)))
            # Metric depth
            if img['visp_depth'] is not None:
                os.replace(os.path.join(self.img_dir, img['visp_depth']),
                           os.path.join(self.img_dir, self._visp_depth_name(i)))

        # Object pose in the camera frame (computer vision camera axes), as in the
        # ViSP Blender tutorial: cMo = M * (camera world matrix)^-1 * (object world matrix)
        to_cv = GL_TO_CV_CAMERA.to_4x4()
        for i, img in enumerate(self.images):
            cam_world = Matrix.Translation(img['center_blender']) @ img['rotation_c2w_blender'].to_4x4()
            c_m_o = to_cv @ cam_world.inverted() @ img['object_world']
            with open(os.path.join(self.img_dir, self._visp_pose_name(i)), 'w') as f:
                for row in c_m_o:
                    f.write(' '.join(repr(float(v)) for v in row) + '\n')

        # Camera parameters (vpXmlParserCamera format, perspective model without distortion)
        lines = ['<?xml version="1.0"?>', '<root>']
        for name, intr in self.intrinsics.items():
            lines += ['  <camera>',
                      f'    <name>{name}</name>',
                      f"    <image_width>{intr['width']}</image_width>",
                      f"    <image_height>{intr['height']}</image_height>",
                      '    <model>',
                      '      <type>perspectiveProjWithoutDistortion</type>',
                      f"      <px>{intr['fx']!r}</px>",
                      f"      <py>{intr['fy']!r}</py>",
                      f"      <u0>{intr['cx']!r}</u0>",
                      f"      <v0>{intr['cy']!r}</v0>",
                      '    </model>',
                      '  </camera>']
        lines.append('</root>')
        path = os.path.join(visp_dir, 'camera.xml')
        with open(path, 'w') as f:
            f.write('\n'.join(lines) + '\n')
        return visp_dir

    # - AliceVision / Meshroom SfMData
    def _write_sfm(self):
        # AliceVision stores every value as a string
        def s(v):
            return f"{v:.10g}" if isinstance(v, float) else str(v)

        intrinsic_ids = {name: str(i + 1) for i, name in enumerate(self.intrinsics)}

        intrinsics = []
        for name, intr in self.intrinsics.items():
            intrinsics.append({
                'intrinsicId': intrinsic_ids[name],
                'width': s(intr['width']),
                'height': s(intr['height']),
                'sensorWidth': s(intr['sensor_width_mm']),
                'sensorHeight': s(intr['sensor_height_mm']),
                'serialNumber': f"{self.maker}_{self.model}_{name}",
                'type': 'pinhole',
                'initializationMode': 'calibrated',
                'pxInitialFocalLength': s(intr['fx']),
                'pxFocalLength': s(intr['fx']),
                'principalPoint': [s(intr['cx']), s(intr['cy'])],
                'distortionParams': [],
                'locked': '1',
            })

        views = []
        poses = []
        pose_ids = {}  # identical poses (e.g. same position, different lights) share one poseId
        for i, img in enumerate(self.images):
            if img['image'] is None:
                continue  # no beauty image for this render

            center = img['center_blender']
            rot_c2w_cv = img['rotation_c2w_blender'] @ GL_TO_CV_CAMERA

            pose_key = tuple(round(v, 6) for v in list(center) + [x for row in rot_c2w_cv for x in row])
            if pose_key not in pose_ids:
                pose_id = str(len(pose_ids) + 1)
                pose_ids[pose_key] = pose_id
                # AliceVision saves the world-to-camera rotation R column-major
                # (saveMatrix in sfmDataIO/jsonIO.hpp, x_cam = R (X - C) in Pose3.hpp),
                # which is the camera-to-world rotation written row-major.
                poses.append({
                    'poseId': pose_id,
                    'pose': {
                        'transform': {
                            'rotation': [s(x) for row in rot_c2w_cv for x in row],
                            'center': [s(v) for v in center],
                        },
                        'locked': '1',
                    },
                })

            intr = self.intrinsics[img['intrinsics_id']]
            focal_35mm = intr['focal_length_mm'] * 36.0 / intr['sensor_width_mm']
            view_id = str(i + 1)
            views.append({
                'viewId': view_id,
                'poseId': pose_ids[pose_key],
                'frameId': view_id,
                'intrinsicId': intrinsic_ids[img['intrinsics_id']],
                'path': os.path.join(self.img_dir, img['image']),
                'width': s(intr['width']),
                'height': s(intr['height']),
                'metadata': {
                    'Make': self.maker,
                    'Model': self.model,
                    'Exif:FocalLength': s(intr['focal_length_mm']),
                    'Exif:FocalLengthIn35mmFilm': s(focal_35mm),
                    'AliceVision:SensorWidth': s(intr['sensor_width_mm']),
                    'ScanRig:Camera': img['camera_name'],
                    'ScanRig:Lighting': str(img['lighting']),
                    'ScanRig:TurntableDeg': str(img['turntable_deg']),
                },
            })

        data = {
            'version': ['1', '0', '0'],
            'featuresFolders': [],
            'matchesFolders': [],
            'views': views,
            'intrinsics': intrinsics,
            'poses': poses,
        }

        path = os.path.join(self.img_dir, 'cameras.sfm')
        with open(path, 'w') as f:
            json.dump(data, f, indent=4)
        return path
