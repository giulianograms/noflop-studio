"""Builds the shots of a storyboard as small 3D sets in Blender and draws them.

    blender -b --factory-startup -P scene.py -- scene.json still 1 shot-1.png --size=1080x1920
    blender -b --factory-startup -P scene.py -- scene.json layers layers/ --size=1080x1920 --shots=1,2
    blender -b --factory-startup -P scene.py -- scene.json save scene.blend 1

"layers" cuts every shot into the pieces that move. moving.py puts them back together, frame by frame.

The sets come from scene.json, written in the plain language of language.py. Everything here is modeled in code, so
nothing has to be downloaded and there is nothing to license. Works with Blender 4.2 and newer.
"""

import json
import math
import os
import random
import sys
import traceback
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import language  # noqa: E402
from language import hexed  # noqa: E402

PI = math.pi
HEAD = 1.27  # where the middle of a head is, on somebody 1.7 tall


# ---------------------------------------------------------------- what things are made of

LOOKS = {
    # rough, clear coat, metal, sheen, bump, how fine the bump is, unevenness of the color
    "toy": (0.42, 0.22, 0, 0, 0.05, 26, 0.05),
    "matte": (0.78, 0, 0, 0.05, 0.08, 34, 0.06),
    "shiny": (0.16, 0.7, 0, 0, 0, 30, 0),
    "metal": (0.26, 0, 1, 0, 0.02, 60, 0.03),
    "soft": (0.92, 0, 0, 0.45, 0.22, 16, 0.09),
    "wood": (0.5, 0.15, 0, 0, 0.12, 9, 0.16),
    "paper": (0.9, 0, 0, 0, 0.08, 90, 0.03),
    "cloth": (0.95, 0, 0, 0.6, 0.2, 110, 0.08),
    "clay": (0.7, 0, 0, 0.1, 0.55, 7, 0.08),
    # these two are only used by case.py
    "plain": (0.5, 0, 0, 0, 0.02, 60, 0.05),
    "plaster": (0.85, 0, 0, 0, 0.12, 5, 0.12),
}


MOST_PIECES = 15_000
"""Of one shot. The busiest ones have far fewer, and more of them would take Blender longer than anybody waits."""


