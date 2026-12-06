# ---------- Imports ----------#
import os
import bpy
import math

# Dome Creation functions imports
from scanRigAddon import scanRigAddon_icoCreation
from scanRigAddon import scanRigAddon_uvCreation
from scanRigAddon import scanRigAddon_sphereCreation
from scanRigAddon import scanRigAddon_trajectoryCreation
# Render functions import
from scanRigAddon import scanRigAddon_render
# Camera data export import
from scanRigAddon import scanRigAddon_export


# ---------- Class ----------#
class ScanRigPanel(bpy.types.Panel):
    bl_idname = 'SCANRIG_PT_ScanRig'
    bl_label = 'ScanRig Panel'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "ScanRig"

    def draw(self, context):
        layout = self.layout

        pan_col1 = layout.column()
        pan_col1.label(text="Scene Management")
        row = pan_col1.row()
        row.operator('object.scanrig_settings')
        row = pan_col1.row()
        row.operator('object.scanrig_clean')
        row = pan_col1.row()
        row.prop(context.scene.RenderPropertyGroup,
                 "domeShape")  # Dome shape parameter
        row = pan_col1.row()
        row.operator('object.scanrig_setup')

        layout.separator()

        domeShape = context.scene.RenderPropertyGroup.domeShape

        if context.scene.RenderPropertyGroup.renderReady:

            if domeShape == "S":
                pan_col2 = layout.column()
                pan_col2.label(text="Photometry Management")
                row = pan_col2.row()
                row.prop(context.scene.RenderPropertyGroup, "rotAngle")
                row = pan_col2.row()
                row.prop(context.scene.RenderPropertyGroup,
                         "stepDividerPhotometry")
                row = layout.row()

            layout.separator()

            pan_col3 = layout.column()
            pan_col3.label(text="Render Management")
            if domeShape == "S":
                row = pan_col3.row()
                row.prop(context.scene.RenderPropertyGroup, "renderMode")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_albedo")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_depth")
            if context.scene.RenderPropertyGroup.bool_depth and context.scene.RenderPropertyGroup.outputFormat == 'PNG':
                row = pan_col3.row()
                row.prop(context.scene.RenderPropertyGroup, "depthNear")
                row.prop(context.scene.RenderPropertyGroup, "depthFar")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_normal")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_id")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_beauty")
            if context.scene.RenderPropertyGroup.bool_beauty:
                row = pan_col3.row()
                if scanRigAddon_export.oiio is not None:
                    row.prop(context.scene.RenderPropertyGroup, "bool_exif")
                else:
                    row.label(text="EXIF: OpenImageIO not available")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "outputFormat")
            if context.scene.RenderPropertyGroup.outputFormat == 'PNG':
                row.prop(context.scene.RenderPropertyGroup, "pngColorDepth", text="")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "exportFolder")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_export_json")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_export_sfm")
            row = pan_col3.row()
            row.prop(context.scene.RenderPropertyGroup, "bool_export_visp")
            if context.scene.RenderPropertyGroup.bool_export_visp:
                row = pan_col3.row()
                row.prop(context.scene.RenderPropertyGroup, "vispObject")
            row = pan_col3.row()
            row.operator('object.scanrig_render')
        else:
            row = layout.row()
            row.label(text="Render not ready")


# ---------- Clear scene ----------#
class CleanSceneOperator(bpy.types.Operator):
    bl_idname = "object.scanrig_clean"
    bl_label = "Clean The Scene"
    bl_description = "Clean completely the scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):

        # Clean the whole scene
        for o in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
        for c in bpy.data.cameras:
            bpy.data.cameras.remove(c, do_unlink=True)
        for l in bpy.data.lights:
            bpy.data.lights.remove(l, do_unlink=True)
        for c in bpy.data.collections:
            bpy.data.collections.remove(c, do_unlink=True)

        context.scene.RenderPropertyGroup.renderReady = False

        return {'FINISHED'}


