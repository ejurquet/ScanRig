import os
import bpy

"""
Render functions

The compositor Python API changed a lot in Blender 5.0 (node group instead of
scene.node_tree, new File Output node, generic Math/Mix nodes, renamed passes).
The helpers below detect which API is available and use it, so the same code
runs on Blender 2.8x to 5.x.
"""


# ---------- Compositor compatibility helpers ----------#
def _get_compositor_tree(scene):
    """ Return the scene compositor node tree, creating it if needed. """

    if hasattr(scene, 'node_tree'):  # Blender < 5.0
        scene.use_nodes = True
        return scene.node_tree

    # Blender 5.0+: the compositor is a node group assigned to the scene
    tree = scene.compositing_node_group
    if tree is None:
        tree = bpy.data.node_groups.new(
            "ScanRig Compositing", 'CompositorNodeTree')
        scene.compositing_node_group = tree
    return tree


def _new_node(nodes, *types):
    """ Create a node with the first type available in this Blender version. """

    for t in types:
        try:
            return nodes.new(type=t)
        except RuntimeError:
            continue
    raise RuntimeError(f"None of the node types {types} is available")


def _pass_output(render_layers, *names):
    """ Return the render layer output, trying every name a pass had across versions. """

    for name in names:
        if name in render_layers.outputs:
            return render_layers.outputs[name]
    raise KeyError(
        f"Render pass {names[0]} not found. Is the render engine set to Cycles?")


def _new_file_output(nodes, label, img_dir, img_name, suffix, socket_type, file_format):
    """ Create a File Output node writing '<img_dir>/<img_name><suffix>'.

    Returns:
        (node, input socket) : the node and the socket to link the image to
    """

    node = nodes.new(type="CompositorNodeOutputFile")
    node.label = label

    if hasattr(node, 'file_slots'):  # Blender < 5.0
        node.base_path = ''
        node.file_slots[0].use_node_format = True
        node.file_slots[0].path = os.path.join(img_dir, img_name) + suffix
    else:  # Blender 5.0+
        node.format.media_type = 'IMAGE'
        node.directory = img_dir
        node.file_name = img_name
        node.file_output_items.new(socket_type, suffix)

    node.format.file_format = file_format
    return node, node.inputs[0]


def _remap_normal(nodes, links, normal, output):
    """ Link normal * 0.5 + 0.5 (from [-1, 1] to [0, 1]) to the output socket. """

    scale_node = _new_node(nodes, 'CompositorNodeMixRGB', 'ShaderNodeVectorMath')
    if scale_node.bl_idname == 'CompositorNodeMixRGB':  # Blender < 5.0
        scale_node.blend_type = 'MULTIPLY'
        scale_node.inputs[2].default_value = (0.5, 0.5, 0.5, 1)
        links.new(normal, scale_node.inputs[1])

        bias_node = nodes.new(type="CompositorNodeMixRGB")
        bias_node.blend_type = 'ADD'
        bias_node.inputs[2].default_value = (0.5, 0.5, 0.5, 0)
        links.new(scale_node.outputs[0], bias_node.inputs[1])
        links.new(bias_node.outputs[0], output)
    else:
        scale_node.operation = 'MULTIPLY_ADD'
        scale_node.inputs[1].default_value = (0.5, 0.5, 0.5)
        scale_node.inputs[2].default_value = (0.5, 0.5, 0.5)
        links.new(normal, scale_node.inputs[0])
        links.new(scale_node.outputs[0], output)


def _set_view_transform(image_format, view_transform):
    """ Save with the given view transform instead of the scene one.

    'Raw' keeps the values untouched (data maps: depth, normal, id),
    'Standard' only applies the sRGB encoding (albedo colors).
    Needs Blender 3.x+ (color management override of an output format).
    """

    if not hasattr(image_format, 'color_management'):
        return
    image_format.color_management = 'OVERRIDE'
    try:
        image_format.view_settings.view_transform = view_transform
    except TypeError:
        print(f"ScanRig: view transform {view_transform} not available, scene color management used")


