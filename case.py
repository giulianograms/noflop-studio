"""The dark look: life-size figures that glow in the color of their part in the story, rooms at night, one lamp.

It sits on top of scene.py and changes what things are made of, how people look, and the light. What is written stays
the same language. Labels with a thin line that points at something only exist here.
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy
import figure
import language
import numpy as np
from language import hexed
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
WOMAN = ("long", "bun")
KEYS = {"keyboard": 0.027, "runkey": 0.022, "laptop": 0.0215}
"""What people type on, and how high its keys are."""


def crosses(start: tuple, end: tuple, card: tuple) -> bool:
    """Does a line go through a label, or does it end on it?"""
    x, y, wide, high = card
    spots = [
        (start[0] + (end[0] - start[0]) * k / 24, start[1] + (end[1] - start[1]) * k / 24) for k in range(25)
    ]
    return any(abs(a - x) < wide and abs(b - y) < high for a, b in spots)


class Case:
    """Goes in front of Set."""

    AIR = {
        # key color, key, sky color or None for the place's own, sky strength, rim color, rim
        "day": ("#E9EEF2", 1.0, "#9FB0BE", 0.5, "#DCE8F0", 0.8),
        "warm": ("#FFC58A", 0.8, "#6B5038", 0.42, "#FFD9A8", 0.8),
        "studio": ("#F4F1EA", 1.0, "#6C7178", 0.4, "#FFFFFF", 1.0),
        "sunset": ("#FF9A55", 1.1, "#6B4236", 0.4, "#FF9A66", 1.0),
        "night": ("#DCE4F2", 0.8, "#4A5A74", 0.42, "#B9CCF2", 0.9),
        "cold": ("#D6E6EC", 0.9, "#5E717B", 0.46, "#CFE6F2", 0.9),
        "alarm": ("#FF4430", 1.0, "#5A1A16", 0.42, "#FF5A46", 1.2),
        "spot": ("#FFF1DC", 1.0, "#1E2229", 0.3, "#FFF1DC", 0.9),
    }

    def __init__(self, scene: dict, shot: dict, wide: bool) -> None:
        self.notes: list[dict] = []
        self.bodies: dict[tuple, tuple] = {}
        self.folks: dict[str, list] = {}  # everybody, under the name of what was put there, see alive.py
        self.arrived: list[dict] = []
        self.pressing: dict[str, tuple] = {}
        self.cards: list[tuple] = []  # where the labels are: middle, half their size and the dot
        super().__init__(scene, shot, wide)
        font = HERE / "fonts" / "Inter-Regular.ttf"
        small = HERE / "fonts" / "DMMono-Medium.ttf"
        self.thin = bpy.data.fonts.load(str(font))
        self.mono = bpy.data.fonts.load(str(small))
        for note in self.notes:
            self.note(note)

    # ------------------------------------------------------------ what things are made of

    def material(self, color: str, finish: str = "toy"):
        made = super().material(color, "plain" if finish == "toy" else finish)
        if finish == "glow" and not made.get("case"):
            made["case"] = True
            shader = next(n for n in made.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            shader.inputs["Emission Strength"].default_value = 1.35
        return made

    def fresh(self, key: tuple):
        """A new material with nothing in it."""
        if key in self.materials:
            return self.materials[key], None, None
        made = bpy.data.materials.new(" ".join(str(word) for word in key))
        made.use_nodes = True
        made.node_tree.nodes.clear()
        self.materials[key] = made
        return made, made.node_tree.nodes, made.node_tree.links.new

    def role(self, color: str, part: str = "skin", code: bool = False):
        """The skin of a figure. Where it turns away from us it glows, so it stands out from any dark room."""
        made, nodes, link = self.fresh(("role", color, part, code))
        if nodes is None:
            return made
        c = Vector(hexed(color))
        soft = {"skin": 0.42, "shirt": 0.3, "pants": 0.2, "hair": 0.14, "shoes": 0.1}[part]
        body, light = nodes.new("ShaderNodeBsdfPrincipled"), nodes.new("ShaderNodeEmission")
        body.inputs["Base Color"].default_value = (*(c * soft + Vector((0.01, 0.01, 0.012))), 1)
        body.inputs["Roughness"].default_value = 0.5
        edge, curve = nodes.new("ShaderNodeLayerWeight"), nodes.new("ShaderNodeMath")
        edge.inputs["Blend"].default_value = 0.32
        curve.operation, curve.inputs[1].default_value = "POWER", 1.7
        link(edge.outputs["Facing"], curve.inputs[0])
        strong, own = nodes.new("ShaderNodeMath"), nodes.new("ShaderNodeMath")
        strong.operation, strong.inputs[1].default_value = "MULTIPLY", 1.5 if part != "hair" else 1.1
        own.operation = "ADD"
        own.inputs[1].default_value = {"skin": 0.1, "shirt": 0.07, "pants": 0.05}.get(part, 0.03)
        link(curve.outputs[0], strong.inputs[0])
        link(strong.outputs[0], own.inputs[0])
        out = own
        if code:  # fine marks all over, like something made of data
            where, grid = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeVectorMath")
            grid.operation, grid.inputs[1].default_value = "SNAP", (0.0052, 0.0052, 0.0088)
            dice, rare = nodes.new("ShaderNodeTexWhiteNoise"), nodes.new("ShaderNodeMath")
            rare.operation, rare.inputs[1].default_value = "GREATER_THAN", 0.72
            link(where.outputs["Object"], grid.inputs[0])
            link(grid.outputs[0], dice.inputs[0])
            link(dice.outputs[0], rare.inputs[0])
            more, out = nodes.new("ShaderNodeMath"), nodes.new("ShaderNodeMath")
            more.operation, more.inputs[1].default_value = "MULTIPLY", 0.42
            out.operation = "ADD"
            link(rare.outputs[0], more.inputs[0])
            link(more.outputs[0], out.inputs[0])
            link(own.outputs[0], out.inputs[1])
        light.inputs[0].default_value = (*c, 1)
        link(out.outputs[0], light.inputs[1])
        both, end = nodes.new("ShaderNodeAddShader"), nodes.new("ShaderNodeOutputMaterial")
        link(body.outputs[0], both.inputs[0])
        link(light.outputs[0], both.inputs[1])
        link(both.outputs[0], end.inputs[0])
        # The glow is weak and big. Aiming at every one of its hundred thousand faces takes long and gains nothing.
        if hasattr(made, "cycles"):
            made.cycles.emission_sampling = "NONE"
        return made

    def shade(self, wide: float, deep: float):
        """Dark in the middle and nothing at the edge, for the floor right under a shoe."""
        made, nodes, link = self.fresh(("shade", wide, deep))
        if nodes is None:
            return made
        where, shape, far = (
            nodes.new(f"ShaderNode{kind}") for kind in ("TexCoord", "VectorMath", "VectorMath")
        )
        shape.operation, shape.inputs[1].default_value = "MULTIPLY", (1 / wide, 1 / deep, 0)
        far.operation = "LENGTH"
        soft = nodes.new("ShaderNodeMapRange")
        soft.interpolation_type = "SMOOTHSTEP"
        for number, value in enumerate((0.25, 1.0, 0.85, 0.0), 1):
            soft.inputs[number].default_value = value
        through, black = nodes.new("ShaderNodeBsdfTransparent"), nodes.new("ShaderNodeEmission")
        black.inputs[1].default_value = 0.0
        both, end = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeOutputMaterial")
        link(where.outputs["Object"], shape.inputs[0])
        link(shape.outputs[0], far.inputs[0])
        link(far.outputs["Value"], soft.inputs[0])
        link(soft.outputs[0], both.inputs[0])
        link(through.outputs[0], both.inputs[1])
        link(black.outputs[0], both.inputs[2])
        link(both.outputs[0], end.inputs[0])
        return made

    def pure(self, color: str, strength: float = 1.0, clear: float = 0.0):
        """Only its own light, and nothing falls on it. For labels and for what is behind a window."""
        made, nodes, link = self.fresh(("pure", color, strength, clear))
        if nodes is None:
            return made
        light, end = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeOutputMaterial")
        light.inputs[0].default_value, light.inputs[1].default_value = (*hexed(color), 1), strength
        last = light
        if clear:
            last, through = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeBsdfTransparent")
            last.inputs[0].default_value = clear
            link(light.outputs[0], last.inputs[1])
            link(through.outputs[0], last.inputs[2])
        link(last.outputs[0], end.inputs[0])
        return made

    def city(self, parent, color: str, wide: float, high: float, at, turn) -> None:
        """A town at night, far away and out of focus: round lights, more of them near the ground."""
        made, nodes, link = self.fresh(("city", color, wide, high))
        if nodes is not None:
            where, cells = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeTexVoronoi")
            stretch, split = nodes.new("ShaderNodeMapping"), nodes.new("ShaderNodeSeparateXYZ")
            stretch.inputs["Scale"].default_value = (1, 0, 1)
            cells.inputs["Scale"].default_value = 11
            link(where.outputs["Object"], stretch.inputs[0])
            link(stretch.outputs[0], cells.inputs["Vector"])
            disc, dice = nodes.new("ShaderNodeMapRange"), nodes.new("ShaderNodeSeparateColor")
            for name, value in (("From Min", 0.3), ("From Max", 0.26), ("To Min", 0), ("To Max", 1)):
                disc.inputs[name].default_value = value
            link(cells.outputs["Distance"], disc.inputs[0])
            link(cells.outputs["Color"], dice.inputs[0])
            link(where.outputs["Object"], split.inputs[0])
            height, lit = nodes.new("ShaderNodeMapRange"), nodes.new("ShaderNodeMath")
            for name, value in (
                ("From Min", -high / 2),
                ("From Max", high * 0.42),
                ("To Min", 0.25),
                ("To Max", 1.02),
            ):
                height.inputs[name].default_value = value
            link(split.outputs["Z"], height.inputs[0])
            lit.operation = "GREATER_THAN"
            link(dice.outputs[0], lit.inputs[0])
            link(height.outputs[0], lit.inputs[1])
            on, much = nodes.new("ShaderNodeMath"), nodes.new("ShaderNodeMath")
            on.operation, much.operation = "MULTIPLY", "MULTIPLY"
            link(disc.outputs[0], on.inputs[0])
            link(lit.outputs[0], on.inputs[1])
            link(on.outputs[0], much.inputs[0])
            link(dice.outputs[1], much.inputs[1])
            tint, light = nodes.new("ShaderNodeValToRGB"), nodes.new("ShaderNodeEmission")
            stops = tint.color_ramp.elements
            stops[0].color, stops[1].color = (*hexed("#FF9C45"), 1), (*hexed("#8FC7E8"), 1)
            middle = stops.new(0.55)
            middle.color = (*hexed("#FFE2B0"), 1)
            link(dice.outputs[2], tint.inputs[0])
            link(tint.outputs[0], light.inputs[0])
            link(much.outputs[0], light.inputs[1])
            sky, both = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeAddShader")
            sky.inputs[0].default_value, sky.inputs[1].default_value = (*hexed(color), 1), 0.55
            link(sky.outputs[0], both.inputs[0])
            link(light.outputs[0], both.inputs[1])
            link(both.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs[0])
        self.box(parent, made, (wide, 0.01, high), at, turn, 0, "city")

    # ------------------------------------------------------------ shapes only this look has

    def flat_shape(self, one: dict, parent, material, at, turn) -> None:
        if one["kind"] == "city":
            self.city(
                parent,
                self.painted(one.get("color", "#0E1626")),
                one["numbers"][0],
                one["numbers"][1],
                at,
                turn,
            )
        else:
            super().flat_shape(one, parent, material, at, turn)

    def text(self, parent, material, say, high, at=(0, 0, 0), turn=(0, 0, 0), widest=None):
        made = super().text(parent, material, say, high * 0.98, at, turn, None)
        if not hasattr(self, "thin"):
            self.thin = bpy.data.fonts.load(str(HERE / "fonts" / "Inter-Regular.ttf"))
        made.data.font, made.data.space_character = self.thin, 1.06
        made.data.extrude = min(0.004, high * 0.02)
        bpy.context.view_layer.update()
        if widest and made.dimensions.x > widest:
            made.scale = (widest / made.dimensions.x,) * 3
        return made

    def surface(self, name: str, points, faces, material, parent, at=(0, 0, 0), calm: int = 1):
        data = bpy.data.meshes.new(name)
        data.from_pydata(points.tolist(), [], faces.tolist())
        data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
        self.calm(data, calm)
        return self.add(name, data, material, parent, at)

    @staticmethod
    def calm(data, often: int) -> None:
        """Every corner goes halfway to the middle of the ones next to it. Done to the shape itself and not on top of
        it, so a crowd can share one shape."""
        ends = np.empty(len(data.edges) * 2, np.int32)
        data.edges.foreach_get("vertices", ends)
        one, other = ends[::2], ends[1::2]
        spots = np.empty(len(data.vertices) * 3, np.float32)
        data.vertices.foreach_get("co", spots)
        spots, many = spots.reshape(-1, 3), len(data.vertices)
        near = np.maximum(1, np.bincount(ends, minlength=many))
        for _ in range(often):
            total = [
                np.bincount(one, spots[other, k], many) + np.bincount(other, spots[one, k], many)
                for k in range(3)
            ]
            spots = 0.5 * spots + 0.5 * np.stack(total, 1) / near[:, None]
        data.vertices.foreach_set("co", spots.astype(np.float32).ravel())
        data.update()

    # ------------------------------------------------------------ people

    def person(self, who: dict, root, doing: dict) -> None:
        color = self.painted(who.get("color") or "#F1EDE4")
        code = "code" in who["extras"]
        if doing.get("body") == "lies":
            root.rotation_euler = (math.radians(-90), 0, root.rotation_euler[2])
            root.location.z += 0.16
        if "type" in (doing.get("left") or []) + (doing.get("right") or []):
            doing = doing | {"keys": self.keys(root)}
        pose = tuple(str(doing.get(key)) for key in ("left", "right", "looks", "body", "keys"))
        key = (color, code, who["hair"], "hood" in who["extras"], pose)
        slim, hood, parts = who["hair"] in WOMAN, "hood" in who["extras"], []
        folk = {"root": root, "home": root.matrix_basis.copy(), "doing": doing, "slim": slim, "hood": hood}
        folk |= {"hair": who["hair"], "parts": parts}
        self.arrived.append(folk)
        if key in self.bodies:  # a whole crowd is one body, standing there many times
            folk["body"], known = self.bodies[key]
            for name, data, middle in known:
                parts.append((name, self.add(name, data, None, root, middle)))
            return
        folk["body"] = body = figure.Body(doing, slim=slim, hood=hood)
        pieces: list[tuple] = []
        self.bodies[key] = body, pieces
        for name, points, faces in body.meshes(hair=who["hair"]):
            part = {"body": "pants", "skull": "skin", "right hand": "skin", "left hand": "skin"}.get(
                name, name
            )
            middle = (0, 0, 0)
            if name.endswith("hand"):  # the whole arm, but it is where its palm is
                middle = tuple(float(k) for k in body.palm(body.arms[name == "left hand"]))
            elif name in ("skull", "hair"):
                middle = tuple(float(k) for k in body.face)
            material, calm = self.role(color, part, code), 1 if name.endswith("hand") else 2
            made = self.surface(name, points - np.array(middle), faces, material, root, middle, calm)
            parts.append((name, made))
            pieces.append((name, made.data, middle))
        if doing.get("body") in ("lies", "kneels"):
            return
        # A shoe that glows has no shadow of its own, so it seems to float.
        for _, _, ankle, _ in body.legs:
            if ankle[2] > 0.1:
                continue  # this foot is in the air
            wide, deep = 0.1, 0.21
            round_ = [
                (math.cos(k * math.pi / 16) * wide, math.sin(k * math.pi / 16) * deep, 0) for k in range(32)
            ]
            data = bpy.data.meshes.new("contact")
            data.from_pydata(round_, [], [list(range(32))])
            middle = (float(ankle[0]), float(ankle[1]) - 0.045, 0.004)
            parts.append(("contact", self.add("contact", data, self.shade(wide, deep), root, middle)))
            pieces.append(("contact", data, middle))

    def keys(self, root) -> tuple[float, float, float] | None:
        """Where the keys in front of somebody are, seen from them: to the side, away and up."""
        bpy.context.view_layer.update()
        back = root.matrix_world.inverted()
        for one in self.shot["put"]:
            if one.get("name") in KEYS:
                spot = back @ (Vector(one["at"]) + Vector((0, 0, KEYS[one["name"]] * one["size"][2])))
                if abs(spot.x) < 0.3 and 0.3 < -spot.y < 0.8 and 0.55 < spot.z < 1.0:
                    return round(spot.x, 3), round(-spot.y, 3), round(spot.z, 4)
        return None

    def grip(self, one: dict, holder, hand) -> None:
        """A bag hangs down from the hand, everything small is in the middle of it. A phone at the ear looks at the ear."""
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        own = [made for made in self.now if made.type in ("MESH", "CURVE", "FONT")]
        spots = [spot for made in own for spot in self.dots(made, graph)]
        if not spots:
            return
        low, high = min(spot.z for spot in spots), max(spot.z for spot in spots)
        middle = sum(spots, Vector()) / len(spots)
        palm = hand.matrix_world.translation
        goal = palm + Vector((0, -0.012, 0))
        want = goal - Vector((middle.x, middle.y, high - 0.02 if high - low > 0.26 else (low + high) / 2))
        turn = holder.parent.matrix_world.to_3x3().inverted()
        holder.location += turn @ (want + Vector(one["at"]))
        head = next(
            (made for made in self.parts_of[one["in"][0]] if made.name.partition(".")[0] == "skull"), None
        )
        if one["name"] == "phone" and head is not None and not any(one["turn"]):
            way = holder.parent.matrix_world.inverted() @ palm - head.location
            if way.length < 0.24:
                holder.rotation_euler = (0, 0, math.radians(-90 if way.x > 0 else 90))

    @staticmethod
    def dots(made, graph, most: int = 160) -> list[Vector]:
        """Spots that are really on it, not the corners of the box around it."""
        done = made.evaluated_get(graph)
        data = done.to_mesh()
        step = max(1, len(data.vertices) // most)
        found = [done.matrix_world @ data.vertices[k].co for k in range(0, len(data.vertices), step)]
        done.to_mesh_clear()
        return found

    def hand(self, one: dict, holder) -> None:
        """Somebody's hand, coming in from an edge of the picture. The tip of its finger is at 0 0 0."""
        pose = {"point": "press", "open": "flat"}.get(one["pose"], one["pose"])
        side = one["from"]
        along = {"right": (-0.62, 0.77, -0.08), "left": (0.62, 0.77, -0.08), "below": (-0.12, 0.8, 0.5),
                 "above": (-0.15, 0.5, -0.85)}[side]  # fmt: skip
        along = np.array(along) / np.linalg.norm(along)
        above = np.array([0.0, -0.1, 1.0])
        above -= along * float(above @ along)
        above /= np.linalg.norm(above)
        turn = np.stack([along, np.cross(above, along), above], 1)
        joints = figure.fingers(pose)
        tip = {"fist": joints[1][1][0], "grab": (joints[1][-1][0] + joints[4][-1][0]) / 2,
               "pinch": (joints[0][-1][0] + joints[4][-1][0]) / 2}.get(pose, joints[0][-1][0])  # fmt: skip
        left = side == "right"  # their right hand comes from the right, and its thumb is on the left

        if not left:
            tip = tip * np.array([1, -1, 1])

        def shape(pose) -> tuple[np.ndarray, np.ndarray]:
            low, high = (-0.55, -0.09, -0.13), (0.215, 0.09, 0.06)
            points, faces = figure.skin(
                lambda p: figure.hand(p, pose, not left, (-0.5, 0, 0)), low, high, 0.0031
            )
            return ((points - tip) @ turn.T).astype(np.float32), faces

        color = self.painted(one.get("color") or "#F1EDE4")
        made = self.surface("skin", *shape(pose), self.role(color), holder)
        if pose == "press":
            self.pressing[one.get("id", "hand")] = made, shape

    # ------------------------------------------------------------ the room

    indoors = False

    def surroundings(self, one: dict, root) -> None:
        self.indoors = one["kind"] == "room"
        if not self.indoors:
            super().surroundings(one, root)
            return
        deep, wall = one["deep"], self.material(one["wall"], "plaster")
        self.box(root, wall, (40, 0.2, 14), (0, deep + 0.1, 7), round_=0, name="wall")
        floor = self.box(
            root,
            self.material(one["floor"], "plain"),
            (40, 40, 0.2),
            (0, deep - 20, -0.1),
            round_=0,
            name="floor",
        )
        floor.data.materials[0] = self.boards(one["floor"], one["tiles"])
        self.box(root, wall, (40, 0.03, 0.09), (0, deep - 0.01, 0.045), round_=0.005, name="skirting")

    def boards(self, color: str, tiles: bool):
        """A floor of long boards or of big tiles that shines a little."""
        made, nodes, link = self.fresh(("boards", color, tiles))
        if nodes is None:
            return made
        c = Vector(hexed(color))
        shader, where = nodes.new("ShaderNodeBsdfPrincipled"), nodes.new("ShaderNodeTexCoord")
        brick, grain = nodes.new("ShaderNodeTexBrick"), nodes.new("ShaderNodeTexNoise")
        brick.inputs["Scale"].default_value = 1
        for name, value in (("Color1", c), ("Color2", c * 0.7), ("Mortar", c * 0.18)):
            brick.inputs[name].default_value = (*value, 1)
        sizes = (0.004, 0.8, 0.8) if tiles else (0.0025, 1.5, 0.14)
        for name, value in zip(("Mortar Size", "Brick Width", "Row Height"), sizes):
            brick.inputs[name].default_value = value
        link(where.outputs["Object"], brick.inputs["Vector"])
        link(brick.outputs[0], shader.inputs["Base Color"])
        stretch, rough = nodes.new("ShaderNodeMapping"), nodes.new("ShaderNodeMapRange")
        stretch.inputs["Scale"].default_value = (1.2, 14, 1)
        link(where.outputs["Object"], stretch.inputs[0])
        link(stretch.outputs[0], grain.inputs["Vector"])
        for name, value in (("From Min", 0.3), ("From Max", 0.7), ("To Min", 0.26), ("To Max", 0.5)):
            rough.inputs[name].default_value = value
        link(grain.outputs[0], rough.inputs[0])
        link(rough.outputs[0], shader.inputs["Roughness"])
        link(shader.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs[0])
        return made

    # ------------------------------------------------------------ light

    def light(self) -> None:
        super().light()
        if not self.indoors:  # outside at night there is a town around
            for node in self.scene.world.node_tree.nodes:
                if node.type == "BACKGROUND" and not node.inputs[0].is_linked:
                    node.inputs[1].default_value *= 2

    def lamps(self, out: Vector, turn, d: float, middle: Vector) -> None:
        color, key, _, _, rim_color, rim = self.air
        name = self.shot["light"]
        right, up = turn @ Vector((1, 0, 0)), Vector((0, 0, 1))
        flat = Vector((out.x, out.y, 0))
        flat = flat.normalized() if flat.length > 0.05 else Vector((0, -1, 0))

        def lamp(
            what: str, way: Vector, far: float, watts: float, wide: float, tint: str, only: bool = False
        ):
            data = bpy.data.lights.new(what, "AREA")
            data.shape, data.size, data.color, data.energy = "DISK", wide, hexed(tint), watts
            made = bpy.data.objects.new(what, data)
            self.scene.collection.objects.link(made)
            way = way.normalized()
            made.location = middle + way * far
            made.rotation_euler = way.to_track_quat("Z", "Y").to_euler()
            if only and hasattr(made, "light_linking"):
                made.light_linking.receiver_collection = self.standing()
                made.light_linking.blocker_collection = self.standing()

        reach = min(max(d * 0.8, 0.5), 5.0)
        power = reach * reach
        lamp(
            "rim", -flat * 0.8 + right * 0.8 + up * 0.8, reach, 9 * rim * power, reach * 0.35, rim_color, True
        )
        if name in ("night", "sunset", "day") and not self.indoors:
            lamp("moon", flat * 0.5 - right * 0.9 + up * 1.1, reach, 14 * key * power, reach * 0.4, color)
        elif name in ("night", "sunset", "day"):
            self.blinds(flat, right, up, middle, max(1.6, min(4.5, d)), color, key)
            lamp("fill", flat * 0.9 - right * 0.8 + up * 0.7, reach, 5 * key * power, reach * 0.8, color)
        elif name == "spot":
            lamp("top", flat * 0.35 + up * 1.1, reach, 30 * power, reach * 0.12, color)
        elif name == "cold":
            lamp("top", flat * 0.3 + up, reach, 16 * power, reach * 1.2, color)
        elif name == "alarm":
            lamp("side", flat * 0.4 - right + up * 0.35, reach, 20 * power, reach * 0.3, color)
        else:
            lamp("key", flat * 0.7 - right * 0.9 + up * 0.75, reach, 15 * key * power, reach * 0.55, color)

    def blinds(self, flat, right, up, middle, size: float, color: str, key: float) -> None:
        """Light from outside that comes through blinds. The blinds themselves nobody sees, only their stripes."""
        way = (flat * 0.75 - right * 0.95 + up * 0.62).normalized()
        data = bpy.data.lights.new("street", "SPOT")
        data.energy, data.spot_size, data.spot_blend = 5200 * key * (size / 2) ** 2, math.radians(40), 0.25
        data.shadow_soft_size, data.color = 0.01 * size, hexed(color)
        made = bpy.data.objects.new("street", data)
        self.scene.collection.objects.link(made)
        middle = middle - flat * 0.7 + right * 0.25
        made.location = middle + way * size * 1.9
        made.rotation_euler = way.to_track_quat("Z", "Y").to_euler()
        dark = self.pure("#000000", 0.0)
        spin = way.to_track_quat("Z", "Y").to_matrix().to_4x4()
        spin.translation = middle + way * size * 1.2
        high = size * 0.036
        for number in range(-9, 10):
            slat = self.box(None, dark, (size * 1.4, high * 0.52, 0.002), round_=0, name="slat")
            slat.matrix_world = spin @ Matrix.Translation((0, number * high, 0))
            for what in ("camera", "diffuse", "glossy", "transmission"):
                setattr(slat, f"visible_{what}", False)
            slat["unseen"] = True

    # ------------------------------------------------------------ labels

    def stand(self, one: dict) -> None:
        if one["kind"] == "label":
            self.notes.append(one)
            return
        self.arrived = []
        ahead = language.heading(self.shot["moves"], one) if one["kind"] == "thing" else None
        if ahead is not None:  # nobody walks sideways
            one["turn"] = [*one["turn"][:2], ahead]
        super().stand(one)
        if one["kind"] == "thing" and self.arrived:
            self.folks[one["id"]] = [folk | {"put": one["id"]} for folk in self.arrived]

    def kept_free(self, flat, long: float, graph) -> list[tuple[float, float]]:
        """Spots of the picture where no label may lie: faces and words somebody has to read."""
        found = []
        for skull in [made for parts in self.parts_of.values() for made in parts]:
            if skull.name.partition(".")[0] == "skull":
                (x, y), high = (flat(skull.matrix_world @ Vector((0, 0, up))) for up in (0.0, 0.1))
                round_ = math.dist((x, y), high)
                found += [(x, y), high, (x - round_, y), (x + round_, y)]

        def box(ends: list[tuple[float, float]]) -> tuple[float, float, float, float]:
            xs, ys = [x for x, _ in ends], [y for _, y in ends]
            return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)

        for made in [made for parts in self.parts_of.values() for made in parts if made.type == "FONT"]:
            x, y, wide, high = box([flat(made.matrix_world @ Vector(corner)) for corner in made.bound_box])
            if high > long * 0.012:  # big enough to read, for example on a screen
                found += [(x + wide * part, y + high / 2) for part in (0.05, 0.5, 0.95)]
        for move in self.shot["moves"]:  # and the words that only come later
            if move["do"] == "then" and "says" in move["words"]:
                own = [made for made in self.parts_of.get(move["id"], []) if made.type in ("MESH", "CURVE")]
                ends = [flat(spot) for made in own for spot in self.dots(made, graph)]
                if ends:
                    x, y, wide, high = box(ends)
                    found += [(x + wide * part, y + high * 0.62) for part in (0.3, 0.5, 0.7)]
        return found

    def figures(self, flat) -> np.ndarray:
        """Spots on everybody's body. A label that lies on somebody seems to be about them."""
        found = []
        for made in [made for parts in self.parts_of.values() for made in parts]:
            if made.type == "MESH" and made.name.partition(".")[0] in (
                "body",
                "shirt",
                "left hand",
                "right hand",
            ):
                spots, stand = made.data.vertices, made.matrix_world
                step = max(1, len(spots) // 90)
                found += [flat(stand @ spots[k].co) for k in range(0, len(spots), step)]
        return np.array(found or [(1e6, 1e6)])

    def note(self, one: dict) -> None:
        """Words in a thin frame and a line from there to what they are about. Always as big, however far away."""
        eye = self.eye
        turn = eye.rotation_euler.to_quaternion()
        right, up, back = (turn @ Vector(way) for way in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
        long = self.far * 36 / 50  # the longer side of the picture, where it is sharp
        wide, high = (long, long * 9 / 16) if self.wide else (long * 9 / 16, long)
        middle = eye.location - back * self.far

        def flat(spot: Vector) -> tuple[float, float]:
            way = spot - eye.location
            scale = self.far / max(0.05, -way.dot(back))
            return way.dot(right) * scale, way.dot(up) * scale

        graph = bpy.context.evaluated_depsgraph_get()
        # It stands there by itself, or it belongs to the place, or somebody holds it.
        about = self.parts_of.get(one["on"]) or self.placed.get(one["on"])
        about = about or (self.roots[one["on"]].children_recursive if one["on"] in self.roots else [])
        about = [made for made in about if made.type in ("MESH", "CURVE", "FONT")]
        spots = [flat(spot) for made in about for spot in self.dots(made, graph)]
        spots = [(x, y) for x, y in spots if abs(x) < wide * 0.46 and abs(y) < high * 0.46]
        lost = not spots  # it is outside of the picture, so there are only the words and no line
        spots = spots or [(0.0, high * 0.2)]
        faces, bodies = self.kept_free(flat, long, graph), self.figures(flat)
        low_x, high_x = min(x for x, _ in spots), max(x for x, _ in spots)
        low_y, high_y = min(y for _, y in spots), max(y for _, y in spots)
        wants = {"left": (0.12, 0.8), "right": (0.88, 0.8), "above": (0.5, 0.97), "below": (0.5, 0.05)}

        def dot_for(side: str) -> tuple[float, float]:
            goal = (low_x + (high_x - low_x) * wants[side][0], low_y + (high_y - low_y) * wants[side][1])
            return min(spots, key=lambda spot: (spot[0] - goal[0]) ** 2 + (spot[1] - goal[1]) ** 2)

        self.now = []
        color = self.painted(one.get("color") or "#F4F1E8")
        holder = self.add("label", None)
        holder.matrix_world = Matrix.Translation(middle) @ turn.to_matrix().to_4x4()
        ink, line = self.pure(color, 1.15), self.pure(color, 0.9)

        def words(say: str, font, size: float, tint):
            curve = bpy.data.curves.new("words", "FONT")
            curve.body, curve.size, curve.font, curve.space_character = say, size, font, 1.08
            made = self.add("words", curve, tint, holder)
            bpy.context.view_layer.update()
            corners = [Vector(corner) for corner in made.bound_box]
            return made, max(c.x for c in corners), min(c.x for c in corners)

        # Most people watch on a phone. There the whole picture is as wide as a thumb is long.
        thick, pointer = long * 0.0011, long * (0.0026 if self.wide else 0.0022)
        pieces, tall, broad = [], 0.0, 0.0
        for say, font, size, tint in (
            (one["say"], self.thin, long * 0.029, ink),
            (one["small"], self.mono, long * 0.0215, self.pure(color, 0.8)),
        ):
            for row in say.split("\n") if say else []:
                made, end, begin = words(row, font, size, tint)
                tall += size * (1.02 if not pieces else 1.3)
                pieces.append((made, tall, begin))
                broad = max(broad, end - begin)
        edge = long * 0.0105
        shrink = min(1.0, wide * 0.8 / (broad + 2 * edge))
        box_w, box_h = broad + 2 * edge, tall + 1.9 * edge
        far_x, far_y = long * 0.045, long * 0.05
        half_w, half_h = box_w / 2 * shrink, box_h / 2 * shrink
        most_x, top, bottom = (
            wide * 0.425 - half_w,
            high * 0.42 - half_h,
            half_h - high * (0.3 if self.wide else 0.2),
        )
        tries = []
        room_x, room_y = half_w + long * 0.01, half_h + long * 0.02  # letters and faces have a size too
        near_x, near_y = half_w + thick * 6, half_h + thick * 6
        for number, side in enumerate(sorted(wants, key=lambda name: name != one["side"])):
            dot = dot_for(side)
            across = {"left": -1, "right": 1}.get(side, 0)
            rises = {"above": 1.3, "below": -1.3}.get(side, 0)
            # A little farther away, a little higher or lower on the same side.
            for away, step in [(away, step / 2) for away in (1, 0.6, 1.6, 2.4) for step in range(-6, 7)]:
                wish = (
                    dot[0] + across * (far_x * away + half_w),
                    dot[1]
                    + (rises * (far_y * away + half_h) if rises else far_y)
                    + step * (half_h + far_y * 0.4),
                )
                x, y = min(most_x, max(-most_x, wish[0])), min(top, max(bottom, wish[1]))
                hides = abs(x - dot[0]) < near_x and abs(y - dot[1]) < near_y
                hides = hides or any(
                    abs(x - a) < near_x + w and abs(y - b) < near_y + h for a, b, w, h, _ in self.cards
                )
                hidden = sum(abs(x - a) < room_x and abs(y - b) < room_y for a, b in faces)
                gap = math.hypot(max(0, abs(x - dot[0]) - half_w), max(0, abs(y - dot[1]) - half_h))
                on_somebody = int((np.abs(bodies - (x, y)) < (half_w, half_h)).all(1).sum() + 1) // 2
                # Nobody may take it for the words about another thing: no crossing lines, and closest to its own.
                mixed = any(
                    crosses((x, y), dot, (a, b, w, h))
                    or crosses((a, b), other, (x, y, half_w, half_h))
                    or math.dist((x, y), other) < math.dist((x, y), dot)
                    for a, b, w, h, other in self.cards
                )
                over = sum(crosses((x, y), dot, (a, b, long * 0.02, long * 0.025)) for a, b in faces)
                pushed = abs(x - wish[0]) + abs(y - wish[1]) > long * 0.05
                short = gap < long * 0.03  # nobody sees the line
                tries.append(
                    (
                        hides,
                        hidden,
                        short,
                        on_somebody,
                        mixed,
                        over,
                        pushed,
                        number,
                        away + abs(step),
                        x,
                        y,
                        dot,
                    )
                )
        # The side that was asked for, unless the label would lie on the thing itself, on a face or on other words.
        *_, x, y, dot = min(tries)
        self.cards.append((x, y, half_w, half_h, dot))
        card = self.add("card", None, None, holder, (x, y, 0), size=(shrink,) * 3)
        for made, below, begin in pieces:
            made.parent = card
            made.location = (
                -box_w / 2 + edge - begin,
                box_h / 2 - edge * 0.85 - below + (edge * 0.12),
                thick,
            )
        dark = self.pure("#07080A", 1.0, 0.22)
        self.flat_box(card, dark, box_w, box_h, (0, 0, 0))
        for w, h, spot in ((box_w, thick, (0, box_h / 2)), (box_w, thick, (0, -box_h / 2)),
                           (thick, box_h, (box_w / 2, 0)), (thick, box_h, (-box_w / 2, 0))):  # fmt: skip
            self.flat_box(card, line, w, h, (*spot, thick))
        start = Vector(
            (min(x + half_w, max(x - half_w, dot[0])), min(y + half_h, max(y - half_h, dot[1])), thick)
        )
        end = Vector((*dot, thick))
        way = end - start
        if way.length > thick * 4 and not lost:
            made = self.flat_box(holder, ink, way.length, pointer, tuple((start + end) / 2))
            made.rotation_euler = (0, 0, math.atan2(way.y, way.x))
        if not lost:
            self.ball(holder, ink, (long * 0.0055,) * 3, tuple(end), name="dot")
        for made in self.now:
            for what in ("shadow", "diffuse", "glossy", "transmission"):
                setattr(made, f"visible_{what}", False)
        self.roots[one["id"]], self.parts_of[one["id"]] = holder, self.now
        self.now = None

    def flat_box(self, parent, material, wide: float, high: float, at):
        return self.box(
            parent, material, (wide, high, 0.0004), (*at[:2], (at[2:] or (0,))[0]), round_=0, name="line"
        )
