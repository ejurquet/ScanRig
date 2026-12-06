import bpy
import math
import random

"""
Camera trajectory setup functions

A single camera (Camera_0) moves around the object: it gets one location
keyframe per image (frames 1 to N) and always aims at the 'TrajectoryTarget'
empty (at the world origin) with a Track To constraint.

Trajectory types:
    - ORBIT  : circle at a fixed elevation.
    - SPIRAL : several turns, going from the minimum to the maximum elevation.
    - SPHERE : points evenly spread on the sphere between the min and max elevations (Fibonacci sphere).
    - RANDOM : random points on the sphere between the min and max elevations (reproducible with the seed).
    - CUSTOM : no generated trajectory: animate Camera_0 yourself, the scene frame range is rendered.
"""

TARGET_NAME = "TrajectoryTarget"


# ---------- Trajectories ----------#
def _spherical(distance, azimuth, elevation):
    """ Point at the given distance, azimuth and elevation (radians) around the origin. """
    return (distance * math.cos(elevation) * math.cos(azimuth),
            distance * math.cos(elevation) * math.sin(azimuth),
            distance * math.sin(elevation))


def compute_positions(trajectory_type, nb_frames, distance, elevation, min_elevation, max_elevation,
                      nb_turns, seed):
    """ Compute the camera positions of a trajectory.

    Args:
        trajectory_type (str): ORBIT, SPIRAL, SPHERE or RANDOM
        nb_frames (int): number of positions
        distance (float): distance to the origin (in meters)
        elevation (float): elevation of the ORBIT trajectory (in degrees)
        min_elevation, max_elevation (float): elevation range of the other trajectories (in degrees)
        nb_turns (float): number of turns of the SPIRAL trajectory
        seed (int): random seed of the RANDOM trajectory

    Returns:
        list of (x, y, z) tuples
    """

    el_min, el_max = sorted((math.radians(min_elevation), math.radians(max_elevation)))
    positions = []

    if trajectory_type == 'ORBIT':
        for i in range(nb_frames):
            positions.append(_spherical(distance, 2 * math.pi * i / nb_frames, math.radians(elevation)))

    elif trajectory_type == 'SPIRAL':
        for i in range(nb_frames):
            t = i / (nb_frames - 1) if nb_frames > 1 else 0
            positions.append(_spherical(distance, 2 * math.pi * nb_turns * t,
                                        el_min + (el_max - el_min) * t))

    elif trajectory_type == 'SPHERE':
        # Fibonacci sphere restricted to the elevation band: the height is spread
        # uniformly (equal areas) and the azimuth turns by the golden angle.
        golden_angle = math.pi * (3 - math.sqrt(5))
        z_min, z_max = math.sin(el_min), math.sin(el_max)
        for i in range(nb_frames):
            z = z_min + (z_max - z_min) * (i + 0.5) / nb_frames
            positions.append(_spherical(distance, golden_angle * i, math.asin(z)))

    elif trajectory_type == 'RANDOM':
        rng = random.Random(seed)
        z_min, z_max = math.sin(el_min), math.sin(el_max)
        for _ in range(nb_frames):
            z = rng.uniform(z_min, z_max)
            positions.append(_spherical(distance, rng.uniform(0, 2 * math.pi), math.asin(z)))

    return positions


# ---------- Scene ----------#
def create(context, objet, cameras):
    """ Create a camera trajectory setup.

    Args:
        context : the scene context
        objet : self (the setup operator)
        cameras : camera collection

    Returns:
        int : number of cameras created (always 1)
    """

    scene = context.scene
    distance = objet.camDistance * objet.domeDistance

    #---------- Target ----------#
    target = bpy.data.objects.get(TARGET_NAME)
    if target is None:
        target = bpy.data.objects.new(TARGET_NAME, None)
        target.empty_display_type = 'SPHERE'
        target.empty_display_size = 0.05
        objet.linkToScanRigCollection(target)
    target.location = (0, 0, 0)

    #---------- Create cam ----------#
    cam = objet.createCam("Camera", 56)
    current_cam = objet.createCameraObj(context, "Camera_0", cam, (distance, 0, 0), (90, 0, 90))
    current_cam.parent = cameras

    # Always aim at the target, keeping the camera horizontal
    track = current_cam.constraints.new(type='TRACK_TO')
    track.target = target
    track.track_axis = 'TRACK_NEGATIVE_Z'
    track.up_axis = 'UP_Y'

    #---------- Trajectory ----------#
    if objet.trajectoryType != 'CUSTOM':
        positions = compute_positions(objet.trajectoryType, objet.nbFrames, distance,
                                      objet.orbitElevation, objet.minElevation, objet.maxElevation,
                                      objet.nbTurns, objet.randomSeed)
        for frame, position in enumerate(positions, start=1):
            current_cam.location = position
            current_cam.keyframe_insert(data_path='location', frame=frame)

        scene.frame_start = 1
        scene.frame_end = len(positions)
    scene.frame_set(scene.frame_start)

    #---------- Create Led light ----------#
    LedFront = objet.createLightObj(context, "LedFront", objet.createLedLight(
        "LedFront"), (0, -objet.ledDistance * objet.domeDistance, 0), (90, 0, 0))
    LedBack = objet.createLightObj(context, "LedBack", objet.createLedLight(
        "LedBack"), (0, objet.ledDistance * objet.domeDistance, 0), (-90, 0, 0))
    LedLeft = objet.createLightObj(context, "LedLeft", objet.createLedLight(
        "LedLeft"), (objet.ledDistance * objet.domeDistance, 0, 0), (0, 90, 0))
    LedRight = objet.createLightObj(context, "LedRight", objet.createLedLight(
        "LedRight"), (-objet.ledDistance * objet.domeDistance, 0, 0), (0, -90, 0))
    LedTop = objet.createLightObj(context, "LedTop", objet.createLedLight(
        "LedTop"), (0, 0, objet.ledDistance * objet.domeDistance), (0, 0, 0))
    LedBottom = objet.createLightObj(context, "LedBottom", objet.createLedLight(
        "LedBottom"), (0, 0, -objet.ledDistance * objet.domeDistance), (180, 0, 0))

    #---------- Rotate Led light ----------#
    ledLights = bpy.data.objects.new('LedLights', None)  # None for empty object
    ledLights.location = (0, 0, 0)
    ledLights.empty_display_type = 'PLAIN_AXES'

    objet.linkToScanRigCollection(ledLights)
    # Relinking
    LedFront.parent = LedBack.parent = LedLeft.parent = LedRight.parent = LedTop.parent = LedBottom.parent = ledLights
    ledLights.rotation_euler[2] = math.radians(objet.ledAngle)

    return 1