class Set:
    """One shot, built from nothing."""

    def __init__(self, scene: dict, shot: dict, wide: bool) -> None:
        self.all, self.shot, self.wide = scene, shot, wide
        self.materials: dict = {}
        self.roots: dict[str, bpy.types.Object] = {}
        self.parts_of: dict[str, list] = {}
        self.now: list | None = None
        self.paint: list[str] = []
        self.says = ""
        self.pieces = 0
        random.seed(7)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        font = HERE / "fonts" / "BarlowCondensed-Bold.ttf"
        self.font = bpy.data.fonts.load(str(font)) if font.is_file() else None
        self.place()
        for one in shot["put"]:
            if not one.get("in"):
                self.stand(one)
        self.give()
        bpy.context.view_layer.update()
        self.light()
        self.look()

    # ------------------------------------------------------------ materials

    def painted(self, color: str) -> str:
        """The color itself. $1 is the first one the thing was painted with."""
        if color.startswith("$"):
            at = int(color[1]) - 1
            return self.paint[at] if at < len(self.paint) else "#C9BFA8"
        return color

    def material(self, color: str, finish: str = "toy"):
        color = self.painted(color)
        if self.all.get("finish") == "clay" and finish not in ("glow", "glass", "metal"):
            finish = "clay"
        key = (color, finish)
        if key in self.materials:
            return self.materials[key]
        made = bpy.data.materials.new(f"{finish} {color}")
        made.use_nodes = True
        tree = made.node_tree
        nodes, link = tree.nodes, tree.links.new
        shader = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        if shader is None:
            shader = nodes.new("ShaderNodeBsdfPrincipled")
            link(shader.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs[0])
        color3 = hexed(color)
        put = shader.inputs
        put["Base Color"].default_value = (*color3, 1)
        if finish == "glow":
            put["Base Color"].default_value = (
                *(0.45 * part for part in color3),
                1,
            )  # shadows on a light look like dirt
            put["Emission Color"].default_value = (*color3, 1)
            put["Emission Strength"].default_value = (
                1.0 if self.shot["light"] in ("day", "studio", "warm") else 1.7
            )
            put["Roughness"].default_value = 0.5
        elif finish == "glass":
            put["Transmission Weight"].default_value = 1.0
            put["Roughness"].default_value = 0.04
            put["IOR"].default_value = 1.2
        else:
            rough, coat, metal, sheen, bump, fine, uneven = LOOKS.get(finish, LOOKS["toy"])
            put["Roughness"].default_value = rough
            put["Coat Weight"].default_value = coat
            put["Coat Roughness"].default_value = 0.22
            put["Metallic"].default_value = metal
            put["Sheen Weight"].default_value = sheen
            if finish == "clay":
                put["Subsurface Weight"].default_value = 0.12
                put["Subsurface Radius"].default_value = (0.06, 0.03, 0.02)
            if bump or uneven:
                where, noise = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeTexNoise")
                noise.inputs["Scale"].default_value = fine
                noise.inputs["Detail"].default_value = 4
                source = where.outputs["Object"]
                if finish == "wood":
                    stretch = nodes.new("ShaderNodeMapping")
                    stretch.inputs["Scale"].default_value = (0.35, 3.2, 3.2)
                    link(source, stretch.inputs[0])
                    source = stretch.outputs[0]
                link(source, noise.inputs["Vector"])
                if bump:
                    bumped = nodes.new("ShaderNodeBump")
                    bumped.inputs["Strength"].default_value = min(1.0, bump * 2)
                    bumped.inputs["Distance"].default_value = 0.006 if finish != "clay" else 0.03
                    link(noise.outputs[0], bumped.inputs["Height"])
                    link(bumped.outputs[0], put["Normal"])
                if uneven:
                    range_, scaled = nodes.new("ShaderNodeMapRange"), nodes.new("ShaderNodeVectorMath")
                    scaled.operation = "SCALE"
                    for name, value in (
                        ("From Min", 0.3),
                        ("From Max", 0.7),
                        ("To Min", 1 - uneven),
                        ("To Max", 1 + uneven / 2),
                    ):
                        range_.inputs[name].default_value = value
                    link(noise.outputs[0], range_.inputs[0])
                    scaled.inputs[0].default_value = color3
                    link(range_.outputs[0], scaled.inputs["Scale"])
                    link(scaled.outputs[0], put["Base Color"])
        self.materials[key] = made
        return made

    # ------------------------------------------------------------ shapes

    def add(self, name: str, data, material=None, parent=None, at=(0, 0, 0), turn=(0, 0, 0), size=(1, 1, 1)):
        self.pieces += 1
        if self.pieces > MOST_PIECES:
            raise RuntimeError("too many pieces, repeats are inside other repeats")
        made = bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(made)
        made.parent = parent
        made.location, made.scale = at, size
        made.rotation_euler = tuple(math.radians(x) for x in turn)
        if material is not None and data is not None:
            data.materials.clear()
            data.materials.append(material)
        if self.now is not None:
            self.now.append(made)
        return made

    def mesh(self, name: str, build, sharp: float = 40):
        work = bmesh.new()
        build(work)
        data = bpy.data.meshes.new(name)
        bmesh.ops.recalc_face_normals(work, faces=work.faces)
        work.to_mesh(data)
        work.free()
        data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
        if hasattr(data, "set_sharp_from_angle"):
            data.set_sharp_from_angle(angle=math.radians(sharp))
        return data

    def rounded(self, made, width: float) -> None:
        if width > 0.0005:
            edge = made.modifiers.new("round", "BEVEL")
            edge.width, edge.segments, edge.limit_method = width, 4, "ANGLE"
            edge.angle_limit = math.radians(50)
            edge.harden_normals = False

    def ball(self, parent, material, size, at=(0, 0, 0), turn=(0, 0, 0), name="ball"):
        data = self.mesh(name, lambda b: bmesh.ops.create_uvsphere(b, u_segments=40, v_segments=24, radius=1))
        return self.add(name, data, material, parent, at, turn, size)

    def tube(self, parent, material, low, top, high, at=(0, 0, 0), turn=(0, 0, 0), round_=None, name="tube"):
        def build(b):
            bmesh.ops.create_cone(
                b, cap_ends=True, segments=56, radius1=low, radius2=max(top, 0.0005), depth=high
            )

        made = self.add(name, self.mesh(name, build), material, parent, at, turn)
        self.rounded(made, min(low, high) * 0.08 if round_ is None else round_)
        return made

    def box(self, parent, material, size, at=(0, 0, 0), turn=(0, 0, 0), round_=None, name="box"):
        def build(b):
            bmesh.ops.create_cube(b, size=1)
            bmesh.ops.scale(b, vec=size, verts=b.verts)

        made = self.add(name, self.mesh(name, build), material, parent, at, turn)
        self.rounded(made, min(min(size) * 0.45, min(size) * 0.09 if round_ is None else round_))
        return made

    def rope(self, parent, material, points, thick, at=(0, 0, 0), turn=(0, 0, 0), thin=None, name="rope"):
        curve = bpy.data.curves.new(name, "CURVE")
        curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = (
            "3D",
            thick,
            6,
            True,
        )
        line = curve.splines.new("NURBS" if len(points) > 2 else "POLY")
        line.points.add(len(points) - 1)
        for number, (spot, xyz) in enumerate(zip(line.points, points, strict=True)):
            spot.co = (*xyz, 1)
            if thin is not None:
                spot.radius = 1 + (thin - 1) * number / max(1, len(points) - 1)
        if len(points) > 2:
            line.use_endpoint_u, line.order_u, line.resolution_u = True, min(4, len(points)), 12
        return self.add(name, curve, material, parent, at, turn)

    def spin(
        self,
        parent,
        material,
        points,
        smooth=False,
        at=(0, 0, 0),
        turn=(0, 0, 0),
        size=(1, 1, 1),
        name="spin",
    ):
        line = curved(points) if smooth else points
        steps = 64

        def build(b):
            rings = [
                [
                    b.verts.new(
                        (
                            max(r, 0) * math.cos(2 * PI * k / steps),
                            max(r, 0) * math.sin(2 * PI * k / steps),
                            z,
                        )
                    )
                    for k in range(steps)
                ]
                for r, z in line
            ]
            for a, c in zip(rings, rings[1:], strict=False):
                for k in range(steps):
                    b.faces.new((a[k], a[(k + 1) % steps], c[(k + 1) % steps], c[k]))
            bmesh.ops.remove_doubles(b, verts=b.verts, dist=0.00005)

        made = self.add(name, self.mesh(name, build, 55), material, parent, at, turn, size)
        if line[0][0] > 0.02 or line[-1][0] > 0.02:  # open, so it needs a wall to look like something
            wall = made.modifiers.new("wall", "SOLIDIFY")
            wall.thickness = 0.012
        return made

    def slab(
        self,
        parent,
        material,
        points,
        thick,
        round_=0.0,
        smooth=False,
        at=(0, 0, 0),
        turn=(0, 0, 0),
        size=(1, 1, 1),
    ):
        line = curved([*points, points[0]])[:-1] if smooth else points

        def build(b):
            front = [b.verts.new((x, -thick / 2, z)) for x, z in line]
            face = b.faces.new(front)
            more = bmesh.ops.extrude_face_region(b, geom=[face])["geom"]
            bmesh.ops.translate(
                b, vec=(0, thick, 0), verts=[v for v in more if isinstance(v, bmesh.types.BMVert)]
            )
            bmesh.ops.triangulate(b, faces=[f for f in b.faces if len(f.verts) > 4])

        made = self.add("slab", self.mesh("slab", build), material, parent, at, turn, size)
        self.rounded(made, min(round_, thick * 0.45))
        return made

    def text(self, parent, material, say, high, at=(0, 0, 0), turn=(0, 0, 0), widest=None):
        curve = bpy.data.curves.new("text", "FONT")
        curve.body, curve.size, curve.align_x, curve.align_y = say, high * 1.35, "CENTER", "CENTER"
        curve.extrude, curve.space_line = high * 0.05, 0.85
        if self.font:
            curve.font = self.font
        made = self.add("text", curve, material, parent, at, (turn[0] + 90, turn[1], turn[2]))
        bpy.context.view_layer.update()
        if widest and made.dimensions.x > widest:
            made.scale = (widest / made.dimensions.x,) * 3
        return made

    def build(self, one: dict, parent, deep: int = 0) -> None:
        """One line of a thing."""
        kind = one["kind"]
        if kind == "person":
            holder = self.add("person", None, None, parent, one["at"], one["turn"], one["size"])
            self.person(one, holder, {})
            return
        if kind == "thing":
            if deep < 4 and one["name"] in self.all["things"]:
                self.whole(one, parent, deep + 1)
            return
        if kind == "hand":
            return
        color, finish = one.get("color", "#D9CDB4"), one.get("finish", "toy")
        count, *step = one.get("repeat") or [1, 0, 0, 0]
        for number in range(count):
            at = tuple(a + number * s for a, s in zip(one["at"], step, strict=True))
            for spin in range(one.get("around", 1)):
                angle = 360 * spin / one.get("around", 1)
                hold = self.add("around", None, None, parent, turn=(0, 0, angle)) if angle else parent
                if kind == "lamp":
                    self.lamp(one, hold, at, one["turn"])
                    continue
                self.shape(one, hold, self.material(color, finish), at, one["turn"])
            if one.get("mirror"):
                x, y, z = one["turn"]
                if kind == "lamp":
                    self.lamp(one, parent, (-at[0], at[1], at[2]), (x, -y, -z))
                    continue
                # What has points of its own goes to the other side point by point, or both would lie in the same spot.
                other = (
                    one | {"points": [(-point[0], *point[1:]) for point in one["points"]]}
                    if kind in ("rope", "slab")
                    else one
                )
                self.shape(other, parent, self.material(color, finish), (-at[0], at[1], at[2]), (x, -y, -z))

    def lamp(self, one: dict, parent, at, turn) -> None:
        """Light that comes out of a thing, for example under the shade of a lamp or out of a screen."""
        data = bpy.data.lights.new("lamp", "SPOT" if one["down"] else "POINT")
        data.energy, data.color = one["numbers"][0], hexed(self.painted(one.get("color", "#FFD9A0")))
        data.shadow_soft_size = one["numbers"][1] if len(one["numbers"]) > 1 else 0.04
        if one["down"]:
            data.spot_size, data.spot_blend = math.radians(125), 0.6
        self.add("lamp", data, None, parent, at, turn)

    def shape(self, one: dict, parent, material, at, turn) -> None:
        begun = len(self.now) if self.now is not None else 0
        self.flat_shape(one, parent, material, at, turn)
        if one.get("wrap") and self.now is not None:
            for made in self.now[begun:]:
                self.bent(made, one["wrap"])

    def bent(self, made, radius: float) -> None:
        """A label goes around a can. It was put flat in front of it, now it follows the round side."""
        bpy.context.view_layer.update()
        done = made.evaluated_get(bpy.context.evaluated_depsgraph_get())
        flat, stand = bpy.data.meshes.new_from_object(done), made.matrix_basis.copy()
        work = bmesh.new()
        work.from_mesh(flat)
        work.transform(stand)
        xs = [v.co.x for v in work.verts]
        if xs:
            step = max(radius * math.radians(7), (max(xs) - min(xs)) / 400)
            for k in range(math.ceil(min(xs) / step), math.floor(max(xs) / step) + 1):
                everything = [*work.verts, *work.edges, *work.faces]
                bmesh.ops.bisect_plane(
                    work, geom=everything, dist=0.00001, plane_co=(k * step, 0, 0), plane_no=(1, 0, 0)
                )
        for v in work.verts:
            angle, out = max(-PI, min(PI, v.co.x / radius)), -v.co.y
            v.co.x, v.co.y = out * math.sin(angle), -out * math.cos(angle)
        work.to_mesh(flat)
        work.free()
        flat.materials.clear()
        flat.materials.append(made.active_material)
        new = bpy.data.objects.new(made.name, flat)
        self.scene.collection.objects.link(new)
        new.parent = made.parent
        self.now[self.now.index(made)] = new
        bpy.data.objects.remove(made)

    def flat_shape(self, one: dict, parent, material, at, turn) -> None:
        kind, n, size, round_ = one["kind"], one["numbers"], one["size"], one.get("round")
        if kind == "box":
            made = self.box(parent, material, n, at, turn, round_)
            made.scale = size
        elif kind == "ball":
            r = (n * 3)[:3] if len(n) == 1 else (n + [n[-1]])[:3]
            self.ball(parent, material, [a * b for a, b in zip(r, size, strict=True)], at, turn)
        elif kind == "tube":
            self.tube(parent, material, n[0], n[0], n[1], at, turn, round_).scale = size
        elif kind == "cone":
            self.tube(
                parent, material, max(n[0], 0.0005), n[1], max(n[2], 0.001), at, turn, round_ or 0
            ).scale = size
        elif kind == "ring":
            ring, thick = n[0], n[1]

            def build(b):
                ends = [
                    [
                        b.verts.new(
                            (
                                (ring + thick * math.cos(2 * PI * j / 16)) * math.cos(2 * PI * k / 56),
                                (ring + thick * math.cos(2 * PI * j / 16)) * math.sin(2 * PI * k / 56),
                                thick * math.sin(2 * PI * j / 16),
                            )
                        )
                        for j in range(16)
                    ]
                    for k in range(56)
                ]
                for k in range(56):
                    for j in range(16):
                        b.faces.new(
                            (
                                ends[k][j],
                                ends[(k + 1) % 56][j],
                                ends[(k + 1) % 56][(j + 1) % 16],
                                ends[k][(j + 1) % 16],
                            )
                        )

            self.add("ring", self.mesh("ring", build), material, parent, at, turn, size)
        elif kind == "spin":
            self.spin(parent, material, one["points"], one.get("smooth", False), at, turn, size)
        elif kind == "slab":
            self.slab(
                parent, material, one["points"], n[0], round_ or 0.0, one.get("smooth", False), at, turn, size
            )
        elif kind == "rope":
            made = self.rope(
                parent, material, one["points"], n[0], at, turn, n[1] / n[0] if len(n) > 1 else None
            )
            made.scale = size
        elif kind == "text":
            say = self.says if one["say"] == "$says" else one["say"]
            if say.strip():
                self.text(
                    parent, material, say, n[0], at, turn, 5.2 * n[0] if one["say"] == "$says" else None
                ).scale *= size[0]

    def whole(self, one: dict, parent, deep: int = 0):
        """Something that was built before, as one piece."""
        thing = self.all["things"][one["name"]]
        before = self.paint, self.says
        own = [self.painted(color) for color in one["paint"]]
        self.paint = [own[k] if k < len(own) else c for k, c in enumerate(thing["paint"])] or own
        self.says = one.get("says", "")
        count, *step = one.get("repeat") or [1, 0, 0, 0]
        first = None
        for number in range(count):
            at = tuple(a + number * s for a, s in zip(one["at"], step, strict=True))
            for spin in range(one.get("around", 1)):
                angle = 360 * spin / one.get("around", 1)
                hold = self.add("around", None, None, parent, turn=(0, 0, angle)) if angle else parent
                holder = self.add(one["name"], None, None, hold, at, one["turn"], one["size"])
                first = first or holder
                self.fill(thing, holder, one, deep)
            if one.get("mirror"):
                x, y, z = one["turn"]
                wide, *rest = one["size"]
                if not self.writes(thing):  # words would be the wrong way around
                    wide = -wide
                holder = self.add(
                    one["name"], None, None, parent, (-at[0], at[1], at[2]), (x, -y, -z), (wide, *rest)
                )
                self.fill(thing, holder, one, deep)
        self.paint, self.says = before
        return first

    def writes(self, thing: dict, deep: int = 0) -> bool:
        parts, things = thing["parts"], self.all["things"]
        if deep > 4 or any(piece["kind"] in ("text", "person") for piece in parts):
            return True
        inner = [
            things[piece["name"]] for piece in parts if piece["kind"] == "thing" and piece["name"] in things
        ]
        return any(self.writes(one, deep + 1) for one in inner)

    def fill(self, thing: dict, holder, one: dict, deep: int) -> None:
        for number, piece in enumerate(thing["parts"]):
            begun = len(self.now) if self.now is not None else 0
            if piece["kind"] == "person":
                inner = self.add("person", None, None, holder, piece["at"], piece["turn"], piece["size"])
                self.person(piece, inner, one)
            else:
                self.build(piece, holder, deep)
            for made in (self.now or [])[begun:]:
                if made.parent == holder:  # two flat sides in the same spot turn black
                    made.location += Vector((0.0004, -0.0007, 0.0005)) * number

    # ------------------------------------------------------------ people

    def person(self, who: dict, root, doing: dict) -> None:
        """Somebody small and round, like a good toy: a big head, two dots for eyes, hands without fingers."""
        skin, shirt = self.material(who["skin"]), self.material(who["shirt"], "matte")
        pants, shoes = self.material(who["pants"], "matte"), self.material(who["shoes"], "shiny")
        body, extras = doing.get("body"), who["extras"]
        upper = self.add("upper", None, None, root)
        if body == "lies":
            root.rotation_euler = (math.radians(-90), 0, root.rotation_euler[2])
            root.location.z += 0.24
        low = {"sits": -0.3, "kneels": -0.26}.get(body, 0)
        upper.location.z = low
        for side in (-1, 1):
            if body == "sits":
                self.rope(
                    upper,
                    pants,
                    [(side * 0.13, 0, 0.42), (side * 0.14, -0.38, 0.42), (side * 0.14, -0.42, 0.1)],
                    0.105,
                    name="leg",
                )
                self.ball(upper, shoes, (0.11, 0.16, 0.08), (side * 0.14, -0.48, 0.06), name="shoe")
            elif body == "kneels":
                self.rope(
                    upper,
                    pants,
                    [(side * 0.13, 0, 0.42), (side * 0.14, -0.06, 0.32), (side * 0.14, 0.3, 0.32)],
                    0.105,
                    name="leg",
                )
            else:
                step = side * 0.15 if body == "walks" else 0
                self.rope(upper, pants, [(side * 0.12, 0, 0.45), (side * 0.13, step, 0.08)], 0.1, name="leg")
                self.ball(upper, shoes, (0.115, 0.17, 0.085), (side * 0.135, step - 0.05, 0.075), name="shoe")
        profile = [
            (0.01, 0.36),
            (0.25, 0.37),
            (0.285, 0.44),
            (0.28, 0.6),
            (0.24, 0.82),
            (0.19, 0.97),
            (0.1, 1.05),
            (0.01, 1.06),
        ]
        if "dress" in extras:
            profile = [
                (0.01, 0.2),
                (0.4, 0.21),
                (0.4, 0.27),
                (0.3, 0.55),
                (0.23, 0.82),
                (0.18, 0.97),
                (0.1, 1.05),
                (0.01, 1.06),
            ]
        self.spin(
            upper,
            self.material(extras.get("dress") or who["shirt"], "matte"),
            profile,
            True,
            size=(1, 0.86, 1),
            name="body",
        )
        if "dress" not in extras:
            self.spin(
                upper,
                pants,
                [(0.01, 0.33), (0.255, 0.35), (0.29, 0.42), (0.286, 0.5)],
                True,
                size=(1, 0.87, 1),
                name="hips",
            )
        self.wear(upper, extras)
        head = self.add("head", None, None, upper, (0, 0, HEAD))
        head.rotation_euler = {
            "left": (0, 0, math.radians(-32)), "right": (0, 0, math.radians(32)), "up": (math.radians(-20), 0, 0),
            "down": (math.radians(18), 0, 0), "back": (0, 0, math.radians(160)),
        }.get(doing.get("looks"), (0, 0, 0))  # fmt: skip
        self.ball(head, skin, (0.31, 0.285, 0.3), name="skull")
        for side in (-1, 1):
            self.ball(head, skin, (0.045, 0.06, 0.075), (side * 0.305, 0.0, -0.02), name="ear")
        self.ball(head, skin, (0.034, 0.04, 0.034), (0, -0.292, -0.045), name="nose")
        self.face(head, doing.get("face", "neutral"), who)
        self.hair(head, who)
        for name, side in (("right", -1), ("left", 1)):
            # Their right hand is on the left of the picture when they look at us. The words mean the picture.
            pose = doing.get("left" if side < 0 else "right") or ["down"]
            self.arm(
                upper,
                side,
                pose,
                shirt if "coat" not in extras else self.material(extras["coat"] or "#2B3550", "matte"),
                skin,
                low,
                name,
            )

    def face(self, head, mood: str, who: dict) -> None:
        dark = self.material("#1C1512", "shiny")
        brow = self.material(who["hair_color"] if who["hair"] != "none" else "#3B2416", "matte")
        open_ = {"surprised": 1.25, "scared": 1.3, "sleepy": 0.25, "smug": 0.6, "angry": 0.85}.get(mood, 1.0)
        for side in (-1, 1):
            x = side * 0.115
            if mood in ("scared", "surprised"):
                self.ball(
                    head,
                    self.material("#FFFFFF", "shiny"),
                    (0.064, 0.03, 0.074),
                    (x, -0.262, 0.035),
                    name="white",
                )
                self.ball(head, dark, (0.03, 0.02, 0.034), (x, -0.287, 0.035), name="eye")
            else:
                self.ball(head, dark, (0.042, 0.028, 0.052 * open_), (x, -0.266, 0.03), name="eye")
            self.ball(
                head, self.material("#FFFFFF", "glow"), (0.011,) * 3, (x + 0.013, -0.299, 0.05), name="shine"
            )
            tilt = {
                "angry": -26,
                "sad": 22,
                "scared": 24,
                "smug": -14 if side > 0 else 8,
                "surprised": 4,
            }.get(mood, 0)
            up = {
                "surprised": 0.05,
                "scared": 0.04,
                "angry": -0.012,
                "smug": 0.02 if side > 0 else -0.005,
            }.get(mood, 0)
            made = self.rope(
                head,
                brow,
                [(-0.055, 0, 0), (0, -0.012, 0.012), (0.055, 0, 0)],
                0.0145,
                (x, -0.262, 0.125 + up),
                (0, side * tilt, side * 14),
                name="brow",
            )
            made.rotation_euler.x = math.radians(-12)
        mouth = self.material("#5A1F1A", "matte")
        y, z = -0.262, -0.14
        if mood in ("surprised", "scared", "talking"):
            wide, high = (0.05, 0.062) if mood != "talking" else (0.062, 0.038)
            self.ball(head, mouth, (wide, 0.02, high), (0, y + 0.012, z - 0.005), name="mouth")
        else:
            bend = {"happy": -0.045, "smug": -0.028, "sad": 0.04, "angry": 0.03}.get(mood, -0.006)
            lift = 0.03 if mood == "smug" else 0
            line = [(-0.085, 0.022, 0), (-0.045, 0.002, bend), (0.045, 0.002, bend), (0.085, 0.022, lift)]
            self.rope(head, mouth, line, 0.0125, (0, y, z), name="mouth")

    def hair(self, head, who: dict) -> None:
        kind = who["hair"]
        paint = self.material(who["hair_color"], "matte" if kind not in ("cap", "helmet") else "toy")
        if kind != "none":
            low = {"long": -0.1, "beanie": 0.09, "helmet": 0.02, "cap": 0.09, "hat": 0.12}.get(kind, 0.02)

            def shell(b):
                """A cap over the head that comes further down at the back."""
                bmesh.ops.create_uvsphere(b, u_segments=48, v_segments=32, radius=1)
                front = max(0.135, low + 0.1)
                gone = [
                    v
                    for v in b.verts
                    if v.co.z * 0.33
                    < (front if v.co.y < -0.25 else low - 0.17 if v.co.y > 0.1 else low - 0.04)
                ]
                bmesh.ops.delete(b, geom=gone, context="VERTS")

            made = self.add(
                "hair",
                self.mesh("hair", shell, 60),
                paint,
                head,
                (0, 0.012, 0.012),
                size=(0.335, 0.312, 0.33),
            )
            thick = made.modifiers.new("thick", "SOLIDIFY")
            thick.thickness, thick.offset = 0.09, -1
            self.rounded(made, 0.03)
        if kind == "short":
            self.ball(head, paint, (0.19, 0.08, 0.06), (0.05, -0.185, 0.25), (22, 8, 0), name="fringe")
        elif kind == "long":
            self.ball(head, paint, (0.31, 0.15, 0.36), (0, 0.17, -0.16), name="back")
            for side in (-1, 1):
                self.ball(head, paint, (0.075, 0.13, 0.3), (side * 0.285, 0.03, -0.12), name="side")
        elif kind == "bun":
            self.ball(head, paint, (0.14, 0.14, 0.13), (0, 0.08, 0.38), name="bun")
        elif kind == "curly":
            for k in range(26):
                a, b = k * 2.4, 0.15 + 0.85 * (k / 26)
                r = math.sqrt(max(0, 1 - b * b))
                x, y, z = r * math.cos(a) * 0.32, r * math.sin(a) * 0.3 + 0.03, b * 0.32
                if y > -0.2 or z > 0.2:
                    self.ball(head, paint, (0.1, 0.1, 0.1), (x, y, z), name="curl")
        elif kind == "spiky":
            for k in range(9):
                a = -PI * 0.5 + PI * k / 8
                self.tube(
                    head,
                    paint,
                    0.075,
                    0.004,
                    0.22,
                    (math.sin(a) * 0.26, 0, math.cos(a) * 0.3 + 0.02),
                    (0, math.degrees(a), 0),
                    0,
                    name="spike",
                )
        elif kind == "cap":
            self.slab(
                head,
                paint,
                [(-0.23, 0), (0.23, 0), (0.17, 0.24), (0, 0.29), (-0.17, 0.24)],
                0.03,
                0.01,
                True,
                (0, -0.24, 0.125),
                (98, 0, 0),
            )
        elif kind == "hat":
            self.tube(head, paint, 0.47, 0.47, 0.03, (0, 0, 0.17), round_=0.012, name="brim")
            self.tube(head, paint, 0.3, 0.25, 0.24, (0, 0, 0.3), round_=0.05, name="crown")
        elif kind == "beanie":
            self.ball(head, paint, (0.07, 0.07, 0.07), (0, 0, 0.375), name="pompom")
        extras = who["extras"]
        beard = self.material(extras.get("beard") or who["hair_color"], "matte")
        if "beard" in extras:
            self.ball(head, beard, (0.24, 0.12, 0.13), (0, -0.165, -0.225), name="beard")
        if "mustache" in extras:
            self.rope(
                head,
                self.material(extras["mustache"] or who["hair_color"], "matte"),
                [(-0.1, 0.02, -0.02), (-0.04, -0.01, 0.012), (0.04, -0.01, 0.012), (0.1, 0.02, -0.02)],
                0.024,
                (0, -0.28, -0.092),
                name="mustache",
            )
        if "glasses" in extras or "sunglasses" in extras:
            frame = self.material("#1C1A19", "shiny")
            for side in (-1, 1):
                made = self.tube(
                    head,
                    frame if "sunglasses" in extras else self.material("#DDEEF2", "glass"),
                    0.082,
                    0.082,
                    0.012,
                    (side * 0.115, -0.302, 0.03),
                    (90, 0, 0),
                    0.003,
                    name="lens",
                )
                made.scale = (1, 0.9, 1)
                self.shape(
                    {"kind": "ring", "numbers": [0.082, 0.011], "size": [1, 0.9, 1]},
                    head,
                    frame,
                    (side * 0.115, -0.302, 0.03),
                    (90, 0, 0),
                )
                self.rope(
                    head, frame, [(side * 0.19, -0.29, 0.04), (side * 0.3, -0.02, 0.04)], 0.009, name="temple"
                )
            self.rope(head, frame, [(-0.035, -0.31, 0.04), (0.035, -0.31, 0.04)], 0.01, name="bridge")
        if "crown" in extras:
            gold = self.material("#F0B429", "metal")
            self.tube(head, gold, 0.24, 0.25, 0.1, (0, 0, 0.33), round_=0.01)
            for k in range(7):
                a = 2 * PI * k / 7
                self.tube(
                    head, gold, 0.055, 0.004, 0.14, (0.235 * math.cos(a), 0.235 * math.sin(a), 0.44), round_=0
                )

    def wear(self, upper, extras: dict) -> None:
        def worn(name: str, start: str, finish: str = "matte"):
            return self.material(extras[name] or start, finish)

        if "apron" in extras:
            self.front(upper, worn("apron", "#F7F3E8", "cloth"), 0.42, 0.9, 1.25)
        if "vest" in extras:
            for side in (-1, 1):
                self.front(upper, worn("vest", "#33435C"), 0.4, 0.98, 0.52, side * 0.62)
        if "coat" in extras:
            for side in (-1, 1):
                self.front(upper, worn("coat", "#2B3550"), 0.37, 1.01, 0.62, side * 0.66)
        if "coat" in extras or "tie" in extras:
            white = self.material("#FFFFFF", "matte")
            for side in (-1, 1):
                self.slab(
                    upper,
                    white,
                    [(0, 0), (0.09, 0.03), (0.075, 0.09), (0.0, 0.05)],
                    0.02,
                    0.005,
                    at=(0, -0.17, 0.965),
                    size=(side, 1, 1),
                    turn=(-14, 0, 0),
                )
        if "tie" in extras:
            self.slab(
                upper,
                worn("tie", "#C8392B"),
                [(-0.03, 0.4), (0.03, 0.4), (0.055, 0.06), (0, 0), (-0.055, 0.06)],
                0.02,
                0.006,
                at=(0, -0.268, 0.56),
                turn=(-10, 0, 0),
            )
        if "cape" in extras:
            self.spin(
                upper,
                worn("cape", "#B3261E", "cloth"),
                [(0.12, 1.06), (0.26, 0.9), (0.36, 0.55), (0.44, 0.22)],
                True,
                at=(0, 0.06, 0),
                size=(1, 0.8, 1),
            )
        if "badge" in extras:
            self.tube(
                upper,
                worn("badge", "#F0B429", "metal"),
                0.045,
                0.045,
                0.02,
                (0.11, -0.215, 0.84),
                (82, 0, 0),
                0.004,
            )

    def front(self, upper, material, low, high, wide, middle=0.0) -> None:
        """A piece of cloth that lies on the front of the body."""
        shape = [(0.31, 0.37), (0.3, 0.5), (0.295, 0.6), (0.25, 0.82), (0.2, 0.97), (0.14, 1.04)]

        def radius(z: float) -> float:
            for (r1, z1), (r2, z2) in zip(shape, shape[1:], strict=False):
                if z <= z2:
                    return r1 + (r2 - r1) * max(0, (z - z1) / (z2 - z1))
            return shape[-1][0]

        def build(b):
            rows = []
            for j in range(13):
                z = low + (high - low) * j / 12
                r, half = radius(z) + 0.006, wide / 2 * (1 if z < 0.75 else 0.72)
                rows.append(
                    [
                        b.verts.new((r * math.sin(middle + a), -r * 0.87 * math.cos(middle + a), z))
                        for a in (half * (k / 8 - 1) for k in range(17))
                    ]
                )
            for one, two in zip(rows, rows[1:], strict=False):
                for k in range(16):
                    b.faces.new((one[k], one[k + 1], two[k + 1], two[k]))

        made = self.add("cloth", self.mesh("cloth", build, 80), material, upper)
        thick = made.modifiers.new("thick", "SOLIDIFY")
        thick.thickness, thick.offset = 0.014, 1

    def arm(self, upper, side: int, pose: list, sleeve, skin, low: float, name: str) -> None:
        start = Vector((side * 0.205, -0.01, 0.9))
        ends = {
            "down": ((0.33, -0.02, 0.62), (0.34, -0.04, 0.42)),
            "up": ((0.42, -0.02, 1.05), (0.4, -0.04, 1.42)),
            "wave": ((0.46, -0.06, 0.95), (0.53, -0.1, 1.3)),
            "point": ((0.4, -0.12, 0.88), (0.68, -0.2, 0.98)),
            "hold": ((0.34, -0.2, 0.68), (0.15, -0.42, 0.76)),
            "hips": ((0.46, 0.04, 0.68), (0.27, -0.06, 0.52)),
            "out": ((0.42, -0.02, 0.92), (0.66, -0.04, 0.94)),
            "chin": ((0.33, -0.22, 0.78), (0.1, -0.33, 1.0)),
            "head": ((0.48, -0.02, 1.1), (0.31, -0.02, 1.4)),
            "forward": ((0.28, -0.24, 0.84), (0.21, -0.55, 0.88)),
        }
        if pose[0] == "reach":
            end = Vector((pose[1], pose[2], pose[3] - low))
            way = end - start
            if way.length > 0.85:
                end = start + way.normalized() * 0.85
            middle = (start + end) / 2 + Vector((side * 0.09, 0.02, -0.07))
        else:
            middle, end = (Vector((side * x, y, z)) for x, y, z in ends.get(pose[0], ends["down"]))
        cuff = start.lerp(end, 0.86)
        self.rope(upper, sleeve, [tuple(start), tuple(middle), tuple(cuff)], 0.078, name=f"{name} arm")
        self.ball(upper, sleeve, (0.09, 0.09, 0.09), tuple(start), name="shoulder")
        self.ball(upper, skin, (0.082, 0.082, 0.082), tuple(end), name=f"{name} hand")
        if pose[0] == "point":
            self.rope(
                upper,
                skin,
                [tuple(end), tuple(end + Vector((side * 0.13, -0.03, 0.015)))],
                0.028,
                name="finger",
            )

    def hand(self, one: dict, holder) -> None:
        """The viewer's own hand. Its point is at 0 0 0, the arm goes out of the picture."""
        skin, sleeve = self.material(one["skin"]), self.material(one["sleeve"], "cloth")
        pose = one["pose"]
        turned = self.add("turned", None, None, holder)
        turned.rotation_euler = (
            0,
            math.radians({"right": 28, "left": 180 - 28, "below": 78, "above": -78}[one["from"]]),
            0,
        )
        inner = self.add("inner", None, None, turned)
        if one["from"] == "left":
            inner.scale = (1, 1, -1)
        palm = 0.3 if pose in ("point", "open") else 0.2
        self.ball(inner, skin, (0.13, 0.075, 0.115), (palm + 0.03, 0.02, 0), name="palm")
        self.rope(inner, skin, [(palm + 0.1, 0.02, 0), (palm + 0.32, 0.03, 0)], 0.075, name="wrist")
        self.rope(
            inner,
            sleeve,
            [(palm + 0.27, 0.03, 0), (palm + 0.8, 0.06, 0), (palm + 3.2, 0.1, 0)],
            0.125,
            name="sleeve",
        )
        fingers = {
            "point": [
                [(palm, 0, 0.05), (0.12, 0, 0.03), (0, 0, 0)],
                *[
                    [(palm - 0.02, -0.02, z), (palm - 0.09, -0.07, z), (palm - 0.01, -0.1, z)]
                    for z in (0.0, -0.045, -0.09)
                ],
            ],
            "open": [
                [(palm, 0, z), (palm - 0.14, 0, z * 1.35), (palm - 0.27, 0, z * 1.6)]
                for z in (0.075, 0.025, -0.025, -0.075)
            ],
            "grab": [
                [(palm, 0.0, z), (palm - 0.13, -0.05, z), (palm - 0.15, -0.15, z), (palm - 0.06, -0.19, z)]
                for z in (0.075, 0.025, -0.025, -0.075)
            ],
            "pinch": [
                [(palm, 0, 0.05), (0.09, 0, 0.06), (0, 0, 0.012)],
                *[
                    [(palm, 0, z), (palm - 0.12, 0.02, z), (palm - 0.2, 0.03, z)]
                    for z in (0.0, -0.045, -0.085)
                ],
            ],
            "fist": [
                [(palm, 0, z), (palm - 0.12, -0.03, z), (palm - 0.08, -0.12, z), (palm + 0.02, -0.11, z)]
                for z in (0.075, 0.025, -0.025, -0.075)
            ],
        }[pose]
        for points in fingers:
            self.rope(inner, skin, points, 0.031, name="finger")
        thumb = {
            "pinch": [(palm + 0.02, -0.03, 0.08), (0.1, -0.05, -0.02), (0.0, -0.01, -0.02)],
            "open": [(palm + 0.05, -0.02, 0.09), (palm - 0.02, -0.04, 0.17), (palm - 0.09, -0.04, 0.2)],
        }
        self.rope(
            inner,
            skin,
            thumb.get(pose)
            or [(palm + 0.04, -0.05, 0.08), (palm - 0.03, -0.11, 0.09), (palm - 0.09, -0.14, 0.04)],
            0.035,
            name="thumb",
        )

    # ------------------------------------------------------------ the place, the light and the camera

    def place(self) -> None:
        found = self.all["places"].get(self.shot["place"] or "") or {"sky": "#EBD9B8", "parts": []}
        self.sky, self.now = found["sky"], []
        self.parts_of["place"], floor = self.now, False
        root = self.add("place", None)
        self.groups: list[tuple[str, list]] = []
        self.placed: dict[str, list] = {}
        for one in found["parts"]:
            begun = len(self.now)
            if one["kind"] in ("room", "ground", "water"):
                floor = True
                self.surroundings(one, root)
                self.groups.append(("base", self.now[begun:]))
            else:
                self.build(one, root)
                for made in self.now[begun:]:
                    if made.parent == root:
                        made.location += Vector((0.0007, -0.0013, 0.0009)) * len(self.groups)
                self.groups.append(("part", self.now[begun:]))
                self.placed.setdefault(one.get("name", ""), self.now[begun:])
        if not floor:  # like a sheet of paper in a photo studio, it bends up behind everything
            begun = len(self.now)
            line = (
                [(-40.0, 0.0), (3.4, 0.0)]
                + [
                    (3.4 + 2.2 * math.sin(a), 2.2 - 2.2 * math.cos(a))
                    for a in (PI / 2 * k / 14 for k in range(1, 15))
                ]
                + [(5.6, 60.0)]
            )

            def build(b):
                sides = [[b.verts.new((x, y, z)) for y, z in line] for x in (-60, 60)]
                for k in range(len(line) - 1):
                    b.faces.new((sides[0][k], sides[1][k], sides[1][k + 1], sides[0][k + 1]))

            self.add("backdrop", self.mesh("backdrop", build, 80), self.material(self.sky, "matte"), root)
            self.groups.append(("base", self.now[begun:]))
        self.now = None

    def surroundings(self, one: dict, root) -> None:
        if one["kind"] == "room":
            deep = one["deep"]
            self.box(
                root,
                self.material(one["wall"], "matte"),
                (40, 0.2, 14),
                (0, deep + 0.1, 7),
                round_=0,
                name="wall",
            )
            floor = self.box(
                root,
                self.material(one["floor"], one["finish"]),
                (40, 40, 0.2),
                (0, deep - 20, -0.1),
                round_=0,
                name="floor",
            )
            if one["tiles"]:
                self.tiled(floor, one["floor"])
            if one["lower"]:
                self.box(
                    root,
                    self.material(one["lower"], "matte"),
                    (40, 0.07, 1.0),
                    (0, deep - 0.03, 0.5),
                    round_=0.01,
                    name="lower",
                )
                self.box(
                    root,
                    self.material(one["lower"], "wood"),
                    (40, 0.12, 0.08),
                    (0, deep - 0.05, 1.02),
                    round_=0.02,
                    name="rail",
                )
            self.box(
                root,
                self.material("#F6EFDC", "matte"),
                (40, 0.06, 0.16),
                (0, deep - 0.04, 0.08),
                round_=0.015,
                name="skirting",
            )
        else:
            shine = "shiny" if one["kind"] == "water" else one["finish"]
            made = self.box(
                root,
                self.material(one["color"], shine),
                (400, 400, 0.2),
                (0, 0, -0.1),
                round_=0,
                name=one["kind"],
            )
            if one["kind"] == "water":
                made.location.z = -0.16

    def tiled(self, floor, color: str) -> None:
        made = self.material(color, "toy").copy()
        tree = made.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        where, checks = tree.nodes.new("ShaderNodeTexCoord"), tree.nodes.new("ShaderNodeTexBrick")
        checks.offset, checks.inputs["Scale"].default_value = 0, 1
        c = hexed(color)
        checks.inputs["Color1"].default_value = (*c, 1)
        checks.inputs["Color2"].default_value = (*(x * 0.86 for x in c), 1)
        checks.inputs["Mortar"].default_value = (*(x * 0.45 for x in c), 1)
        for name, value in (("Mortar Size", 0.008), ("Brick Width", 0.6), ("Row Height", 0.6)):
            checks.inputs[name].default_value = value
        tree.links.new(where.outputs["Object"], checks.inputs["Vector"])
        tree.links.new(checks.outputs[0], shader.inputs["Base Color"])
        floor.data.materials[0] = made

    def stand(self, one: dict) -> None:
        self.now = []
        name = one["id"] if one["kind"] == "thing" else one.get("id", "hand")
        if one["kind"] == "hand":
            holder = self.add("hand", None, None, None, one["at"], one["turn"], one["size"])
            self.hand(one, holder)
        else:
            holder = self.whole(one, None)
            holder.location += Vector((0, -0.0017, 0.0011)) * len(
                self.roots
            )  # two flat sides in the same spot flicker
        self.roots[name], self.parts_of[name] = holder, self.now
        self.now = None

    def give(self, only: str | None = None) -> None:
        """Puts things into hands. They belong to the person then, and move with them."""
        for one in self.shot["put"]:
            who, side = one.get("in") or (None, None)
            if who not in self.roots or only not in (None, who):
                continue
            bpy.context.view_layer.update()
            # Left and right are the sides of the picture. The left hand of the person is on the right of it.
            name = "right hand" if side == "left" else "left hand"
            hand = next((made for made in self.parts_of[who] if made.name.partition(".")[0] == name), None)
            if hand is None:
                continue
            root, self.now = self.roots[who], []
            spot = root.matrix_world.inverted() @ (hand.matrix_world.translation + Vector((0, -0.07, 0.02)))
            holder = self.whole(one | {"at": [spot[k] + one["at"][k] for k in range(3)]}, root)
            self.grip(one, holder, hand)
            self.roots[one["id"]] = holder
            self.parts_of[who] += self.now
            self.now = None

    def grip(self, one: dict, holder, hand) -> None:
        """Toys stand on the hand. Other looks hold things the way they are really held."""

    def again(self, one: dict, words: str) -> None:
        """The same thing, standing there differently."""
        name = one["id"]
        new = language.changed(one, words) | {"id": name}  # before anything is gone
        for held in self.shot["put"]:
            if (held.get("in") or [None])[0] == name:
                self.roots.pop(held["id"], None)
        for made in [*self.parts_of.pop(name), self.roots.pop(name)]:
            try:
                bpy.data.objects.remove(made)
            except ReferenceError:
                continue  # it was already gone, the root is one of the parts
        self.stand(new)
        self.give(name)
        bpy.context.view_layer.update()
        if hasattr(self, "crowd"):
            for made in self.parts_of[name]:
                self.crowd.objects.link(made)

    def parts(self, name: str) -> list:
        """What a thing is made of. What somebody holds counts as a part of them, but the camera can still go there."""
        if name in self.parts_of or name not in self.roots:
            return self.parts_of.get(name, [])
        return [*self.roots[name].children_recursive]

    def bounds(self, names: list[str]) -> list[Vector]:
        graph = bpy.context.evaluated_depsgraph_get()
        spots = []
        for name in names:
            for made in self.parts(name):
                if made.type in ("MESH", "CURVE", "FONT") and made.name.split(".")[0] not in (
                    "sleeve",
                    "contact",
                ):
                    spots += corners(made, graph)
        return spots

    def look(self) -> None:
        wish = self.shot["camera"]
        names = wish["on"] or [n for n in self.roots if not n.startswith("hand")] or list(self.roots)
        spots = self.bounds(names) or [Vector((-0.5, 0, 0)), Vector((0.5, 0, 1.2))]
        around = sum({"left": -34, "right": 34, "behind": 180}.get(side, 0) for side in wish["from"])
        above = 7 + sum({"above": 26, "top": 72, "below": -15}.get(side, 0) for side in wish["from"])
        spots = self.showing(names, spots, around, above) or spots
        size = wish["size"]
        if size in ("close", "macro") and len(names) == 1 and self.somebody(names[0]):
            low, high = min(s.z for s in spots), max(s.z for s in spots)
            cut = low + (high - low) * (0.36 if size == "close" else 0.55)
            spots = [Vector((s.x, s.y, max(s.z, cut))) for s in spots]
        middle = Vector([(min(s[k] for s in spots) + max(s[k] for s in spots)) / 2 for k in range(3)])
        a, e = math.radians(around), math.radians(max(-14, min(84, above)))
        out = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        lens = 50.0
        long, short = 18 / lens, 18 / lens * 9 / 16
        across, upright = (long, short) if self.wide else (short, long)
        fill = {"macro": 1.5, "close": 1.14, "medium": 0.96, "wide": 0.66, "far": 0.36}[size]
        turn = (-out).to_track_quat("-Z", "Y")
        flat = [turn.inverted() @ (s - middle) for s in spots]
        near, far = 0.3, 400.0
        for _ in range(40):
            d = (near + far) / 2
            fits = all(
                d - p.z > 0.05
                and abs(p.x) / (d - p.z) <= across * fill
                and abs(p.y) / (d - p.z) <= upright * fill * 0.72
                for p in flat
            )
            near, far = (near, d) if fits else (d, far)
        d = far
        # The words stand in the lower part, so the subject sits a little above the middle.
        spot = (
            middle + out * d + (turn @ Vector((0, 1, 0))) * (-0.1 * upright * d * (0.6 if self.wide else 1))
        )
        if spot.z < 0.12:
            spot.z = 0.12
        data = bpy.data.cameras.new("camera")
        data.lens, data.clip_start, data.clip_end = lens, 0.02, 900
        eye = bpy.data.objects.new("camera", data)
        self.scene.collection.objects.link(eye)
        eye.location = spot
        eye.rotation_euler = turn.to_euler()
        if wish["tilt"]:
            eye.rotation_euler = (turn @ Euler((0, 0, math.radians(wish["tilt"]))).to_quaternion()).to_euler()
        data.dof.use_dof = True
        data.dof.focus_distance = d
        data.dof.aperture_fstop = max(0.4, 2.2 * 2.2 / max(0.4, d) ** 0.4)
        self.scene.camera, self.eye, self.far, self.middle = eye, eye, d, middle
        self.lamps(out, turn, d, middle)

    def standing(self):
        if not hasattr(self, "crowd"):
            self.crowd = bpy.data.collections.new("standing")
            for name, parts in self.parts_of.items():
                for made in parts if name != "place" else []:
                    self.crowd.objects.link(made)
        return self.crowd

    def showing(self, names: list[str], spots: list[Vector], around: float, above: float) -> list[Vector]:
        """Only what can be seen from there. Somebody behind a counter is framed from the counter up."""
        graph = bpy.context.evaluated_depsgraph_get()
        own = {made.name for name in names for made in self.parts(name)}
        hidden = {
            made.name
            for made in self.parts_of.get("place", [])
            if made.name.split(".")[0] in ("wall", "backdrop")
        }
        a, e = math.radians(around), math.radians(max(-14, min(84, above)))
        out = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        middle = sum(spots, Vector()) / len(spots)
        eye, found = middle + out * 30, []
        for name in names:
            for made in self.parts(name):
                if made.type not in ("MESH", "CURVE", "FONT"):
                    continue
                done = made.evaluated_get(graph)
                data = done.to_mesh()
                step = max(1, len(data.vertices) // 40)
                for number in range(0, len(data.vertices), step):
                    spot = done.matrix_world @ data.vertices[number].co
                    way, start = (spot - eye).normalized(), eye
                    for _ in range(6):
                        hit, where, _, _, what, _ = self.scene.ray_cast(graph, start, way)
                        if (
                            not hit
                            or (where - spot).length < 0.03
                            or what.name in own
                            or (where - eye).length > (spot - eye).length
                        ):
                            found.append(spot)
                            break
                        if what.name not in hidden:
                            break
                        start = where + way * 0.01
                done.to_mesh_clear()
        return found

    def somebody(self, name: str) -> bool:
        thing = self.all["things"].get(name.partition("#")[0], {"parts": []})
        return any(one["kind"] == "person" for one in thing["parts"])

    AIR = {
        # key color, key, sky color or None for the place's own, sky strength, rim color, rim
        "day": ("#FFF1D8", 3.3, None, 0.62, "#FFFFFF", 0.7),
        "warm": ("#FFEFD8", 3.0, "#FFF4E6", 0.6, "#FFE3B8", 0.9),
        "studio": ("#FFFDF8", 3.0, "#FFFFFF", 0.46, "#DDE9FF", 0.8),
        "sunset": ("#FFB067", 3.0, None, 0.55, "#FF7E8A", 1.3),
        "night": ("#9DBBFF", 1.5, "#33477E", 0.85, "#8FB2FF", 1.6),
        "cold": ("#DCEBFF", 2.4, "#BFD3EA", 0.65, "#BFE0FF", 0.9),
        "alarm": ("#FF8A7A", 2.2, "#5A1512", 0.8, "#FF4A3A", 1.8),
        "spot": ("#FFF1D6", 0.9, "#2A2D3A", 0.9, "#FFE2B4", 1.0),
    }

    def light(self) -> None:
        self.air = self.AIR[self.shot["light"]]
        world = bpy.data.worlds.new("world")
        self.scene.world = world
        world.use_nodes = True
        nodes, link = world.node_tree.nodes, world.node_tree.links.new
        nodes.clear()
        seen, ambient = nodes.new("ShaderNodeBackground"), nodes.new("ShaderNodeBackground")
        mix, path = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeLightPath")
        ambient.inputs[0].default_value = (*hexed(self.air[2] or self.sky), 1)
        ambient.inputs[1].default_value = self.air[3]
        # Behind everything the sky gets lighter toward the horizon.
        where, split = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeSeparateXYZ")
        ramp = nodes.new("ShaderNodeValToRGB")
        top = hexed(self.sky)
        low = (
            tuple(min(1, x + (1 - x) * 0.45) for x in top)
            if self.shot["light"] not in ("night", "alarm", "spot")
            else tuple(min(1, x * 1.9 + 0.004) for x in top)
        )
        ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*low, 1), (*top, 1)
        ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.0, 0.42
        link(where.outputs["Generated"], split.inputs[0])
        link(split.outputs["Z"], ramp.inputs[0])
        link(ramp.outputs[0], seen.inputs[0])
        link(path.outputs["Is Camera Ray"], mix.inputs[0])
        link(ambient.outputs[0], mix.inputs[1])
        link(seen.outputs[0], mix.inputs[2])
        link(mix.outputs[0], nodes.new("ShaderNodeOutputWorld").inputs[0])

    def lamps(self, out: Vector, turn, d: float, middle: Vector) -> None:
        key_color, key, _, _, rim_color, rim = self.air
        right, up = turn @ Vector((1, 0, 0)), Vector((0, 0, 1))

        def aimed(made, way):
            made.rotation_euler = (-way).to_track_quat("-Z", "Y").to_euler()

        flat = Vector((out.x, out.y, 0))
        flat = flat.normalized() if flat.length > 0.05 else Vector((0, -1, 0))
        sun = bpy.data.lights.new("key", "SUN")
        sun.energy, sun.angle, sun.color = key, math.radians(14), hexed(key_color)
        made = bpy.data.objects.new("key", sun)
        self.scene.collection.objects.link(made)
        aimed(made, (flat * 0.75 - right * 0.62 + up * 0.95).normalized())
        for name, way, wide, strong, color in (
            ("rim", (-flat * 0.8 + right * 0.7 + up * 0.75), 0.5, 26 * rim, rim_color),
            ("fill", (flat * 0.9 + right * 0.85 + up * 0.25), 0.9, 9, "#FFFFFF"),
        ):
            lamp = bpy.data.lights.new(name, "AREA")
            reach = min(d * 0.8, 6.0)
            lamp.shape, lamp.size, lamp.color = "DISK", reach * wide, hexed(color)
            lamp.energy = (
                strong
                * reach
                * reach
                * (0.45 if self.shot["light"] in ("night", "spot") and name == "fill" else 1)
            )
            made = bpy.data.objects.new(name, lamp)
            self.scene.collection.objects.link(made)
            way = way.normalized()
            made.location = middle + way * reach
            aimed(made, way)
            if name == "rim" and hasattr(
                made, "light_linking"
            ):  # only on what stands there, and no wall is in its way
                made.light_linking.receiver_collection = self.standing()
                made.light_linking.blocker_collection = self.standing()
        if self.shot["light"] == "spot":
            lamp = bpy.data.lights.new("spot", "SPOT")
            lamp.energy, lamp.spot_size, lamp.spot_blend, lamp.shadow_soft_size = (
                340 * 2.2**2,
                math.radians(34),
                0.5,
                0.3,
            )
            lamp.color = hexed(key_color)
            made = bpy.data.objects.new("spot", lamp)
            self.scene.collection.objects.link(made)
            way = (flat * 0.5 - right * 0.25 + up * 1.2).normalized()
            made.location = middle + way * 6.5
            aimed(made, way)


