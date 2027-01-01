"""Builds a KinoVolume scene in Blender from the folder that this file is in.

In Blender: Scripting > Open > this file > Run (the triangle).
KinoVolume runs it by itself when it finds Blender on the computer.

Runs inside Blender's own Python.  Everything it needs is in scene.json and in the
folder "pictures".  It makes a new scene and leaves the others as they are.
"""

import json
import os
import sys

import bpy

GROUP = "KinoVolume"


def folder():
    """Where this file is, also when it was opened in Blender's text editor."""
    places = [globals().get("__file__", "")]
    text = getattr(getattr(bpy.context, "space_data", None), "text", None)
    if text is not None:
        places.append(bpy.path.abspath(text.filepath))
    places += [bpy.path.abspath(text.filepath) for text in bpy.data.texts]
    for place in places:
        found = os.path.dirname(os.path.abspath(place)) if place else ""
        if os.path.isfile(os.path.join(found, "scene.json")):
            return found
    raise RuntimeError("Open this file from the folder that KinoVolume saved, then run it")


def main():
    here = folder()
    with open(os.path.join(here, "scene.json"), encoding="utf-8") as file:
        data = json.load(file)
    if data["format"] != "kinovolume-blender" or data["version"] > 1:
        raise RuntimeError("This folder was made by a newer KinoVolume")
    scene = new_scene(data)
    volume = bpy.data.objects.new("Volume", None)
    volume.empty_display_size = 0.05
    scene.collection.objects.link(volume)
    group = look_group(data, volume)
    planes = bpy.data.collections.new("Volume")
    scene.collection.children.link(planes)
    for number, plane in enumerate(data["planes"]):
        add_plane(here, data, planes, volume, group, plane, number)
    animate(volume, "scale", data["volume"]["scale"])
    add_camera(data, scene)
    scene.frame_set(1)
    return scene, here


# --- the scene ---------------------------------------------------------------------------

def new_scene(data):
    window = bpy.context.window
    empty = [scene for scene in bpy.data.scenes if bpy.app.background]
    scene = bpy.data.scenes.new(data["name"])
    if window is not None:
        window.scene = scene
    for other in empty:      # the file is made only for this
        for thing in list(other.objects):
            bpy.data.objects.remove(thing)
        bpy.data.scenes.remove(other)
    scene.frame_start, scene.frame_end = 1, data["frames"]
    render = scene.render
    render.fps = data["fps"]
    render.resolution_x, render.resolution_y = data["size"]
    render.resolution_percentage = 100
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):  # its name depends on the version
        try:
            render.engine = engine
            break
        except TypeError:
            continue
    # The colours of the film as they are, without the look of a camera
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    if hasattr(scene, "cycles"):
        scene.cycles.transparent_max_bounces = min(1024, len(data["planes"]) + 8)
    world = bpy.data.worlds.new(data["name"])
    scene.world = world
    world.use_nodes = True
    render.film_transparent = data["background"] is None
    background = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if background is not None:
        color, top = data["background"] or [0, 0, 0], data.get("background_top")
        background.inputs["Color"].default_value = [*map(to_linear, color), 1]
        background.inputs["Strength"].default_value = 1
        if top:
            two_colors(world.node_tree, background, color, top)
    return scene


def two_colors(tree, background, bottom, top, steps=16):
    """From one colour to the other over the height of the picture, whatever the camera does.

    Blender mixes light and KinoVolume the numbers of the colours, so there are steps between.
    """
    where = tree.nodes.new("ShaderNodeTexCoord")
    height = tree.nodes.new("ShaderNodeSeparateXYZ")
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    for node, left in ((ramp, 300), (height, 500), (where, 700)):
        node.location = background.location.x - left, background.location.y
    stops = ramp.color_ramp.elements
    for number in range(steps + 1):
        part = number / steps
        stop = stops[number] if number in (0, 1) else stops.new(part)
        stop.position = part
        stop.color = [*(to_linear(a + (b - a) * part) for a, b in zip(bottom, top)), 1]
    tree.links.new(where.outputs["Window"], height.inputs[0])
    tree.links.new(height.outputs[1], ramp.inputs[0])
    tree.links.new(ramp.outputs[0], background.inputs["Color"])


