"""People in the dark look never stand still like a photo. This draws what it takes for that.

Somebody who breathes, types or looks up is drawn on their own, exactly where they are, with everything in front of
them left out. Small movements are only written down as how far every spot of the picture goes, and moving.py bends the
picture along. Fingers on keys, a hand that waves, legs that walk and every change of pose are really drawn step by
step.
"""

from __future__ import annotations

import math

import bpy
import figure
import gestures
import numpy as np
from mathutils import Matrix, Vector

CALM = {"then", "nods", "waves", "talks", "appears", "vanishes"}
"""With only these they stay where they are."""
WAY = {"enters", "leaves", "moves"}
MOST, CLOSEST = 4, 5
"""How many people are drawn on their own, and how many of a group breathe."""
STEPS = 44
"""How many pictures all changes of pose in one shot get together."""


class Living:
    """Goes in front of Layers."""

    def __init__(self, set_, shot: dict, *rest) -> None:
        super().__init__(set_, shot, *rest)
        self.verbs: dict[str, set] = {}
        for move in shot["moves"]:
            self.verbs.setdefault(move["id"], set()).add(move["do"])
        self.left, self.holes = STEPS, []
        sizes = {}
        for one in shot["put"]:
            if set_.folks.get(one["id"]) and self.verbs.get(one["id"], set()) <= CALM:
                left, top, right, low = self.box_of(one["id"], 0.0)
                wide = min(self.width, right) - max(0, left)
                high = min(self.height, low) - max(0, top)
                if wide > 0 and high > 0.12 * self.height:
                    sizes[one["id"]] = wide * high
        chosen = sorted(sizes, key=sizes.get)[-MOST:]
        self.calm = [one for one in shot["put"] if one["id"] in chosen]
        moving = {move["id"] for move in shot["moves"]} - set(chosen)
        self.movers = [one for one in shot["put"] if one["id"] in moving][:7]
        for name in chosen:
            self.hide(name)

    def hide(self, name: str) -> None:
        """The big picture shows their shadow and not them."""
        self.unseen |= {made.name for made in self.set.parts_of[name] if not made.name.startswith("contact")}

    def piece(self, one: dict, everything: dict) -> list[dict]:
        return [self.at_home(one, everything)] if one in self.calm else super().piece(one, everything)

    # ------------------------------------------------------------ somebody who stays where they are

    def at_home(self, one: dict, everything: dict) -> dict:
        name, file = one["id"], one["id"].replace("#", "-")
        gone = [made for parts in everything.values() for made in parts]
        root = self.set.roots[name].matrix_world.translation.copy()

        def how(file: str, box) -> dict:
            return self.cut_at_home(file, box, name, gone)

        layer = how(file, self.within(self.box_of(name))) | {
            "id": name,
            "kind": "alive",
            "foot": self.seen(root),
            "meter": self.long / (self.sensor * self.deep(root)),
            "deep": 1.12,  # as deep as the big picture, so the two never come apart
            "right": list(self.right),
            "up": list(self.up),
            "back": list(self.back),
            "shadow": None,
            "poses": [],
        }
        self.adds(layer, one, file, how)
        for number, change in enumerate(self.changes(name), 2):
            layer["poses"] += self.after(one, change, f"{file}-{number}", how)
        return layer

    def within(self, box: tuple) -> tuple:
        edge = 0.03 * self.long
        return (max(-edge, box[0]), max(-edge, box[1]), min(self.width + edge, box[2]),
                min(self.height + edge, box[3]))  # fmt: skip

    def cut_at_home(self, file: str, box, name: str, gone: list) -> dict:
        """Only them. Where something stands in front of them the picture is empty."""
        self.clear()
        own = frozenset(made.name for made in self.set.parts_of[name] if not made.name.startswith("contact"))
        if self.shown != ("home", own):
            self.show([], gone)
            for made in self.set.scene.objects:
                if made.type not in ("MESH", "CURVE", "FONT"):
                    continue
                if made.name in own:
                    made.visible_camera = True
                elif made.name in self.unseen or made.name.startswith("contact") or see_through(made):
                    made.visible_camera = False
                elif not made.get("unseen"):
                    made.is_holdout = True
                    self.holes.append(made.name)
            self.shown = "home", own
        return self.picture(file, box)

    def show(self, seen: list, gone: list) -> None:
        for name in self.holes:
            if name in bpy.data.objects:
                bpy.data.objects[name].is_holdout = False
        self.holes = []
        super().show(seen, gone)

    # ------------------------------------------------------------ what every picture of somebody gets

    def adds(self, look: dict, one: dict, file: str, how) -> None:
        name = one["id"]
        if one["kind"] == "hand":
            self.press(look, one, file, how)
            return
        folks = self.folks(name)
        if not folks:
            return
        self.life(look, folks, file)
        look["points"], look["loops"] = self.points(folks), []
        verbs = self.verbs.get(name, set())
        for number, folk in enumerate(folks[:2]):
            names = {arm["name"] for arm in folk["body"].arms}
            if "type" in names:
                look["loops"] += self.loop(look, folk, f"{file}-type{number}", how, "type")
            if "waves" in verbs and names & {"wave", "up"}:
                look["loops"] += self.loop(look, folk, f"{file}-wave{number}", how, "wave")
        if verbs & WAY and len(folks) == 1 and folks[0]["doing"].get("body") == "walks":
            look["loops"] += self.walk(folks[0], f"{file}-walk", how)

    def folks(self, name: str) -> list[dict]:
        """Whoever is closest to us comes first."""
        found = [folk for folk in self.set.folks.get(name, []) if folk["doing"].get("body") != "lies"]
        return sorted(found, key=lambda folk: self.deep(folk["root"].matrix_world.translation))

    def spots(self, folk: dict, points) -> tuple[np.ndarray, np.ndarray]:
        """Where spots on somebody are in the picture, and how far away."""
        at = np.array(folk["root"].matrix_world, float)
        way = np.asarray(points, float) @ at[:3, :3].T + at[:3, 3] - np.array(self.eye.location)
        deep = np.maximum(0.05, -way @ np.array(self.back))
        scale = self.long / (self.sensor * deep)
        x = self.width / 2 + way @ np.array(self.right) * scale
        return np.stack([x, self.height / 2 - way @ np.array(self.up) * scale], -1), deep

    def points(self, folks: list[dict]) -> dict:
        """Where the head and the hands of the closest one are, to measure how softly they move."""
        body = folks[0]["body"]
        spots, _ = self.spots(folks[0], [body.face, *(body.palm(arm) for arm in body.arms)])
        return {
            key: [float(k) for k in spot] for key, spot in zip(("head", "right hand", "left hand"), spots)
        }

    def life(self, look: dict, folks: list[dict], file: str) -> None:
        """A net over the picture that says how far every spot goes when somebody breathes or turns the head."""
        step = max(4, round(self.long / 200))
        wide, high = (math.ceil(size / step) + 2 for size in look["size"])
        folks = folks[:CLOSEST]
        modes = len(gestures.MODES)
        total = np.zeros((high, wide, len(folks) * modes, 2), np.float32)
        count, nearest = np.zeros((high, wide), np.float32), np.full((high, wide), 1e9)
        found = []
        for number, folk in enumerate(folks):
            for name, made in folk["parts"]:
                if name == "contact":
                    continue
                own = self.skin(made)[:: max(1, len(made.data.vertices) // 6000)]
                ways = gestures.drift(folk["body"], name, own)
                here, deep = self.spots(folk, own)
                there = np.stack([self.spots(folk, own + ways[:, k])[0] for k in range(modes)], 1)
                cell = np.round((here - (look["x"], look["y"])) / step).astype(int)
                fine = ((cell >= 0) & (cell < (wide, high))).all(1)
                found.append((number, cell[fine], (there - here[:, None])[fine], deep[fine]))
                np.minimum.at(nearest, tuple(cell[fine].T[::-1]), deep[fine])
        for number, cell, ways, deep in found:  # only the side that we see counts
            front = deep < nearest[cell[:, 1], cell[:, 0]] + 0.07
            at = (cell[front, 1], cell[front, 0])
            np.add.at(count, at, 1)
            for k in range(modes):
                np.add.at(total, (*at, number * modes + k), ways[front, k])
        np.savez_compressed(self.out / f"{file}-life.npz", total=total, count=count)
        seed = sum(ord(letter) * (k + 7) for k, letter in enumerate(file.partition("-")[0]))
        beats = [beat for number in range(len(folks)) for beat in gestures.rhythm(seed + number)]
        look["life"] = {
            "file": f"{file}-life.npz",
            "step": step,
            "beats": beats,
            "modes": list(gestures.MODES),
        }

    # ------------------------------------------------------------ hands and legs, step by step

    def loop(self, look: dict, folk: dict, file: str, how, kind: str) -> list[dict]:
        body, objects = folk["body"], dict(folk["parts"])
        meter = self.long / (self.sensor * self.deep(folk["root"].matrix_world.translation))
        wanted = ("type",) if kind == "type" else ("wave", "up")
        busy = [k for k, arm in enumerate(body.arms) if arm["name"] in wanted]
        names = [("right hand", "left hand")[k] for k in busy]
        if kind == "type":
            many = round(gestures.TYPING * min(20.0, max(6.0, 0.03 * meter)))
            poses = [gestures.typing(body, gestures.TYPING * k / many) for k in range(many)]
        else:
            poses = [gestures.waving(body, k / 6 - 1) for k in range(13)]
        still, skins = body.arms, {name: self.skin(objects[name]) for name in names}
        reach = []  # everything from the elbow on, or the edge of the picture cuts a finger
        for k, name in zip(busy, names):
            own = skins[name][gestures.along(still[k], skins[name]) > 0.42][::9]
            for arms in (still, poses[0], poses[len(poses) // 2], poses[-1]):
                reach.append(body.follow(own, still[k], arms[k]))
        spots, _ = self.spots(folk, np.concatenate(reach))
        room = 0.02 * meter + 3
        (left, top), (wide, high) = (look["x"], look["y"]), look["size"]
        box = (
            max(spots[:, 0].min() - room, left),
            max(spots[:, 1].min() - room, top),
            min(spots[:, 0].max() + room, left + wide),
            min(spots[:, 1].max() + room, top + high),
        )
        if box[2] - box[0] < 8 or box[3] - box[1] < 8:
            return []
        pictures, whole = [], self.samples
        self.samples = max(4, round(whole * 0.6))  # small, always moving, and the noise is taken out
        for number, arms in enumerate(poses):
            for k, name in zip(busy, names):
                self.bend(objects[name], body.follow(skins[name], still[k], arms[k]))
            pictures.append(how(f"{file}-{number}", box))
            body.arms = arms
            pictures[-1]["points"] = self.points([folk])
            body.arms = still
        self.samples = whole
        for name in names:
            self.bend(objects[name], skins[name])
        return [{"kind": kind, "seconds": gestures.TYPING, "pictures": pictures}]

    def walk(self, folk: dict, file: str, how) -> list[dict]:
        kept, pictures, many = folk["body"], [], 24
        for number in range(many):
            body = gestures.walking(folk["doing"], number / many, folk["slim"], folk["hood"])
            self.wear(folk, body, 1.25)
            pictures.append(how(f"{file}-{number}", self.box_of(folk["put"])))
            pictures[-1]["points"] = self.points([folk])
        self.wear(folk, kept)
        return [{"kind": "walk", "meters": gestures.WALK, "pictures": pictures}]

    def press(self, look: dict, one: dict, file: str, how) -> None:
        """A finger that comes to a key stays a little above it, and then it goes down."""
        hand = self.set.pressing.get(one["id"])
        if hand is None or "enters" not in self.verbs.get(one["id"], set()):
            return
        made, shape = hand
        kept, pictures = made.data, []
        for number in range(6):
            self.dress(made, *shape(gestures.pressing(number / 5)))
            pictures.append(how(f"{file}-press{number}", self.box_of(one["id"])))
        made.data = kept
        look["loops"] = [{"kind": "press", "pictures": pictures}]

    @staticmethod
    def skin(made) -> np.ndarray:
        """Every corner of it, seen from the feet of whoever it belongs to."""
        spots = np.empty(len(made.data.vertices) * 3, np.float32)
        made.data.vertices.foreach_get("co", spots)
        return spots.reshape(-1, 3) + np.array(made.location, np.float32)

    @staticmethod
    def bend(made, points) -> None:
        spots = points - np.array(made.location, np.float32)
        made.data.vertices.foreach_set("co", spots.astype(np.float32).ravel())
        made.data.update()

    def dress(self, made, points, faces) -> None:
        """Another shape for the same thing, in the same place."""
        data = bpy.data.meshes.new("step")
        data.from_pydata((points - np.array(made.location, np.float32)).tolist(), [], faces.tolist())
        data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
        self.set.calm(data, 1)
        for material in made.data.materials:
            data.materials.append(material)
        made.data = data

    def wear(self, folk: dict, body, fine: float = 1.0) -> None:
        """Puts somebody into another pose."""
        folk["body"] = body
        shapes, objects = body.meshes(hair=folk["hair"], fine=fine), dict(folk["parts"])
        for name, points, faces in shapes:
            if name in objects:
                self.dress(objects[name], points, faces)
        shoes = [made for name, made in folk["parts"] if name == "contact"]
        for made, (_, _, ankle, _) in zip(shoes, body.legs):
            made.location = (float(ankle[0]), float(ankle[1]) - 0.045, 0.004 if ankle[2] < 0.115 else -0.5)

    # ------------------------------------------------------------ from one pose to the next

    def after(self, one: dict, change: dict, file: str, how) -> list[dict]:
        """The new pose, and before it every step on the way there."""
        name, calm = one["id"], one in self.calm
        before = [folk | {"at": folk["root"].matrix_basis.copy()} for folk in self.set.folks.get(name, [])]
        held = {
            thing["id"]: thing["in"][1] for thing in self.shot["put"] if (thing.get("in") or [""])[0] == name
        }
        if not self.again(one, change):
            return []
        if calm:
            self.hide(name)
        now = self.set.folks.get(name, [])
        last = how(file, self.within(self.box_of(name)) if calm else self.box_of(name)) | {
            "from": change["from"]
        }
        self.adds(last, one, file, how)
        lying = [[folk["doing"].get("body") == "lies" for folk in folks] for folks in (before, now)]
        if not now or lying[0] != lying[1] or any(lying[1]) or len(now) > 3:
            return [last]
        far, meters = self.apart(before, now)
        seconds = 0.45 + 0.5 * min(1.0, meters / 0.7)
        many = min(self.left, round(seconds * 26), max(3, math.ceil(far / (0.008 * self.long))))
        if far < 1 or many < 3:
            return [last]
        self.left -= many
        ends = [folk["body"] for folk in now]
        meshes = [[(made, made.data, made.location.copy()) for _, made in folk["parts"]] for folk in now]
        things = [(self.set.roots[key], side) for key, side in held.items() if key in self.set.roots]
        places, steps = [thing.location.copy() for thing, _ in things], []
        for number in range(1, many + 1):
            u = float(figure.soften(number / (many + 1)))
            for old, new, body in zip(before, now, ends):
                self.wear(new, old["body"].toward(body, u), 1.25)
                new["root"].matrix_basis = part_of_way(old["at"], new["home"], u)
            for (thing, side), place in zip(things, places):  # what somebody holds goes with the hand
                there, here = (body.arms[0 if side == "left" else 1] for body in (ends[0], now[0]["body"]))
                thing.location = place + Vector(figure.Body.palm(here) - figure.Body.palm(there))
            bpy.context.view_layer.update()
            box = self.box_of(name)
            step = how(f"{file}-step{number}", self.within(box) if calm else box)
            step |= {"from": change["from"], "after": seconds * number / (many + 1)}
            step["points"] = self.points(self.folks(name))
            self.life(step, self.folks(name), f"{file}-step{number}")
            steps.append(step)
        for new, body, own in zip(now, ends, meshes):
            new["body"], new["root"].matrix_basis = body, new["home"]
            for made, data, place in own:
                made.data, made.location = data, place
        for (thing, _), place in zip(things, places):
            thing.location = place
        bpy.context.view_layer.update()
        return [*steps, last | {"after": seconds}]

    def apart(self, before: list[dict], now: list[dict]) -> tuple[float, float]:
        """How far the hands, the head and the feet go: in the picture and in meters."""
        far = meters = 0.0
        for old, new in zip(before, now):
            ends = []
            for folk, basis in ((old, old["at"]), (new, new["home"])):
                body, at = (
                    folk["body"],
                    new["root"].matrix_world @ new["root"].matrix_basis.inverted() @ basis,
                )
                spots = [body.face, body.face + body.nod @ np.array([0, -0.1, 0]), body.hip]
                spots += [body.palm(arm) for arm in body.arms] + [leg[2] for leg in body.legs]
                ends.append([at @ Vector(spot) for spot in spots])
            for a, b in zip(*ends):
                meters, far = max(meters, (a - b).length), max(far, math.dist(self.seen(a), self.seen(b)))
        return far, meters


def part_of_way(one: Matrix, two: Matrix, u: float) -> Matrix:
    a, turn, size = one.decompose()
    b, turn2, size2 = two.decompose()
    return Matrix.LocRotScale(a.lerp(b, u), turn.slerp(turn2, u), size.lerp(size2, u))


def see_through(made) -> bool:
    """Glass in front of somebody would cut a hole into them."""
    for material in made.data.materials:
        for node in material.node_tree.nodes if material is not None and material.node_tree else ():
            if node.type in ("BSDF_GLASS", "BSDF_TRANSPARENT", "BSDF_REFRACTION"):
                return True
            socket = node.inputs.get("Transmission Weight") if node.type == "BSDF_PRINCIPLED" else None
            if socket is not None and socket.default_value > 0.2:
                return True
    return False