def corners(made, graph) -> list[Vector]:
    """The eight corners around something. Blender guesses them for a rope, so there we look at every point."""
    done = made.evaluated_get(graph)
    if made.type == "MESH":
        return [done.matrix_world @ Vector(corner) for corner in done.bound_box]
    data = done.to_mesh()
    found = [tuple(vertex.co) for vertex in data.vertices] or [(0, 0, 0)]
    done.to_mesh_clear()
    low, high = ([how(spot[k] for spot in found) for k in range(3)] for how in (min, max))
    return [
        done.matrix_world @ Vector((x, y, z))
        for x in (low[0], high[0])
        for y in (low[1], high[1])
        for z in (low[2], high[2])
    ]


def curved(points: list, steps: int = 8) -> list:
    """A soft line through all the points."""
    if len(points) < 3:
        return list(points)
    closed = points[0] == points[-1]
    whole = [points[-2] if closed else points[0], *points, points[1] if closed else points[-1]]
    found = []
    for a, b, c, d in zip(whole, whole[1:], whole[2:], whole[3:], strict=False):
        for k in range(steps):
            t = k / steps
            found.append(
                tuple(
                    0.5
                    * (
                        2 * q
                        + (r - p) * t
                        + (2 * p - 5 * q + 4 * r - s) * t * t
                        + (3 * q - p - 3 * r + s) * t**3
                    )
                    for p, q, r, s in zip(a, b, c, d, strict=True)
                )
            )
    return [*found, points[-1]]