# ---------- Project settings ----------#
class SettingsOperator(bpy.types.Operator):
    bl_idname = "object.scanrig_settings"
    bl_label = "Set Project Settings"
    bl_description = "Set the project settings corresponding to the FSCAM_CU135 cameras"
    bl_options = {'REGISTER', 'UNDO'}

    if bpy.app.version < (3, 0, 0):
        tileSize: bpy.props.IntProperty(name="Tiles Size", description="Size of the rendering tiles", default=256,
                                        min=64, max=1024, step=32)
    renderSamplesNumber: bpy.props.IntProperty(name="Samples", description="Number of samples for rendering",
                                               default=128, min=16, max=1024, step=16)

    def execute(self, context):

        # Useful variables
        rdr = context.scene.render
        cle = context.scene.cycles

        rdr.engine = 'CYCLES'
        cle.device = 'GPU'
        cle.samples = self.renderSamplesNumber
        cle.caustics_reflective = False
        cle.caustics_refractive = False

        rdr.resolution_x = 4208
        rdr.resolution_y = 3120

        if bpy.app.version < (3, 0, 0):
            rdr.tile_x = self.tileSize
            rdr.tile_y = self.tileSize

        # World settings
        world = context.scene.world
        world.color = (0, 0, 0)
        if bpy.app.version < (5, 0, 0):
            world.use_nodes = False
        elif world.node_tree is not None:
            # Blender 5.0+: worlds always use nodes, make the background black
            for node in world.node_tree.nodes:
                if node.bl_idname == 'ShaderNodeBackground':
                    node.inputs['Color'].default_value = (0, 0, 0, 1)

        return {'FINISHED'}


