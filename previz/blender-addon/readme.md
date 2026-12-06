<!-- omit in toc -->
# ScanRig Previsualization with Blender

<!-- omit in toc -->
## Table of Contents

- [Prerequisites](#prerequisites)
- [How to install](#how-to-install)
- [How to use](#how-to-use)
  - [Example](#example)
- [Tests](#tests)

## Prerequisites

- You must have a version of Blender 2.8+ (tested up to Blender 5.3).
- You must have the archive *scanRigAddon.zip* somewhere on your hard drive.

## How to install

- Compress the *scanRigAddon* folder in .zip format
- Open Blender and go to *Edit/Preferences*.
- Go into the *Add-ons* tab and press the *Install...* button.
- Go into the directory containing the archive *scanRigAddon.zip*.
- Select the file and press *Install Add-on from File...*.
- You should see a new line inside the Add-ons viewer with *Generic: ScanRig Addon* as a title. You can read the description by pressing the little arrow and you must check the box to enable the add-on.
- Then you can click on the little hamburger menu on the bottom left and choose *Save Preferences*.
- Now, you can close the *Preferences* window.

## How to use

- Inside the 3D Viewer, you can see a sidebar menu on the right. If not, you can go into the *View* menu (on top of the viewer) and check *Sidebar*.
- Now, you can access to the *ScanRig* tab from this *Sidebar*.

There are several buttons you can play with.

- **Set Project Settings:** Set the Blender project to correspond to the FSCAM_CU135 specifications and to optimize the rendering (Cycles with GPU, etc). On the bottom left of the 3D Viewer, you should see a *Set Project Settings* window you can expand. Inside, you can control different render settings.
- **Clean The Scene:** Remove absolutely every object of the scene.
- **Setup The Scene:** Create cameras and lights to correspond to whichever ScanRig model is chosen in the <ins>Camera Dome Shape</ins> scroll menu above (*Sphere*, *Icosahedron*, *UV Sphere* or *Trajectory*). When you press this button, several options will appear.

  - With the ***Trajectory*** shape, a single camera (*Camera_0*) moves around the object and always aims at the *TrajectoryTarget* empty (world origin). It gets one location keyframe per image, so the trajectory can be previewed with the timeline. Trajectory types:
      - **Orbit:** a circle at a fixed elevation.
      - **Spiral:** several turns, from the minimum to the maximum elevation.
      - **Sphere:** points evenly spread around the object between the minimum and maximum elevations (Fibonacci sphere).
      - **Random:** random points between the minimum and maximum elevations (same seed = same trajectory).
      - **Custom:** animate *Camera_0* yourself (location keyframes); every frame of the scene frame range is rendered.

  -  On the bottom left of the 3D Viewer, you should see a *Setup The Scene* window you can expand. Inside, you can control the location of the elements.
  -  In the *ScanRig* panel, you can now define several more options:
        - The ***Photometry Management*** options (<ins>only used if the Camera Dome Shape is set to *Sphere*</ins>):
          - **Rotation Angle:** Angle (in degrees) separating the take of two consecutive pictures.
          - **Photometry Step Divider:** If 1, photometry will be done on each rotation step. If 2, it will be done one step out of 2, etc.
        - The ***Render Management*** options:
          - **Render mode:** Here, you can choose if you want to render only with Ambient lights, only with Flash lights (photometry) or with both.
          - Several tick boxes corresponding to the different types of image maps you want to render (*Albedo*, *Depth*, *Normal*, *Id* or *Basic* maps).
          - **Write EXIF:** Add EXIF metadata to the beauty images (*Make*, *Model*, focal length, 35 mm equivalent focal length, sensor size as focal plane resolution, image description). Standard EXIF in PNG; header attributes in OpenEXR (read by OpenImageIO based tools such as Meshroom). Only shown if the OpenImageIO Python module is available (bundled with recent Blender versions). The pixels are not modified.
          - **Format:** *PNG* (8 or 16 bit) or *OpenEXR*. The data maps (depth, normal, id) are saved with raw values (no view transform), the albedo in plain sRGB.
              - *PNG*: depth remapped between **Near** and **Far**, normals remapped to [0, 1], id stored as the object pass index.
              - *OpenEXR*: float images, metric depth, normals in [-1, 1], raw object pass index. Needed for the ViSP depth.
            The encoding of every map is described in the `pass_encoding` block of *cameras.json*.
          - **Export cameras JSON:** Write *cameras.json* in the export folder: intrinsics (focal length, sensor size, principal point) and pose (centre, rotation, view matrix) of every rendered image, in OpenGL conventions. The `conventions` block at the top of the file describes every field.
          - **Export Meshroom SfM:** Write *cameras.sfm* in the export folder: an AliceVision SfMData file with the known (locked) intrinsics and poses, to be used in Meshroom. Needs the *Beauty* render.
          - **Export ViSP poses:** Write a *visp* folder in the export folder, readable as is by the reader of the [ViSP Blender tutorial](https://visp-doc.inria.fr/doxygen/visp-3.2.0/tutorial-tracking-mb-generic-rgbd-Blender.html) (numbered from 1):
              - *images/NNNN.jpg*: color images (beauty render; OpenEXR renders are converted with the scene display transform). Needs the *Beauty* render and OpenImageIO.
              - *depth/ImageNNNN.exr*: metric depth (3-channel float OpenEXR), rendered whatever the chosen **Format**.
              - *camera_poses/Camera_NNN.txt*: pose of the chosen **Object** in the camera frame (cMo, 4x4 matrix). If no object is chosen, the world origin is used.
              - *camera.xml*: camera parameters (vpXmlParserCamera format).
          - **Start Render:** Start the rendering process. Please, make sure to open the console (on Windows, you can do it inside *Window/Toggle System Console* - on Linux/OSX, it is better to launch Blender directly with the terminal). When a camera will have completed its task, you will have to tell if you want to continue the process or not (with the console).

:construction: Before launching the render, you **have to save** the Blender file. If you do not, the script will crash because it needs the project to be saved somewhere to create a folder *img* next to it for saving the renders.

### Example

- Rotation Angle = 15
- Photometry Step Divider = 3
- Render mode = Ambient & Photometry
- Tickboxes: Depth & Basic

Result:

- Cameras will take 24 ambient lights pictures (one on each **15**° of the revolution).
- Cameras will take 6x8 photometry lights pictures (six (X, -X, Y, -Y, Z, -Z) on each **3**x**15**° of the revolution).
- Cameras will each time take a picture of the **Depth** map and a picture of the **Basic** map.

## Tests

End-to-end tests render a small scene for each dome shape (spinning arc in ambiant & photometry, icosahedron, UV sphere, and every trajectory type) and check the rendered images (beauty, albedo, depth, normal, id), the camera exports (`cameras.json`, `cameras.sfm`, ViSP poses) and the trajectories.

```
tests/run_tests.sh
```

Blender is looked for in `/Applications/Blender.app`, then in the `PATH`. Another executable can be given with the `BLENDER` environment variable. It takes a few seconds; the outputs and logs are written in a temporary folder printed at the start.