# ---------------------------------------------------------------- drawing


def built(scene: dict, shot: dict, wide: bool) -> Set:
    """One shot in the look of its video."""
    if scene.get("finish") != "case":
        return Set(scene, shot, wide)
    import case

    return type("Dark", (case.Case, Set), {})(scene, shot, wide)


def cleaner() -> bool:
    """Whether this Blender can take the noise out. The one from blender.org can, some others can't."""
    try:
        import _cycles

        return bool(_cycles.with_openimagedenoise)
    except (ImportError, AttributeError):
        return False


def drawn(set_: Set, width: int, height: int, samples: int, clear: bool = False) -> None:
    """Cycles, because it needs no graphics card. Soft shadows, few rays, and a filter that takes the noise out."""
    scene, it = set_.scene, set_.scene.render
    it.engine = "CYCLES"
    it.resolution_x, it.resolution_y, it.resolution_percentage = width, height, 100
    it.film_transparent = clear
    it.image_settings.file_format = "PNG"
    it.image_settings.color_mode = "RGBA" if clear else "RGB"
    it.image_settings.compression = 20
    it.use_persistent_data = True
    rays = scene.cycles
    rays.device = "CPU"
    clean = cleaner()
    rays.samples = samples if clean else samples * 5
    rays.use_adaptive_sampling, rays.adaptive_threshold = True, 0.04
    rays.max_bounces, rays.diffuse_bounces, rays.glossy_bounces = 5, 3, 2
    rays.transmission_bounces, rays.transparent_max_bounces = 4, 8
    rays.caustics_reflective = rays.caustics_refractive = False
    rays.sample_clamp_indirect = 3.0
    rays.use_denoising = clean
    threads = int(os.environ.get("NOFLOP_THREADS", "0"))
    if threads:
        it.threads_mode, it.threads = "FIXED", threads
    try:
        scene.view_settings.view_transform = "Khronos PBR Neutral"
    except TypeError:
        scene.view_settings.view_transform = "Standard"