# ---------- Settings for setting up the ScanRig model ----------#
class SetupOperator(bpy.types.Operator):
    bl_idname = "object.scanrig_setup"
    bl_label = "Setup The Scene"
    bl_description = "Create cameras and lights to reproduce a ScanRig model"
    bl_options = {'REGISTER', 'UNDO'}

    camDistance: bpy.props.FloatProperty(name="Camera Distance",
                                         description="Distance (in meters) from the center of the world", default=0.5,
                                         min=0.1, max=1)  # In meters
    flashDistance: bpy.props.FloatProperty(name="Flash Distance",
                                           description="Distance (in meters) from the center of the world", default=1,
                                           min=0.1, max=2)  # In meters
    ledDistance: bpy.props.FloatProperty(name="Led Distance",
                                         description="Distance (in meters) from the center of the world", default=1,
                                         min=0.1, max=2)  # In meters
    ledAngle: bpy.props.FloatProperty(name="Led Angle", description="Angle (in degrees) around the center of the world",
                                      default=37.5, min=0, max=45)  # In degrees

    nbCamera: bpy.props.IntProperty(name="Number of Cameras", description="Number of cameras on one slice", default=3,
                                    min=1, max=25, step=1)
    startAngle: bpy.props.FloatProperty(name="Starting Angle", description="Angle of start for the column of cameras",
                                        default=-30, min=-80, max=80)
    stopAngle: bpy.props.FloatProperty(name="Stopping Angle", description="Stopping angle for the column of cameras",
                                       default=30, min=-80, max=80)

    # - Icosahedron
    nbSubdiv: bpy.props.IntProperty(name="Number of Subdivisions", description="Number of dome shape's subdivisions",
                                    default=1, min=1, max=3, step=1)

    # - UV Sphere
    nbSegment: bpy.props.IntProperty(name="Number of segments", description="Number of sphere's rings", default=16,
                                     min=3, max=32, step=1)
    nbRing: bpy.props.IntProperty(name="Number of rings", description="Number of sphere's rings", default=8, min=3,
                                  max=16, step=1)

    # - Trajectory
    trajectoryType: bpy.props.EnumProperty(name="Trajectory", description="Shape of the camera trajectory",
                                           items=[
                                               ('ORBIT', 'Orbit', 'Circle around the object at a fixed elevation'),
                                               ('SPIRAL', 'Spiral',
                                                'Several turns, from the minimum to the maximum elevation'),
                                               ('SPHERE', 'Sphere',
                                                'Points evenly spread around the object (Fibonacci sphere)'),
                                               ('RANDOM', 'Random', 'Random points around the object'),
                                               ('CUSTOM', 'Custom',
                                                'Animate Camera_0 yourself: the scene frame range is rendered')
                                           ], default='ORBIT')
    nbFrames: bpy.props.IntProperty(name="Number of Images", description="Number of images along the trajectory",
                                    default=36, min=1, max=1000)
    orbitElevation: bpy.props.FloatProperty(name="Elevation", description="Elevation (in degrees) of the orbit",
                                            default=20, min=-85, max=85)
    minElevation: bpy.props.FloatProperty(name="Min Elevation", description="Lowest elevation (in degrees)",
                                          default=-20, min=-85, max=85)
    maxElevation: bpy.props.FloatProperty(name="Max Elevation", description="Highest elevation (in degrees)",
                                          default=60, min=-85, max=85)
    nbTurns: bpy.props.FloatProperty(name="Number of Turns", description="Number of turns of the spiral",
                                     default=3, min=0.1, max=50)
    randomSeed: bpy.props.IntProperty(name="Seed", description="Random seed (same seed = same trajectory)",
                                      default=0, min=0)

    # - Dome distance (original value at 1)
    domeDistance: bpy.props.FloatProperty(name="Dome Distance",
                                          description="Distance (in meters) from the center of the world", default=1,
                                          min=0, max=10)  # In meters

    def execute(self, context):
        # Create our collection if needed
        if bpy.data.collections.get("ScanRigCollection") is None:
            ScanRigCollection = bpy.data.collections.new("ScanRigCollection")
            context.scene.collection.children.link(ScanRigCollection)

        # Delete objects in our collection
        for o in bpy.data.collections.get("ScanRigCollection").objects:
            bpy.data.objects.remove(o, do_unlink=True)

        # Creating cameras collection
        cameras = bpy.data.objects.new(
            'Cameras', None)  # None for empty object
        cameras.location = (0, 0, 0)
        cameras.empty_display_type = 'PLAIN_AXES'
        self.linkToScanRigCollection(cameras)

        domeShape = context.scene.RenderPropertyGroup.domeShape

        if domeShape == "I":
            # Create icosahedron
            nbCameras = scanRigAddon_icoCreation.create(context, self, cameras)
            context.scene.RenderPropertyGroup.nbCam = nbCameras

        elif domeShape == "U":
            # Create UV sphere
            nbCameras = scanRigAddon_uvCreation.create(context, self, cameras)
            context.scene.RenderPropertyGroup.nbCam = nbCameras

        elif domeShape == "S":
            # Create arc within a sphere
            scanRigAddon_sphereCreation.create(context, self, cameras)
            context.scene.RenderPropertyGroup.nbCam = self.nbCamera

        elif domeShape == "T":
            # Create a moving camera
            nbCameras = scanRigAddon_trajectoryCreation.create(context, self, cameras)
            context.scene.RenderPropertyGroup.nbCam = nbCameras

        context.scene.RenderPropertyGroup.renderReady = True  # Set rendering Ready

        return {'FINISHED'}

    def draw(self, context):
        layout = self.layout

        if context.object is not None:

            domeShape = context.scene.RenderPropertyGroup.domeShape

            col1 = layout.column()
            col1.label(text="Setup Management")

            row = col1.row()
            row.prop(self, "ledDistance")
            row = col1.row()
            row.prop(self, "ledAngle")

            if domeShape == "S":
                row = col1.row()
                row.prop(self, "flashDistance")

                col2 = layout.column()
                col2.label(text="Slice Camera Management")

                row = col2.row()
                row.prop(self, "nbCamera")
                row = col2.row()
                row.prop(self, "camDistance")
                row = col2.row()
                row.prop(self, "startAngle")
                row = col2.row()
                row.prop(self, "stopAngle")

            if domeShape == "I":
                col2 = layout.column()
                col2.label(text="Subdivision Management")

                row = col2.row()
                row.prop(self, "nbSubdiv")

            if domeShape == "U":
                col2 = layout.column()
                col2.label(text="Segments and Rings Management")

                row = col2.row()
                row.prop(self, "nbSegment")
                row = col2.row()
                row.prop(self, "nbRing")

            if domeShape == "T":
                col2 = layout.column()
                col2.label(text="Trajectory Management")

                row = col2.row()
                row.prop(self, "trajectoryType")
                row = col2.row()
                row.prop(self, "camDistance")
                if self.trajectoryType != 'CUSTOM':
                    row = col2.row()
                    row.prop(self, "nbFrames")
                if self.trajectoryType == 'ORBIT':
                    row = col2.row()
                    row.prop(self, "orbitElevation")
                if self.trajectoryType in ('SPIRAL', 'SPHERE', 'RANDOM'):
                    row = col2.row()
                    row.prop(self, "minElevation")
                    row.prop(self, "maxElevation")
                if self.trajectoryType == 'SPIRAL':
                    row = col2.row()
                    row.prop(self, "nbTurns")
                if self.trajectoryType == 'RANDOM':
                    row = col2.row()
                    row.prop(self, "randomSeed")
                if self.trajectoryType == 'CUSTOM':
                    row = col2.row()
                    row.label(text="Animate Camera_0, the frame range is rendered")

            col3 = layout.column()
            col3.label(text="Dome Management")

            row = col3.row()
            row.prop(self, "domeDistance")

    def linkToScanRigCollection(self, obj):
        bpy.data.collections['ScanRigCollection'].objects.link(
            obj)  # Link to our collection

    def createCam(self, name, fov):
        cam = bpy.data.cameras.new(name)
        cam.lens_unit = 'FOV'
        cam.angle = math.radians(fov)
        return cam

    def createCameraObj(self, context, name, cam, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
        radiansRot = tuple([math.radians(a)
                           for a in rot])  # Convert angles to radians
        obj = bpy.data.objects.new(name, cam)
        obj.location = loc
        obj.rotation_euler = radiansRot
        # Nothing changes but it is easier to read in the 3D Viewer like this
        obj.scale = (0.2, 0.2, 0.2)

        self.linkToScanRigCollection(obj)

        # Move origin (could be improved)
        active = context.view_layer.objects.active
        context.view_layer.objects.active = obj
        bpy.ops.object.origin_set(type='GEOMETRY_ORIGIN', center='MEDIAN')
        context.view_layer.objects.active = active

        return obj

    def createLight(self, name, type, radius):
        light = bpy.data.lights.new(name, type)
        light.shadow_soft_size = radius * 0.25

        return light

    def createLightObj(self, context, name, light, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
        radiansRot = tuple([math.radians(a)
                           for a in rot])  # Convert angles to radians

        obj = bpy.data.objects.new(name, light)  # Set object settings
        obj.location = loc
        obj.rotation_euler = radiansRot

        self.linkToScanRigCollection(obj)
        return obj

    def createFlashLight(self, name):
        return self.createLight(name, 'POINT', 4)

    def createLedLight(self, name):
        return self.createLight(name, 'AREA', 3)


# ---------- Scene Properties ----------#
class RenderPropertyGroup(bpy.types.PropertyGroup):
    renderReady: bpy.props.BoolProperty(name="Toggle Option")
    renderMode: bpy.props.EnumProperty(name='Render mode', description='Choose render mode',
                                       items={
                                           ('A', 'Ambient',
                                            'Render with ambient lights only'),
                                           ('P', 'Photometry',
                                            'Render with Photometry lights only'),
                                           ('AP', 'Ambient & Photometry',
                                            'Render full light setup')
                                       }, default='A')
    rotAngle: bpy.props.IntProperty(name="Rotation Angle",
                                    description="Angle (in degrees) separating the take of two consecutive pictures",
                                    default=15, min=15, max=180, step=15)  # In degrees
    stepDividerPhotometry: bpy.props.IntProperty(name="Photometry Step Divider",
                                                 description="If 1, photometry will be done on each rotation step. If 2, it will be done one step out of 2, etc",
                                                 default=3, min=1, max=12, step=1)
    nbCam: bpy.props.IntProperty()
    exportFolder: bpy.props.StringProperty(
        name="Export Folder", description="Relative export folder", default="img")

    # Render map type management
    bool_albedo: bpy.props.BoolProperty(name="Albedo",
                                        description="Render albedo map",
                                        default=True)
    bool_depth: bpy.props.BoolProperty(name="Depth",
                                       description="Render depth map",
                                       default=True)
    outputFormat: bpy.props.EnumProperty(name="Format", description="Image format of the renders",
                                         items=[
                                             ('PNG', 'PNG',
                                              'PNG images. Depth is remapped between Near and Far, normals to [0, 1]'),
                                             ('OPEN_EXR', 'OpenEXR',
                                              'Float images: metric depth, normals in [-1, 1], raw object index')
                                         ], default='PNG')
    pngColorDepth: bpy.props.EnumProperty(name="PNG Bit Depth", description="Bits per channel of the PNG images",
                                          items=[('8', '8 bit', '8 bits per channel'),
                                                 ('16', '16 bit', '16 bits per channel')],
                                          default='8')
    depthNear: bpy.props.FloatProperty(name="Near",
                                       description="Depth (in meters) mapped to black in the depth map",
                                       default=0.2, min=0, max=100, unit='LENGTH')
    depthFar: bpy.props.FloatProperty(name="Far",
                                      description="Depth (in meters) mapped to white in the depth map",
                                      default=1.0, min=0.001, max=100, unit='LENGTH')
    bool_normal: bpy.props.BoolProperty(name="Normal",
                                        description="Render normal map",
                                        default=True)
    bool_id: bpy.props.BoolProperty(name="Id",
                                    description="Render id map",
                                    default=True)
    bool_beauty: bpy.props.BoolProperty(name="Beauty",
                                        description="Beauty render",
                                        default=True)

    # Camera data export management
    bool_exif: bpy.props.BoolProperty(name="Write EXIF",
                                      description="Write EXIF metadata (camera, focal length, sensor size) in the beauty images. Needs OpenImageIO (bundled with recent Blender versions)",
                                      default=True)
    bool_export_json: bpy.props.BoolProperty(name="Export cameras JSON",
                                             description="Write cameras.json (intrinsics and poses, OpenGL conventions) in the export folder",
                                             default=True)
    bool_export_sfm: bpy.props.BoolProperty(name="Export Meshroom SfM",
                                            description="Write cameras.sfm (AliceVision SfMData with known intrinsics and poses) in the export folder. Needs the Beauty render",
                                            default=True)
    bool_export_visp: bpy.props.BoolProperty(name="Export ViSP poses",
                                             description="Write a visp folder readable by the ViSP Blender tutorial: color images (JPEG), metric depth (OpenEXR), object pose in the camera frame (cMo) and camera parameters",
                                             default=False)
    vispObject: bpy.props.PointerProperty(name="Object", type=bpy.types.Object,
                                          description="Object whose pose is exported for ViSP. If empty, the world origin is used")

    # Dome shape management
    domeShape: bpy.props.EnumProperty(name='Camera Dome Shape', description='Choose the shape of the camera dome',
                                      items={
                                          ('S', 'Spinning Arc',
                                           'Place the cameras along an arc of a sphere'),
                                          ('I', 'Icosahedron',
                                           'Place the cameras along the vertices of an Icosahedron'),
                                          ('U', 'UV Sphere',
                                           'Place the cameras along the vertices of an UV Sphere'),
                                          ('T', 'Trajectory',
                                           'Move one camera along a trajectory around the object')
                                      }, default='S')


class RenderOperator(bpy.types.Operator):
    bl_idname = "object.scanrig_render"
    bl_label = "Start Render"
    bl_description = "Start render with the set parameters. Please, open the console to be able to follow the rendering. When a camera has done its work, it will ask you if you want to continue or not"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.scene.RenderPropertyGroup.renderReady == True

    def execute(self, context):

        # Get the img folder path
        filePath = bpy.data.filepath
        curDir = os.path.dirname(filePath)
        imgDir = os.path.join(
            curDir, context.scene.RenderPropertyGroup.exportFolder)

        # Create the img folder if it does not exist
        os.makedirs(imgDir, exist_ok=True)

        # Get the dome shape
        domeShape = context.scene.RenderPropertyGroup.domeShape

        # ----------- GET OBJECTS -----------#

        origin = bpy.context.scene.objects['Cameras']

        camerasObjs = [context.scene.objects[f'Camera_{nCam}'] for nCam in
                       range(context.scene.RenderPropertyGroup.nbCam)]
        ledLightsObjs = [context.scene.objects['LedFront'], context.scene.objects['LedBack'],
                         context.scene.objects['LedLeft'], context.scene.objects['LedRight'],
                         context.scene.objects['LedTop'], context.scene.objects['LedBottom']]
        if domeShape == 'S':
            flashLightsObjs = [context.scene.objects['FlashFront'], context.scene.objects['FlashBack'],
                               context.scene.objects['FlashLeft'], context.scene.objects['FlashRight'],
                               context.scene.objects['FlashTop'], context.scene.objects['FlashBottom']]

        renderProp = context.scene.RenderPropertyGroup
        exporter = scanRigAddon_export.CameraExporter(imgDir)
        exporter.visp_object = renderProp.vispObject
        exporter.exif = renderProp.bool_exif and scanRigAddon_export.oiio is not None
        exporter.set_output_format(renderProp.outputFormat, renderProp.pngColorDepth,
                                   renderProp.depthNear, renderProp.depthFar)

        print("---------- Rendering start ----------")

        # ----------- PRE-RENDER -----------#
        origin.rotation_euler[2] = 0

        if domeShape == "S":
            # Get render settings
            rotAngle = context.scene.RenderPropertyGroup.rotAngle
            renderMode = context.scene.RenderPropertyGroup.renderMode
            stepDividerPhotometry = context.scene.RenderPropertyGroup.stepDividerPhotometry

            # Turn off all lights
            for light in flashLightsObjs:
                light.data.energy = 0
            for light in ledLightsObjs:
                light.data.energy = 0

            for cam in camerasObjs:
                context.scene.camera = cam

                # ----------- AMBIENT RENDER -----------#
                if renderMode == 'A' or renderMode == 'AP':
                    for light in ledLightsObjs:
                        light.data.energy = 15

                    for step in range(0, int(360 / rotAngle)):
                        origin.rotation_euler[2] = math.radians(
                            step * rotAngle)  # Rotate the origin on each step of the process

                        angle = int(round(math.degrees(origin.rotation_euler[2])))
                        imgName = f"{cam.name}_{angle}_ambiant"
                        scanRigAddon_render.render(context, imgDir, imgName)
                        exporter.add(context, cam, imgName,
                                     lighting='ambiant', turntable_deg=angle)

                    for light in ledLightsObjs:
                        light.data.energy = 0

                # ----------- PHOTOMETRY RENDER -----------#
                if renderMode == 'P' or renderMode == 'AP':

                    for step in range(0, int(360 / (rotAngle * stepDividerPhotometry))):
                        origin.rotation_euler[2] = math.radians(
                            step * rotAngle * stepDividerPhotometry)  # Rotate the origin on each step of the process
                        for light in flashLightsObjs:
                            light.data.energy = 100

                            angle = int(round(math.degrees(origin.rotation_euler[2])))
                            imgName = f"{cam.name}_{angle}_{light.name}"
                            scanRigAddon_render.render(context, imgDir, imgName)
                            exporter.add(context, cam, imgName,
                                         lighting=light.name, turntable_deg=angle)

                            light.data.energy = 0

        elif domeShape == "T":
            # ----------- TRAJECTORY RENDER -----------#
            scene = context.scene
            cam = camerasObjs[0]
            scene.camera = cam

            for light in ledLightsObjs:
                light.data.energy = 15

            for frame in range(scene.frame_start, scene.frame_end + 1):
                scene.frame_set(frame)
                imgName = f"{cam.name}_frame{frame:04d}_ambiant"
                scanRigAddon_render.render(context, imgDir, imgName)
                exporter.add(context, cam, imgName,
                             lighting='ambiant', frame=frame)

            for light in ledLightsObjs:
                light.data.energy = 0

        else:
            for light in ledLightsObjs:
                light.data.energy = 15

            for cam in camerasObjs:
                context.scene.camera = cam

                scanRigAddon_render.render(context, imgDir, f"{cam.name}")
                exporter.add(context, cam, f"{cam.name}", lighting='ambiant')

            for light in ledLightsObjs:
                light.data.energy = 0

        # ----------- CAMERA DATA EXPORT -----------#
        if renderProp.bool_export_visp and not renderProp.bool_beauty:
            self.report({'WARNING'},
                        "ViSP export: no color images (images/*.jpg) without the Beauty render")
        if renderProp.bool_export_sfm and not renderProp.bool_beauty:
            self.report({'WARNING'},
                        "Meshroom SfM export skipped: it needs the Beauty render")
        written = exporter.write(generic_json=renderProp.bool_export_json,
                                 alicevision_sfm=renderProp.bool_export_sfm and renderProp.bool_beauty,
                                 visp=renderProp.bool_export_visp)
        for path in written:
            print(f"Camera data exported to {path}")

        return {'FINISHED'}

    # def __breakMessage(self):
    #         doContinue = int(input("Do you want to continue to render with the other cameras? YES = 1 / NO = 0\n"))
    #         if doContinue == 0:
    #             raise Exception()


classes = [ScanRigPanel, CleanSceneOperator, SettingsOperator,
           SetupOperator, RenderPropertyGroup, RenderOperator]


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.RenderPropertyGroup = bpy.props.PointerProperty(
        type=RenderPropertyGroup)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.RenderPropertyGroup


if __name__ == "__main__":
    register()
