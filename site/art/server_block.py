"""One server of the page as a 3D model: the block of its first Linux, the lit bar of its memory in a slot,
and the second Linux as a plate that lies asleep in front. The line drawing and the rendered still both come from it.

    python server_block.py --wire server-block.svg
    python server_block.py --still still.png [--servers 3]

It needs the Blender package (bpy 5.3). Nothing is loaded from outside: every shape is built here.
"""

import argparse
import math
import os

import bpy  # first: the other Blender modules exist only after it
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# Sizes in metres. The same proportions as the block on the page: width 1, height 1.7, depth 0.56.
W, H, D = 1.5, 2.55, 0.84
SLOT_W, SLOT_H, SLOT_D = 0.30, 1.50, 0.25
BAR_W, BAR_H = 0.22, 1.43
PLATE_H, PLATE_T, PLATE_GAP = 1.73, 0.12, 0.15

# The colours of the page (tokens/tokens.json), as sRGB.
TEAL, FROST, DEEP, SERVER = "#17B5A6", "#EDF6F3", "#16323D", "#24444F"


def solid(name, ring, lo, hi, along):
    """A shape with the outline `ring`, pushed from `lo` to `hi` along the axis `along` ('y' or 'z')."""
    place = (lambda a, b, t: (a, t, b)) if along == "y" else (lambda a, b, t: (a, b, t))
    count = len(ring)
    points = [place(a, b, lo) for a, b in ring] + [place(a, b, hi) for a, b in ring]
    faces = [tuple(range(count)), tuple(range(count, 2 * count))]
    faces += [(i, (i + 1) % count, count + (i + 1) % count, count + i) for i in range(count)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    work = bmesh.new()
    work.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(work, faces=work.faces)
    work.to_mesh(mesh)
    work.free()
    thing = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(thing)
    return thing


def box(name, x0, x1, y0, y1, z0, z1):
    return solid(name, [(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1, "y")


def arch(width, height, slot_w, slot_h):
    """The outline of a plate with a slot that is open at its foot."""
    w, s = width / 2, slot_w / 2
    return [(-w, 0), (-s, 0), (-s, slot_h), (s, slot_h), (s, 0), (w, 0), (w, height), (-w, height)]


def build(x=0.0):
    """One server at the place x. The front looks along -y. Returns its parts by name."""
    parts = {
        "block": solid("block", arch(W, H, SLOT_W, SLOT_H), 0, D, "y"),
        "wall": box("wall", -SLOT_W / 2, SLOT_W / 2, SLOT_D, D, 0, SLOT_H),
        "bar": box("bar", -BAR_W / 2, BAR_W / 2, 0.03, 0.19, 0, BAR_H),
        # Asleep, the second Linux lies in front. Its slot points at the memory that it will stand around.
        "second": solid("second", [(a, -PLATE_GAP - b) for a, b in arch(W, PLATE_H, SLOT_W + 0.12, SLOT_H + 0.06)], 0, PLATE_T, "z"),
    }
    for i in range(4):
        z = 2.02 + i * 0.1
        parts[f"vent{i}"] = box(f"vent{i}", -0.42, 0.42, -0.012, 0, z, z + 0.035)
    for part in parts.values():
        part.location.x = x
    return parts


def fall(parts):
    """Lays the block on its back, as at a panic: turned about its lower back edge. The bar stays."""
    x = parts["block"].location.x
    hinge = Matrix.Translation((x, D, 0))
    turn = hinge @ Matrix.Rotation(-math.pi / 2, 4, "X") @ hinge.inverted() @ Matrix.Translation((x, 0, 0))
    for name, part in parts.items():
        if name in ("block", "wall") or name.startswith("vent"):
            part.matrix_world = turn


# ---- the line drawing ----

def edges_of(thing):
    """The edges that a drawing shows: where two faces meet at an angle, in world space."""
    work = bmesh.new()
    work.from_mesh(thing.data)
    out = []
    for edge in work.edges:
        if len(edge.link_faces) == 2 and edge.calc_face_angle() < math.radians(20):
            continue
        out.append(tuple(thing.matrix_world @ v.co for v in edge.verts))
    work.free()
    return out


def cover(things):
    """Everything that can hide a line, as one set of triangles."""
    points, triangles = [], []
    for thing in things:
        mesh = thing.data
        mesh.calc_loop_triangles()
        start = len(points)
        points += [thing.matrix_world @ v.co for v in mesh.vertices]
        triangles += [tuple(start + i for i in tri.vertices) for tri in mesh.loop_triangles]
    return BVHTree.FromPolygons(points, triangles, all_triangles=True)


def seen_parts(a, b, tree, forward, steps=48):
    """The stretches of the line a-b that nothing stands in front of, seen along `forward`."""
    far = 60.0
    marks = []
    for i in range(steps + 1):
        t = 0.004 + (i / steps) * 0.992
        point = a.lerp(b, t)
        hit = tree.ray_cast(point - forward * far, forward)
        marks.append((t, hit[0] is None or hit[3] > far - 0.004))
    runs, start, last = [], None, None
    for t, clear in marks:
        if clear and start is None:
            start = t
        if not clear and start is not None:
            runs.append((start, last))
            start = None
        last = t
    if start is not None:
        runs.append((start, last))
    # A stretch that reaches the end of the samples reaches the end of the line.
    snap = lambda t: 0.0 if t < 0.01 else 1.0 if t > 0.99 else t
    return [(a.lerp(b, snap(s)), a.lerp(b, snap(e))) for s, e in runs if e > s]


def wire(path, parts):
    # Seen from the front, from the right and from above, without perspective.
    forward = Vector((-0.50, 0.80, -0.46)).normalized()
    right = forward.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(forward).normalized()
    flat = lambda p: (p.dot(right), -p.dot(up))
    tree = cover(parts.values())

    groups = {"block": [], "asleep": []}
    for name, part in parts.items():
        for a, b in edges_of(part):
            group = "asleep" if name == "second" else "block"
            groups[group] += [(flat(s), flat(e)) for s, e in seen_parts(a, b, tree, forward)]

    # The memory is the one filled shape: the faces of the bar that look at the viewer.
    bar = parts["bar"]
    memory = []
    for face in bar.data.polygons:
        if (bar.matrix_world.to_3x3() @ face.normal).dot(forward) < -0.01:
            memory.append([flat(bar.matrix_world @ bar.data.vertices[i].co) for i in face.vertices])

    everything = [p for lines in groups.values() for line in lines for p in line] + [p for face in memory for p in face]
    scale, margin = 60.0, 3.0
    min_x = min(p[0] for p in everything)
    min_y = min(p[1] for p in everything)
    to = lambda p: (round((p[0] - min_x) * scale + margin, 1), round((p[1] - min_y) * scale + margin, 1))
    width = round((max(p[0] for p in everything) - min_x) * scale + 2 * margin, 1)
    height = round((max(p[1] for p in everything) - min_y) * scale + 2 * margin, 1)
    number = lambda v: f"{v:g}"

    def lines(group):
        done, d = set(), ""
        for a, b in sorted((tuple(sorted((to(s), to(e)))) for s, e in group)):
            if a == b or (a, b) in done:
                continue
            done.add((a, b))
            d += f"M{number(a[0])} {number(a[1])}L{number(b[0])} {number(b[1])}"
        return d

    filled = "".join("M" + "L".join(f"{number(x)} {number(y)}" for x, y in map(to, face)) + "Z" for face in memory)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {number(width)} {number(height)}" fill="none" '
        'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        "<title>A server: the block of its Linux, the lit bar of its memory, and a second Linux asleep in front</title>"
        f'<path class="memory" fill="{TEAL}" d="{filled}"/>'
        f'<path class="block" d="{lines(groups["block"])}"/>'
        f'<path class="asleep" stroke-dasharray="4 3" d="{lines(groups["asleep"])}"/>'
        "</svg>\n"
    )
    with open(path, "w", encoding="utf-8", newline="\n") as out:
        out.write(svg)
    print(f"{path}: {len(svg.encode())} bytes, {sum(len(g) for g in groups.values())} lines")


# ---- the rendered still ----

def linear(colour):
    """An sRGB colour like #17B5A6 as the linear values that a material takes."""
    channel = lambda v: v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return tuple(channel(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5)) + (1.0,)


def paint(thing, colour, rough=0.6, glow=0.0):
    material = bpy.data.materials.new(thing.name)
    material.use_nodes = True
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = linear(colour)
    shader.inputs["Roughness"].default_value = rough
    if glow:
        shader.inputs["Emission Color"].default_value = linear(colour)
        shader.inputs["Emission Strength"].default_value = glow
    thing.data.materials.append(material)


def card(scene):
    """Renders on the graphics card when there is one."""
    wishes = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            wishes.compute_device_type = kind
            wishes.get_devices()
            if any(device.type == kind for device in wishes.devices):
                for device in wishes.devices:
                    device.use = device.type == kind
                scene.cycles.device = "GPU"
                return kind
        except Exception:
            continue
    return "processor"


def still(path, servers):
    scene = bpy.context.scene
    for n in range(servers):
        parts = build((n - (servers - 1) / 2) * 2.5)
        fall(parts)
        for name, part in parts.items():
            if name == "bar":
                paint(part, TEAL, 0.3, glow=5.0)
            elif name == "second":
                paint(part, FROST, 0.5)
            elif name.startswith("vent") or name == "wall":
                paint(part, DEEP, 0.7)
            else:
                paint(part, SERVER, 0.55)

    ground = box("ground", -60, 60, -60, 60, -0.2, 0)
    paint(ground, DEEP, 0.75)

    # The bars are the light of the picture. One weak lamp from above keeps the fallen blocks readable.
    lamp = bpy.data.lights.new("lamp", "AREA")
    lamp.energy, lamp.size, lamp.color = 260, 9, linear(FROST)[:3]
    holder = bpy.data.objects.new("lamp", lamp)
    holder.location = (-3.5, -2.5, 7)
    holder.rotation_euler = (math.radians(20), math.radians(-25), 0)
    scene.collection.objects.link(holder)
    scene.world = bpy.data.worlds.new("night")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = linear(DEEP)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.05

    lens = bpy.data.cameras.new("camera")
    lens.lens = 42
    eye = bpy.data.objects.new("camera", lens)
    eye.location = Vector((4.6, -7.4, 3.3))
    eye.rotation_euler = (Vector((0.0, 0.2, 0.55)) - eye.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(eye)
    scene.camera = eye

    scene.render.engine = "CYCLES"
    scene.cycles.samples = 96
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1600, 900
    # The page's teal must stay teal where it is brightest, so the picture is not pushed to white.
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = -0.4
    scene.render.filepath = os.path.abspath(path)
    print("render on:", card(scene))
    bpy.ops.render.render(write_still=True)
    print(f"{path}: {os.path.getsize(path)} bytes")


def main():
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("--wire", metavar="SVG", help="write the line drawing")
    ask.add_argument("--still", metavar="PNG", help="render the still: every server fallen, every bar lit")
    ask.add_argument("--servers", type=int, default=3, help="how many servers the still shows")
    args = ask.parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if args.wire:
        wire(args.wire, build())
    if args.still:
        if args.wire:
            bpy.ops.wm.read_factory_settings(use_empty=True)
        still(args.still, args.servers)


if __name__ == "__main__":
    main()