def to_linear(value):
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def add_camera(data, scene):
    way = data["camera"]
    lens = bpy.data.cameras.new("Camera")
    camera = bpy.data.objects.new("Camera", lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.rotation_mode = "QUATERNION"
    lens.sensor_fit = "VERTICAL"
    lens.sensor_height = 24
    lens.clip_start, lens.clip_end = way["clip"]
    lens.type = "ORTHO" if way["flat"] else "PERSP"
    animate(camera, "location", way["location"])
    animate(camera, "rotation_quaternion", way["rotation"])
    animate(lens, "lens", way["lens"])
    animate(lens, "ortho_scale", way["height"])


def animate(thing, name, channel, index=-1):
    """*channel* has the first value and the keys after it, as [frame, value]."""
    def put(value):
        if index < 0:
            setattr(thing, name, value)
        else:
            getattr(thing, name)[index] = value

    for frame, value in channel["keys"]:
        put(value)
        thing.keyframe_insert(name, index=index, frame=frame)
    put(channel["start"])


# --- the pictures ----------------------------------------------------------------------------

def add_plane(here, data, collection, volume, group, plane, number):
    mesh = bpy.data.meshes.new(plane["name"])
    mesh.from_pydata(plane["points"], [], plane["faces"])
    around = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        around.data[loop.index].uv = plane["places"][loop.vertex_index]
    mesh.update()
    thing = bpy.data.objects.new(plane["name"], mesh)
    collection.objects.link(thing)
    thing.parent = volume
    if plane.get("film_frame") is not None:
        thing["film_frame"] = plane["film_frame"]
    animate(thing, "location", plane["location"])
    if "rotation" in plane:
        thing.rotation_mode = "QUATERNION"
        animate(thing, "rotation_quaternion", plane["rotation"])
    # Its colour says how the group shows it: cut in half, shown whole, how far it is
    # pulled out to the side, how solid
    for index, name in enumerate(("half", "whole", "pulled", "opacity")):
        if name in plane:
            animate(thing, "color", plane[name], index)
        else:
            thing.color[index] = 0

    material = bpy.data.materials.new(plane["name"])
    material.use_nodes = True
    mesh.materials.append(material)
    ordered = data["mix"] == "sorted"
    if hasattr(material, "surface_render_method"):
        material.surface_render_method = "BLENDED" if ordered else "DITHERED"
    else:
        material.blend_method = "BLEND" if ordered else "HASHED"
    if hasattr(material, "use_transparency_overlap"):
        material.use_transparency_overlap = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.clear()
    picture = nodes.new("ShaderNodeTexImage")
    picture.location = -300, 0
    picture.extension = "REPEAT" if plane["repeat"] else "EXTEND"
    picture.image = load(here, plane, data)
    if plane["film"]:
        picture.image_user.frame_duration = data["frames"]
        picture.image_user.frame_start = 1
        picture.image_user.use_auto_refresh = True
    shown = nodes.new("ShaderNodeGroup")
    shown.node_tree = group
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = 220, 0
    links.new(picture.outputs["Color"], shown.inputs["Picture"])
    if plane["alpha"]:
        links.new(picture.outputs["Alpha"], shown.inputs["Strength"])
    links.new(shown.outputs["Surface"], output.inputs["Surface"])


def load(here, plane, data):
    image = bpy.data.images.load(os.path.join(here, *plane["picture"].split("/")))
    image.name = plane["name"]
    if plane["film"]:
        image.source = "SEQUENCE"
    elif data["parts"]:
        image.alpha_mode = "CHANNEL_PACKED"  # the strength of each part, not its opacity
    return image


def look_group(data, volume):
    """What all pictures share: which parts are visible, the cuts, and lamps."""
    group = bpy.data.node_groups.new(GROUP, "ShaderNodeTree")
    add_socket(group, "Picture", "INPUT", "NodeSocketColor")
    add_socket(group, "Strength", "INPUT", "NodeSocketFloat", 1.0)
    add_socket(group, "Surface", "OUTPUT", "NodeSocketShader")
    nodes, links = group.nodes, group.links

    def node(kind, x, y, label="", **settings):
        made = nodes.new(kind)
        made.location = x, y
        made.label = label
        for name, value in settings.items():
            setattr(made, name, value)
        return made

    def math(operation, x, y, first, second=None, label=""):
        made = node("ShaderNodeMath", x, y, label, operation=operation)
        for socket, value in zip(made.inputs, (first, second)):
            if isinstance(value, (int, float)):
                socket.default_value = value
            elif value is not None:
                links.new(value, socket)
        return made.outputs[0]

    def number(name, value, x, y):
        made = node("ShaderNodeValue", x, y, name)
        made.name = name
        made.outputs[0].default_value = value
        return made.outputs[0]

    source = node("NodeGroupInput", -1300, 100)
    own = node("ShaderNodeObjectInfo", -1300, -150)
    flags = node("ShaderNodeSeparateColor", -1100, -150)
    links.new(own.outputs["Color"], flags.inputs[0])
    visible = source.outputs["Strength"]
    parts = data["parts"]
    if parts:
        strength = visible
        if parts["inverted"]:
            strength = math("SUBTRACT", -1100, 100, 1.0, strength)
        least = number("Least strength", parts["least"]["start"], -1300, 420)
        channel = parts["least"]
        soft = number("Soft border", parts["soft"], -1300, 300)
        begins = math("SUBTRACT", -900, 420, math(
            "MULTIPLY", -1100, 420, least, math("ADD", -1300, 520, soft, 1.0)), soft)
        ramp = node("ShaderNodeMapRange", -700, 250, interpolation_type="SMOOTHSTEP")
        links.new(strength, ramp.inputs["Value"])
        links.new(begins, ramp.inputs["From Min"])
        links.new(math("ADD", -900, 260, begins, soft), ramp.inputs["From Max"])
        visible = math("MAXIMUM", -500, 200, ramp.outputs[0], flags.outputs[1])
        for frame, value in channel["keys"]:
            least.default_value = value
            least.keyframe_insert("default_value", frame=frame)
        least.default_value = channel["start"]
    opacity = math("MULTIPLY", -300, 0, visible, own.outputs["Alpha"])

    place = node("ShaderNodeTexCoord", -1300, -400, object=volume)
    for row, cut in enumerate(data["cuts"]):
        normal, channel = cut
        distance = number("Cut", channel["start"], -1100, -500 - 200 * row)
        for frame, value in channel["keys"]:
            distance.default_value = value
            distance.keyframe_insert("default_value", frame=frame)
        distance.default_value = channel["start"]
        inside = side_of(node, links, math, place, normal, distance, -1100, -400 - 200 * row)
        opacity = math("MULTIPLY", -100, -200 * row, opacity, inside, "Cut")
    if data["halves"]:
        # The side that the three-quarter view doesn't look at, through the middle of the
        # picture before it was pulled out
        itself = node("ShaderNodeTexCoord", -1300, -900)
        half = side_of(node, links, math, itself, (1, 0, 0), flags.outputs[2], -1100, -900)
        kept = math("MAXIMUM", -500, -900, half, math("SUBTRACT", -700, -1000, 1.0,
                                                    flags.outputs[0]))
        opacity = math("MULTIPLY", 0, -600, opacity, kept, "Half")

    lamps = number("Lamps", 0.0, 100, 420)
    shining = node("ShaderNodeEmission", 100, 250)
    lit = node("ShaderNodeBsdfDiffuse", 100, 100)
    for one in (shining, lit):
        links.new(source.outputs["Picture"], one.inputs["Color"])
    surface = node("ShaderNodeMixShader", 320, 250)
    for value, socket in zip((lamps, shining.outputs[0], lit.outputs[0]), surface.inputs):
        links.new(value, socket)
    clear = node("ShaderNodeBsdfTransparent", 320, 50)
    mixed = node("ShaderNodeMixShader", 540, 100)
    for value, socket in zip((opacity, clear.outputs[0], surface.outputs[0]), mixed.inputs):
        links.new(value, socket)
    result = node("NodeGroupOutput", 760, 100)
    links.new(mixed.outputs[0], result.inputs["Surface"])
    return group


def side_of(node, links, math, place, normal, distance, x, y):
    """1 on the side of the cut that stays, else 0."""
    along = node("ShaderNodeVectorMath", x, y, operation="DOT_PRODUCT")
    links.new(place.outputs["Object"], along.inputs[0])
    along.inputs[1].default_value = normal
    return math("GREATER_THAN", x + 200, y, along.outputs["Value"], distance)


def add_socket(group, name, way, kind, value=None):
    if hasattr(group, "interface"):
        socket = group.interface.new_socket(name, in_out=way, socket_type=kind)
    else:                                                           # before Blender 4
        sockets = group.inputs if way == "INPUT" else group.outputs
        socket = sockets.new(kind, name)
    if value is not None:
        socket.default_value = value


def save(path):
    """Everything in one file, except the pictures of a travelling film frame."""
    for image in bpy.data.images:
        if image.source == "FILE" and image.filepath:
            image.pack()
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=False, relative_remap=True)


if __name__ == "__main__":
    main()
    if "--save" in sys.argv:
        save(sys.argv[sys.argv.index("--save") + 1])
