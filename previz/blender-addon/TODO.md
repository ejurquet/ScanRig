<!-- omit in toc -->
# List of improvements to add

<!-- omit in toc -->
## Table of Contents

- [Done](#done)
- [EXIF metadata management](#exif-metadata-management)
- [Meshroom / AliceVision validation](#meshroom--alicevision-validation)
- [ViSP validation](#visp-validation)
- [Blender compatibility](#blender-compatibility)
- [Various improvements](#various-improvements)

#
## Done
* ~~Add EXIF information to the images or find a way to export the data.~~ The data is exported next to the renders (`scanRigAddon_export.py`):
    * `cameras.json`: intrinsics (focal length, sensor size, principal point) and pose of every image, in OpenGL conventions (described in its `conventions` block), plus the depth map range.
    * `cameras.sfm`: AliceVision SfMData with locked intrinsics and poses, and EXIF-like metadata (`Make`, `Model`, `Exif:FocalLength`...) on every view.
* ~~JSON file generation for OpenGL: export the calibration poses (camera positions and rotations) of the dome.~~ Done by `cameras.json` (`centre`, `rotation`, `view_matrix`).
* ~~Blender 5 compatibility~~: new compositor API (node group, File Output node, Math/Mix nodes, pass names), world background.
* ~~Configurable depth map range~~ (Near / Far in the panel).
* ~~Generate different trajectories of cameras around the object~~: *Trajectory* dome shape (orbit, spiral, sphere, random, custom animation), `scanRigAddon_trajectoryCreation.py`.
* ViSP export (object pose in the camera frame + camera.xml), as in the ViSP Blender tutorial.
* End-to-end tests: `tests/run_tests.sh` (see the readme).

#
## EXIF metadata management
* Write real EXIF tags inside the image files. Only needed for software that reads EXIF only: Meshroom can use `cameras.sfm` instead.
    * study OpenImageIO --> support EXIF + format .exr (https://sites.google.com/site/openimageio/home)
    https://openimageio.readthedocs.io/en/latest/pythonbindings.html
    * Check whether the `OpenImageIO` Python module is bundled with the Blender version used.
    * There isn't yet a standard for storing EXIF data in the OpenEXR format: prefer JPEG/TIFF/PNG for EXIF.
* If OpenImageIO is not installed, don't propose to use its format (*add export formats management in UI*).
* The output format is hard-coded to 8-bit PNG (`format = 'PNG'` in `scanRigAddon_render.py`): add a format choice (PNG / OpenEXR) in the UI.

#
## Meshroom / AliceVision validation
* Load `cameras.sfm` in Meshroom and check that the cameras are placed and oriented correctly (not tested yet).
    * The rotation is written assuming AliceVision stores the world-to-camera rotation column-major. If the cameras look flipped, transpose the rotation in `_write_sfm`.
    * The file uses the SfMData format version `1.0.0` (`pxFocalLength`, absolute `principalPoint`): check it loads with the AliceVision version used.
* Build a Meshroom pipeline that uses the known poses (e.g. skip feature matching / SfM and go to triangulation / meshing).

#
## ViSP validation
* Run the ViSP tracking tutorial on images rendered with the *Trajectory* shape (not tested with ViSP yet).
    * Check that `visp/camera.xml` is read by `vpXmlParserCamera`.
    * The ViSP tutorial expects the depth as OpenEXR (`depth/Image%04d.exr`, metric depth): it needs the OpenEXR output format (see EXIF section), our PNG depth map is remapped between Near and Far.
    * The tutorial reads `images/%04d.jpg` and `camera_poses/Camera_%03d.txt`: rename / convert the renders, or adapt the reader.
* The trajectory camera tracks the target with a Track To constraint: avoid elevations close to +/-90 degrees (the camera roll becomes unstable), the UI limits them to +/-85.

#
## Blender compatibility
* Test the add-on on Blender 3.x and 4.x (only tested on Blender 5.3).
* Blender 6.0 will remove `Scene.compositing_node_group` and `World.use_nodes` (deprecation warnings in 5.3): update `scanRigAddon_render.py` and `SettingsOperator` when it is released.

#
## Various improvements
* Normal and depth maps are saved with the scene color management (view transform) applied: check whether raw values are needed (`save_as_render`, or OpenEXR output).
#