# ---------- Render ----------#
def render(context, imgDir, imgName):
    """ Render the scene.

    Args:
        context : the scene context
        imgDir (str): the image save directory
        imgName (str): the image name
    """

    # Set up rendering
    scene = context.scene
    renderProp = context.scene.RenderPropertyGroup

    # Enable the passes needed by the compositor
    view_layer = context.view_layer
    view_layer.use_pass_z = True
    view_layer.use_pass_normal = True
    view_layer.use_pass_diffuse_color = True
    view_layer.use_pass_object_index = True

    tree = _get_compositor_tree(scene)
    nodes = tree.nodes
    links = tree.links

    # Clear default nodes
    for n in list(nodes):
        nodes.remove(n)

    # Create input render layer node
    render_layers = nodes.new('CompositorNodeRLayers')

    # Output format: 8/16-bit PNG, or OpenEXR (float: 32-bit for data maps, 16-bit for colors)
    format = renderProp.outputFormat
    if format == 'OPEN_EXR':
        color_depth = '32'
        color_image_depth = '16'
    else:
        color_depth = color_image_depth = renderProp.pngColorDepth

    if renderProp.bool_depth:
        # Create depth output nodes
        depth_file_output, depth_input = _new_file_output(
            nodes, 'Depth Output', imgDir, imgName, "_depth", 'FLOAT', format)
        depth_file_output.format.color_depth = color_depth
        depth_file_output.format.color_mode = "BW"
        _set_view_transform(depth_file_output.format, 'Raw')
        depth = _pass_output(render_layers, 'Depth')

        if format == 'OPEN_EXR':
            # Metric depth along the camera axis
            links.new(depth, depth_input)
        else:

            # Remap as other types can not represent the full range of depth:
            # value = (depth - near) / (far - near), clamped to [0, 1]
            near = renderProp.depthNear
            far = max(renderProp.depthFar, near + 1e-3)
            size = 1.0 / (far - near)
            map = _new_node(nodes, 'CompositorNodeMapValue', 'ShaderNodeMath')
            if map.bl_idname == 'CompositorNodeMapValue':
                map.offset = [-near]
                map.size = [size]
                map.use_min = True
                map.min = [0]
                map.use_max = True
                map.max = [1]
            else:
                map.operation = 'MULTIPLY_ADD'
                map.use_clamp = True
                map.inputs[1].default_value = size
                map.inputs[2].default_value = -near * size

            links.new(depth, map.inputs[0])
            links.new(map.outputs[0], depth_input)

    if renderProp.bool_normal:
        # Create normal output nodes: normal * 0.5 + 0.5
        normal_file_output, normal_input = _new_file_output(
            nodes, 'Normal Output', imgDir, imgName, "_normal", 'RGBA', format)
        normal_file_output.format.color_depth = color_depth
        normal_file_output.format.color_mode = 'RGB'
        _set_view_transform(normal_file_output.format, 'Raw')
        normal = _pass_output(render_layers, 'Normal')

        if format == 'OPEN_EXR':
            # World space normals in [-1, 1]
            links.new(normal, normal_input)
        else:
            _remap_normal(nodes, links, normal, normal_input)

    if renderProp.bool_albedo:
        # Create albedo output nodes
        albedo_file_output, albedo_input = _new_file_output(
            nodes, 'Albedo Output', imgDir, imgName, "_albedo", 'RGBA', format)
        albedo_file_output.format.color_mode = 'RGBA'
        albedo_file_output.format.color_depth = color_image_depth
        # Plain sRGB colors, without the scene look (AgX/Filmic)
        _set_view_transform(albedo_file_output.format, 'Standard')

        alpha_albedo = nodes.new(type="CompositorNodeSetAlpha")
        links.new(_pass_output(render_layers, 'DiffCol', 'Diffuse Color'),
                  alpha_albedo.inputs['Image'])
        links.new(_pass_output(render_layers, 'Alpha'),
                  alpha_albedo.inputs['Alpha'])
        links.new(alpha_albedo.outputs['Image'], albedo_input)

    if renderProp.bool_id:
        # Create id map output nodes
        id_file_output, id_input = _new_file_output(
            nodes, 'ID Output', imgDir, imgName, "_id", 'FLOAT', format)
        id_file_output.format.color_depth = color_depth
        id_file_output.format.color_mode = 'BW'
        _set_view_transform(id_file_output.format, 'Raw')
        object_index = _pass_output(render_layers, 'IndexOB', 'Object Index')

        if format == 'OPEN_EXR':
            links.new(object_index, id_input)
        else:
            # The stored integer value is the object pass index
            divide_node = _new_node(nodes, 'CompositorNodeMath', 'ShaderNodeMath')
            divide_node.operation = 'DIVIDE'
            divide_node.use_clamp = False
            divide_node.inputs[1].default_value = 2 ** int(color_depth) - 1

            links.new(object_index, divide_node.inputs[0])
            links.new(divide_node.outputs[0], id_input)

    if renderProp.bool_export_visp:
        # Metric depth for ViSP: 3-channel float OpenEXR, whatever the chosen format
        visp_depth_output, visp_depth_input = _new_file_output(
            nodes, 'ViSP Depth Output', imgDir, imgName, "_vispdepth", 'FLOAT', 'OPEN_EXR')
        visp_depth_output.format.color_mode = 'RGB'
        visp_depth_output.format.color_depth = '32'
        _set_view_transform(visp_depth_output.format, 'Raw')
        links.new(_pass_output(render_layers, 'Depth'), visp_depth_input)

    # Beauty render path and format
    if renderProp.bool_beauty:
        scene.render.filepath = os.path.join(imgDir, imgName)
        image_settings = scene.render.image_settings
        if hasattr(image_settings, 'media_type'):  # Blender 5.0+
            image_settings.media_type = 'IMAGE'
        image_settings.file_format = format
        image_settings.color_mode = 'RGBA'
        image_settings.color_depth = color_image_depth

    bpy.ops.render.render(write_still=renderProp.bool_beauty)  # render still

    # For debugging the workflow
    # bpy.ops.wm.save_as_mainfile(filepath='debug.blend')