def write(set_: Set, target: Path) -> None:
    set_.scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)


def still(set_: Set, target: Path, width: int, height: int, samples: int) -> None:
    drawn(set_, width, height, samples)
    write(set_, target)


ROOM = 1.7  # how much more than the picture is drawn of something that moves


class Layers:
    """One shot, cut into the pieces that move. Every piece is drawn on its own, with the light of the whole set."""

    def __init__(self, set_: Set, shot: dict, out: Path, width: int, height: int, samples: int) -> None:
        self.set, self.shot, self.out = set_, shot, out
        self.width, self.height, self.samples = width, height, samples
        out.mkdir(parents=True, exist_ok=True)
        moving = [one["id"] for one in shot["moves"] if one["id"] != "camera"]
        self.movers = [one for one in shot["put"] if one["id"] in moving][:7]
        self.calm: list[dict] = []  # people who stay where they are, see alive.py
        self.shown: tuple | None = None
        self.unseen: set[str] = set()  # drawn on its own, but it still stands there and throws its shadow
        self.eye = set_.eye
        turn = self.eye.rotation_euler.to_quaternion()
        self.right, self.up, self.back = (turn @ Vector(way) for way in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
        self.sensor = 36.0 / 50.0  # the longer side of the picture, one meter away
        self.long = max(width, height)

    def deep(self, spot: Vector) -> float:
        return max(0.05, -(spot - self.eye.location).dot(self.back))

    def seen(self, spot: Vector) -> tuple[float, float]:
        """Where something is in the picture, in dots from the left and the top."""
        way, deep = spot - self.eye.location, self.deep(spot)
        scale = self.long / (self.sensor * deep)
        return self.width / 2 + way.dot(self.right) * scale, self.height / 2 - way.dot(self.up) * scale

    def frame(self, box=None, scale: float = 1.0) -> tuple[int, int]:
        """Draw only this part, which may be outside of the picture. Gives its corner in dots."""
        it, data = self.set.scene.render, self.eye.data
        data.sensor_fit = "VERTICAL" if self.height >= self.width else "HORIZONTAL"
        width, height = round(self.width * scale), round(self.height * scale)
        if box is None:
            data.sensor_width = data.sensor_height = 36.0
            it.resolution_x, it.resolution_y, it.use_border = width, height, False
            return 0, 0
        wide, high = round(width * ROOM / 2) * 2, round(height * ROOM / 2) * 2
        data.sensor_height, data.sensor_width = 36.0 * high / height, 36.0 * wide / width
        it.resolution_x, it.resolution_y, it.use_border, it.use_crop_to_border = wide, high, True, True
        off_x, off_y = (wide - width) / 2, (high - height) / 2
        left, top, right, low = (v * scale for v in box)
        left, right = max(0, math.floor(left + off_x)), min(wide, math.ceil(right + off_x))
        top, low = max(0, math.floor(top + off_y)), min(high, math.ceil(low + off_y))
        if right - left < 4 or low - top < 4:
            raise ValueError("it is not in the picture")
        it.border_min_x, it.border_max_x = left / wide, right / wide
        it.border_min_y, it.border_max_y = 1 - low / high, 1 - top / high
        return round((left - off_x) / scale), round((top - off_y) / scale)

    def box_of(self, name: str, more: float = 0.04) -> tuple[float, float, float, float]:
        spots = [self.seen(spot) for spot in self.set.bounds([name])]
        edge = more * self.long
        return (min(x for x, _ in spots) - edge, min(y for _, y in spots) - edge,
                max(x for x, _ in spots) + edge, max(y for _, y in spots) + edge)  # fmt: skip

    def show(self, seen: list, gone: list) -> None:
        """Only `seen` is looked at. The rest still gives light and shadow, except what is `gone`."""
        wanted = {made.name for made in seen}
        out = {made.name for made in gone}
        now = frozenset(wanted), frozenset(out), frozenset(self.unseen)
        if now == self.shown:  # touching nothing saves Blender a lot of work
            return
        self.shown = now
        for made in self.set.scene.objects:
            if made.type in ("MESH", "CURVE", "FONT"):
                made.hide_render = made.name in out
                made.visible_camera = (
                    (not wanted or made.name in wanted)
                    and made.name not in self.unseen
                    and not made.get("unseen")
                )

    def in_front(self, one: dict) -> list:
        """What stands between us and it, for example the counter somebody is behind."""
        set_, own = self.set, {made.name for made in self.set.parts_of[one["id"]]}
        graph = bpy.context.evaluated_depsgraph_get()
        others = {thing["id"] for thing in [*self.movers, *self.calm]}
        groups = [parts for kind, parts in set_.groups if kind == "part"]
        # What somebody holds is a part of that person already, see Set.give, so it is not in parts_of itself.
        alone = [thing["id"] for thing in self.shot["put"] if thing["id"] in set_.parts_of]
        groups += [set_.parts_of[name] for name in alone if name not in others]
        near = min((self.deep(spot) for spot in set_.bounds([one["id"]])), default=0)
        found, whose = [], {}
        for number, parts in enumerate(groups):
            for made in parts:
                whose[made.name] = number
            spots = [
                spot
                for made in parts
                if made.type in ("MESH", "CURVE", "FONT")
                for spot in corners(made, graph)
            ]
            if spots and max(self.deep(spot) for spot in spots) < near:
                found.append(number)
        hits: dict[int, int] = {}
        total = 0
        for made in set_.parts_of[one["id"]]:
            if made.type not in ("MESH", "CURVE", "FONT"):
                continue
            done = made.evaluated_get(graph)
            data = done.to_mesh()
            for number in range(0, len(data.vertices), max(1, len(data.vertices) // 30)):
                spot = done.matrix_world @ data.vertices[number].co
                start = self.eye.location.copy()
                way, total = (spot - start).normalized(), total + 1
                for _ in range(5):
                    hit, where, _, _, what, _ = set_.scene.ray_cast(graph, start, way)
                    if (
                        not hit
                        or what.name in own
                        or (where - self.eye.location).length > (spot - self.eye.location).length - 0.01
                    ):
                        break
                    if what.name in whose:
                        hits[whose[what.name]] = hits.get(whose[what.name], 0) + 1
                    start = where + way * 0.01
            done.to_mesh_clear()
        found += [number for number, count in hits.items() if number not in found and count > total * 0.02]
        return [made for number in found for made in groups[number]]

    def cut(self, name: str, box, seen: list, gone: list) -> dict:
        self.show(seen, gone)
        return self.picture(name, box)

    def picture(self, name: str, box) -> dict:
        x, y = self.frame(box)
        write(self.set, self.out / f"{name}.png")
        it = self.set.scene.render
        wide = (it.border_max_x - it.border_min_x) * it.resolution_x
        high = (it.border_max_y - it.border_min_y) * it.resolution_y
        return {"file": f"{name}.png", "x": x, "y": y, "size": [round(wide), round(high)]}

    def filled(self, piece: dict) -> dict:
        """The counter in front of somebody, with everything that stands on it. Without this, the counter covered the
        pan. Only its outline counts. What is inside comes out of the big picture, where nothing is missing."""
        own = pixels(self.out / piece["file"])
        save(inside(own, pixels(self.out / "base.png"), piece["x"], piece["y"]), self.out / piece["file"])
        return piece

    def clear(self) -> None:
        drawn(self.set, self.width, self.height, self.samples, clear=True)

    def changes(self, name: str) -> list[dict]:
        own = [move for move in self.shot["moves"] if move["id"] == name and move["do"] == "then"][:3]
        return sorted(own, key=lambda move: move["from"])

    def adds(self, look: dict, one: dict, file: str, how) -> None:
        """What a picture of somebody gets on top, see alive.py. Toys stand still."""

    def again(self, one: dict, change: dict) -> bool:
        try:
            self.shown = None
            self.set.again(one, change["words"])
        except (language.Unclear, KeyError) as problem:
            print("NOTE", f"shot {self.shot['number']}: {one['id']} then: {problem}")
            return False
        return True

    def after(self, one: dict, change: dict, file: str, how) -> list[dict]:
        """What it looks like from that moment on."""
        if not self.again(one, change):
            return []
        return [how(file, self.box_of(one["id"])) | {"from": change["from"]}]

    def draw(self) -> dict:
        set_ = self.set
        everything = {one["id"]: set_.parts_of[one["id"]] for one in self.movers}
        drawn(set_, self.width, self.height, self.samples)
        self.show([], [made for parts in everything.values() for made in parts])
        self.frame()
        write(set_, self.out / "base.png")
        found = [{"file": "base.png", "kind": "base", "deep": 1.12}]
        moving = {made.name for parts in everything.values() for made in parts}
        found[0]["people"] = self.people([made for made in set_.scene.objects if made.name not in moving])
        order = sorted(  # from the back to the front, and labels lie on top of everything
            [*self.movers, *self.calm],
            key=lambda one: (
                one["kind"] == "label",
                -self.deep(self.set.roots[one["id"]].matrix_world.translation),
            ),
        )
        for one in order:
            try:
                found += self.piece(one, everything)
            except ValueError as problem:
                print("NOTE", f"shot {self.shot['number']}: {one['id']}: {problem}")
        moves = [move for move in self.shot["moves"] if move["do"] != "then"]
        return {
            "number": self.shot["number"],
            "width": self.width,
            "height": self.height,
            "far": 1.0,
            "finish": set_.all.get("finish") or "toy",
            "layers": found,
            "moves": moves,
        }

    def piece(self, one: dict, everything: dict) -> list[dict]:
        return self.mover(one, everything)

    def people(self, parts: list) -> list:
        """The head and the whole body of everybody whose head is in the picture. A closer view keeps the heads on.
        Only the dark look has figures with a skull, the toys are looked after by their size."""
        found = []
        for skull in [made for made in parts if made.name.partition(".")[0] == "skull"]:
            body = [made for made in skull.parent.children if made.type == "MESH"]
            head = [made for made in body if made.name.partition(".")[0] in ("skull", "hair")]
            both = []
            for own in (head, body):
                spots = [self.seen(made.matrix_world @ Vector(at)) for made in own for at in made.bound_box]
                across, down = [x for x, _ in spots], [y for _, y in spots]
                both.append([min(across), min(down), max(across), max(down)])
            if both[0][1] > -0.02 * self.long and both[0][2] > 0 and both[0][0] < self.width:
                found.append(both)
        return found

    def mover(self, one: dict, everything: dict) -> list[dict]:
        set_, name = self.set, one["id"]
        file = name.replace("#", "-")
        others = [made for other, parts in everything.items() if other != name for made in parts]
        front, box = [] if one["kind"] == "label" else self.in_front(one), self.box_of(name)
        root = set_.roots[name].matrix_world.translation.copy()
        spots = set_.bounds([name])
        middle = Vector([(min(s[k] for s in spots) + max(s[k] for s in spots)) / 2 for k in range(3)])
        without = [*others, *front]  # a counter somebody stands behind would put the lower half in the dark

        def how(file: str, box) -> dict:
            self.clear()
            return self.cut(file, box, set_.parts_of[name], without)

        layer = how(file, box) | {
            "id": name,
            "foot": self.seen(root),
            "middle": self.seen(middle),
            "meter": self.long / (self.sensor * self.deep(root)),
            "deep": self.deep(root) / set_.far,
            "right": list(self.right),
            "up": list(self.up),
            "back": list(self.back),
            "shadow": None,
            "poses": [],
            "people": self.people(set_.parts_of[name]),
        }
        self.adds(layer, one, file, how)
        if one["kind"] == "label":  # a closer view shows all of it or nothing
            layer["words"], layer["label"] = [list(self.box_of(name, 0.0))], True
        drawn(set_, self.width, self.height, self.samples)
        if one["kind"] not in ("hand", "label"):
            layer["shadow"] = self.shadow(file, name, others)
        found = [layer]
        if front:
            left, top, right, low = box
            verbs = {move["do"] for move in self.shot["moves"] if move["id"] == name}
            if verbs & {"enters", "leaves", "moves"}:
                left, right = 0, self.width
            box = (
                max(0, left - 0.08 * self.long),
                max(0, top),
                min(self.width, right + 0.08 * self.long),
                min(self.height, low + 0.12 * self.long),
            )
            drawn(set_, self.width, self.height, self.samples, clear=True)
            piece = self.cut(f"{file}-front", box, front, [*others, *set_.parts_of[name]])
            found.append(self.filled(piece) | {"kind": "front", "deep": 1.12})
        for number, change in enumerate(self.changes(name), 2):
            layer["poses"] += self.after(one, change, f"{file}-{number}", how)
            everything[name] = set_.parts_of[name]
        return found

    def shadow(self, file: str, name: str, others: list) -> dict | None:
        """The same picture with and without it. What gets darker is its shadow."""
        import numpy

        own = {made.name for made in self.set.parts_of[name]}
        self.show([made for made in self.set.scene.objects if made.name not in own], others)
        self.frame(scale=0.5)
        target = self.out / f"{file}-shadow.png"
        write(self.set, target)
        with_, without = pixels(target), pixels(self.out / "base.png")
        high, wide = with_.shape[:2]
        without = without[: high * 2, : wide * 2].reshape(high, 2, wide, 2, 4).mean(axis=(1, 3))
        ratio = (with_[..., :3] + 0.02) / (without[..., :3] + 0.02)
        dark = numpy.clip(1 - ratio.mean(axis=2), 0, 0.85)
        # Thin lines are only the edges of things that were drawn a hair differently. A shadow is a soft patch.
        dark = around_each(around_each(dark, 2, numpy.minimum), 2, numpy.maximum)
        dark = numpy.clip((soft(dark, 2) - 0.035) / 0.965, 0, 1)
        rows, columns = numpy.nonzero(dark > 0.004)
        if len(rows) < 12:
            target.unlink()
            return None
        top, low, left, right = rows.min(), rows.max() + 1, columns.min(), columns.max() + 1
        made = numpy.zeros((low - top, right - left, 4), dtype=numpy.float32)
        made[..., 3] = dark[top:low, left:right]
        save(made, target)
        return {"file": target.name, "x": int(left * 2), "y": int(top * 2), "scale": 2}


def layers_of(
    scene: dict, shot: dict, wide: bool, folder: Path, size: tuple[int, int], samples: int
) -> Layers:
    """Toys are slid around like on a table. In the dark look people breathe and move their hands."""
    kind = Layers
    if scene.get("finish") == "case":
        import alive

        kind = type("Alive", (alive.Living, Layers), {})
    return kind(built(scene, shot, wide), shot, folder, *size, samples)


def around_each(what, reach: int, how):
    """The darkest or the lightest of the dots around every dot."""
    import numpy

    for axis in (0, 1):
        found = what
        for step in range(1, reach + 1):
            found = how(found, how(numpy.roll(what, step, axis), numpy.roll(what, -step, axis)))
        what = found
    return what


def inside(own, whole, x: int, y: int):
    """The outline of one picture, filled with the big picture it was cut out of. `x` and `y` say where it was."""
    import numpy

    high, wide = own.shape[:2]
    left, top = max(0, x), max(0, y)
    right, low = min(whole.shape[1], x + wide), min(whole.shape[0], y + high)
    # Out of focus, single dots are solid by chance. Only where all dots around are solid too, it is really inside.
    solid = numpy.pad((own[..., 3] > 0.99).astype(numpy.float32), 2, mode="edge")
    full = (soft(solid, 2) > 0.99)[2:-2, 2:-2, None]
    more = numpy.zeros_like(own[..., :3])
    part = slice(top - y, low - y), slice(left - x, right - x)
    more[part] = whole[top:low, left:right, :3] - own[part][..., :3]
    # Behind a soft edge, the big picture shows the wall too, and that would shine over whoever walks past. So the edge
    # keeps its own color, and only what changed right next to it goes on into it.
    more, known = more * full, full
    for step, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1)) * 4:
        take = numpy.roll(known, step, axis) & ~known
        more, known = numpy.where(take, numpy.roll(more, step, axis), more), known | take
    wider = soft(more * full, 12) / numpy.maximum(soft(full.astype(numpy.float32), 12), 0.25)
    made = own.copy()
    made[..., :3] = numpy.clip(own[..., :3] + numpy.where(known, more, wider), 0, 1)
    return made


def soft(what, reach: int):
    import numpy

    for axis in (0, 1):
        what = sum(numpy.roll(what, step, axis) for step in range(-reach, reach + 1)) / (2 * reach + 1)
    return what


def pixels(source: Path):
    """The picture as numbers, first line on top."""
    import numpy

    image = bpy.data.images.load(str(source))
    wide, high = image.size
    found = numpy.empty(wide * high * 4, dtype=numpy.float32)
    image.pixels.foreach_get(found)
    bpy.data.images.remove(image)
    return found.reshape(high, wide, 4)[::-1]


def save(what, target: Path) -> None:
    high, wide = what.shape[:2]
    image = bpy.data.images.new("save", wide, high, alpha=True)
    image.pixels.foreach_set(what[::-1].ravel())
    image.filepath_raw, image.file_format = str(target), "PNG"
    image.save()
    bpy.data.images.remove(image)


def picture_size(words: str, wide: bool) -> tuple[int, int]:
    a, _, b = words.partition("x")
    return (int(a), int(b)) if b else ((1920, 1080) if wide else (1080, 1920))


def main(words: list[str]) -> None:
    source, command, *rest = words
    raw = json.loads(Path(source).read_text("utf-8"))
    ready = "case_library.json" if raw.get("finish") == "case" else "library.json"
    library = json.loads((HERE / ready).read_text("utf-8"))
    scene, wrong = language.understand(raw, library)
    for line in wrong:
        print("NOTE", line)
    options = dict(word[2:].partition("=")[::2] for word in rest if word.startswith("--"))
    rest = [word for word in rest if not word.startswith("--")]
    wide, samples = bool(raw.get("wide")), int(options.get("samples", 14))
    width, height = picture_size(options.get("size", ""), wide)
    only = options.get("shots", "").split(",") if options.get("shots") else None
    shots = [one for one in scene["shots"] if not only or str(one["number"]) in only]
    if command == "still":
        shot = next(one for one in scene["shots"] if str(one["number"]) == rest[0])
        still(built(scene, shot, wide), Path(rest[1]).resolve(), width, height, samples)
    elif command == "layers":
        for shot in shots:
            folder = Path(rest[0]).resolve() / f"shot-{shot['number']}"
            try:
                found = layers_of(scene, shot, wide, folder, (width, height), samples).draw()
            except Exception as problem:  # noqa: BLE001 - one shot that fails leaves the others alone
                last = traceback.extract_tb(problem.__traceback__)[-1]
                broke = f"{type(problem).__name__} in {last.name}, line {last.lineno}"
                print("FAILED", shot["number"], f"{broke}: {problem}")
                continue
            (folder / "shot.json").write_text(json.dumps(found), "utf-8")
            print("DONE", shot["number"], flush=True)
    elif command == "save":
        shot = next(one for one in scene["shots"] if len(rest) < 2 or str(one["number"]) == rest[1])
        built(scene, shot, wide)
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(rest[0]).resolve()))
    else:
        raise SystemExit("still, layers or save")


if __name__ == "__main__" and "--" in sys.argv:
    main(sys.argv[sys.argv.index("--") + 1 :])
