"""Puts the layers of a shot together and moves them, frame by frame.

    python moving.py layers/shot-1 --seconds 2.4 --out shot-1.mp4
    python moving.py layers/shot-1 --at 0.6 --out shot-1.png

Nothing jumps from picture to picture: the camera goes closer, near things slide past far things, and everything that
moves in the storyboard moves here. A long shot can also cut to a closer view of the same thing and back, see
Shot.cut. Needs numpy, OpenCV and, for a film, FFmpeg.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import subprocess
import sys
from pathlib import Path

import cv2
import numpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import language
except ImportError:  # inside the NoFlop server it is part of a package
    from shared.build_kit import language


CLOSEST, LEAST = 1.6, 1.34
"""How much closer a cut goes at most, and what is still too little to look like another picture."""
FADE = 0.24
"""So many seconds a thing in the dark look takes to become another one, for example a key that turns red."""
PRESS = 0.3
"""How long a finger takes to go down on a key."""


class Night:
    """What a camera does with a dark room: bright things glow a little, the corners fall off, and there is fine grain.
    Without the grain a dark wall would get stripes."""

    def __init__(self, width: int, height: int) -> None:
        self.long = max(width, height)
        x, y = numpy.meshgrid(numpy.linspace(-1, 1, width), numpy.linspace(-1, 1, height))
        self.corners = (1 - 0.3 * numpy.clip((x * x + y * y - 0.55) / 1.45, 0, 1))[..., None].astype(
            numpy.float32
        )
        dice = numpy.random.default_rng(3)
        self.grain = [dice.normal(0, 1.7, (height, width, 1)).astype(numpy.float32) for _ in range(5)]

    def over(self, made: numpy.ndarray, u: float) -> numpy.ndarray:
        high, wide = made.shape[:2]
        small = cv2.resize(made, (max(2, wide // 6), max(2, high // 6)), interpolation=cv2.INTER_AREA)
        bright = numpy.clip(small.max(axis=2, keepdims=True) - 105, 0, 150) / 150
        light = small * bright
        near, far = (cv2.GaussianBlur(light, (0, 0), self.long / 6 * part) for part in (0.006, 0.026))
        glow = cv2.resize(near * 0.3 + far * 0.45, (wide, high), interpolation=cv2.INTER_LINEAR)
        made = 255 - (255 - numpy.clip(made, 0, 255)) * (1 - numpy.clip(glow, 0, 255) / 255)
        return made * self.corners + self.grain[int(u * 997) % len(self.grain)]


class Life:
    """How far every spot of a picture goes when somebody breathes, looks around a little or nods."""

    def __init__(self, source: Path, about: dict, size: tuple[int, int]) -> None:
        with numpy.load(source) as saved:
            total, count = saved["total"], saved["count"]
        high, wide, modes, _ = total.shape
        total = total.reshape(high, wide, -1)
        # Next to somebody, and where they are hidden, it goes on like the closest spot that is known.
        made, sure = numpy.zeros_like(total), numpy.zeros((high, wide, 1), numpy.float32)
        for reach in (0.8, 1.8, 4.0, 9.0, 24.0):
            own = blurred(count, reach)[..., None]
            value = blurred(total, reach).reshape(total.shape) / numpy.maximum(own, 1e-6)
            share = (1 - sure) * numpy.clip(own * 6, 0, 1)
            made, sure = made + value * share, sure + share
        self.ways = blurred(made, 0.7).reshape(high, wide, modes, 2)
        self.step, self.beats, self.names = about["step"], about["beats"], about["modes"]
        self.size = size
        x, y = numpy.meshgrid(
            numpy.arange(size[1], dtype=numpy.float32), numpy.arange(size[0], dtype=numpy.float32)
        )
        self.x, self.y = x, y
        # The net stands on every so many dots, and between them it is a straight line.
        self.net = (x / self.step, y / self.step)

    def amounts(self, clock: float, nod: float) -> numpy.ndarray:
        found = [
            sum(much * math.sin(2 * math.pi * clock / long + late) for much, long, late in beat)
            for beat in self.beats
        ]
        for k in range(len(found)):
            if self.names[k % len(self.names)] == "nod":
                found[k] += nod
        return numpy.array(found, numpy.float32)

    def bent(self, picture: numpy.ndarray, clock: float, nod: float) -> numpy.ndarray:
        ways = numpy.tensordot(self.ways, self.amounts(clock, nod), axes=([2], [0]))
        ways = cv2.remap(ways, *self.net, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return cv2.remap(
            picture,
            self.x - ways[..., 0],
            self.y - ways[..., 1],
            cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
        ).clip(0, 255)

    def at(self, spot, clock: float, nod: float) -> numpy.ndarray:
        """How far one spot goes."""
        ways = numpy.tensordot(self.ways, self.amounts(clock, nod), axes=([2], [0]))
        spot = numpy.array([[spot]], numpy.float32) / self.step
        return cv2.remap(ways, spot, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0, 0]


def blurred(what: numpy.ndarray, reach: float) -> numpy.ndarray:
    """OpenCV takes four at a time at most in some versions, so one after the other."""
    if what.ndim == 2:
        return cv2.GaussianBlur(what, (0, 0), reach, borderType=cv2.BORDER_REPLICATE)
    return numpy.stack([blurred(what[..., k], reach) for k in range(what.shape[2])], -1)


def mixed(one: dict, two: dict, part: float) -> dict:
    """Two pictures of the same thing, one fading into the other."""
    if part <= 0 or one is two:
        return one
    ends = [
        (a["x"], a["y"], a["x"] + a["picture"].shape[1], a["y"] + a["picture"].shape[0]) for a in (one, two)
    ]
    left, top = (min(end[k] for end in ends) for k in (0, 1))
    right, low = (max(end[k] for end in ends) for k in (2, 3))
    made = numpy.zeros((low - top, right - left, 4), numpy.float32)
    for piece, share, end in zip((one, two), (1 - part, part), ends):
        spot = made[end[1] - top : end[3] - top, end[0] - left : end[2] - left]
        cv2.scaleAdd(piece["picture"], share, spot, spot)
    return two | {"picture": made, "x": left, "y": top}


def patched(look: dict, one: dict, two: dict, part: float) -> numpy.ndarray:
    """A small piece of the picture, between two steps of a movement. Its edge is soft."""
    made = look["picture"].copy()
    high, wide = one["picture"].shape[:2]
    left, top = one["x"] - look["x"], one["y"] - look["y"]
    a, b = max(0, -left), max(0, -top)
    c, d = min(wide, made.shape[1] - left), min(high, made.shape[0] - top)
    if c - a < 2 or d - b < 2:
        return made
    piece = cv2.addWeighted(one["picture"], 1 - part, two["picture"], part, 0)[b:d, a:c]
    edge = numpy.minimum.outer(
        numpy.minimum(numpy.arange(d - b), numpy.arange(d - b)[::-1]),
        numpy.minimum(numpy.arange(c - a), numpy.arange(c - a)[::-1]),
    )
    soft = numpy.clip(edge / 5, 0, 1)[..., None].astype(numpy.float32)
    spot = made[top + b : top + d, left + a : left + c]
    spot += (piece - spot) * soft
    return made


class Shot:
    """One shot, read once and drawn as often as there are frames."""

    def __init__(self, folder: Path) -> None:
        self.about = json.loads((folder / "shot.json").read_text("utf-8"))
        self.width, self.height = self.about["width"], self.about["height"]
        self.moves = self.about["moves"]
        self.layers = []
        for one in self.about["layers"]:
            kind = one.get("kind", "mover")
            ready = dict(one, kind=kind, looks=[self.read(folder, one, kind == "base") | {"from": -1.0}])
            ready["looks"] += [
                self.read(folder, pose) | {"from": pose["from"], "after": pose.get("after", 0.0)}
                for pose in one.get("poses") or []
            ]
            ready["dark"] = self.read(folder, one["shadow"]) if one.get("shadow") else None
            self.layers.append(ready)
        self.views = [(0.0, numpy.eye(3))]
        self.film_look = Night(self.width, self.height) if self.about.get("finish") == "case" else None

    def read(self, folder: Path, one: dict, solid: bool = False) -> dict:
        picture = cv2.imread(
            str(folder / Path(one["file"]).name), cv2.IMREAD_COLOR if solid else cv2.IMREAD_UNCHANGED
        )
        if picture is None:
            raise ValueError(f"{one['file']} can't be read")
        if not solid:
            picture = picture.astype(numpy.float32)
            if picture.shape[2] == 3:
                picture = numpy.dstack([picture, numpy.full(picture.shape[:2], 255, numpy.float32)])
            picture[..., :3] *= picture[..., 3:] / 255
        look = {"picture": picture, "x": one.get("x", 0), "y": one.get("y", 0), "scale": one.get("scale", 1)}
        if one.get("life"):
            look["life"] = Life(folder / Path(one["life"]["file"]).name, one["life"], picture.shape[:2])
        if one.get("loops"):
            look["loops"] = [
                loop | {"pictures": [self.read(folder, step) for step in loop["pictures"]]}
                for loop in one["loops"]
            ]
        return look | {"points": one.get("points") or {}}

    def frame(self, u: float, seconds: float) -> numpy.ndarray:
        """The picture at one moment, u from 0 to 1."""
        eye = language.eye(self.moves, u, seconds)
        closer = 1 - 1 / max(
            0.5, eye["near"]
        )  # how far the camera went, compared with how far away the subject is
        view = [how for start, how in self.views if start <= u + 1e-6][-1]
        made = None
        for one in self.layers:
            deep = max(0.12, one["deep"])
            zoom = deep / max(0.05, deep - closer)
            shift = numpy.array([-eye["side"] * self.width / deep, eye["up"] * self.height / deep])
            whole = view @ self.around((self.width / 2, self.height / 2), zoom, zoom, 0.0, shift)
            if one["kind"] == "base":
                made = cv2.warpAffine(
                    one["looks"][0]["picture"],
                    whole[:2],
                    (self.width, self.height),
                    flags=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REPLICATE,
                ).astype(numpy.float32)
                continue
            if one["kind"] == "front":
                self.lay(made, one["looks"][0], whole)
                continue
            now = self.now(one, u, seconds)
            if now["seen"] <= 0.004:
                continue
            own, (aside, higher, grow) = self.place(one, now)
            if one["dark"] is not None:
                lifted = min(1.0, max(0.0, now["up"] * 2.2))
                small = max(0.02, grow * (1 - 0.35 * lifted))
                under = self.around(
                    one["foot"], small, small, 0.0, numpy.array([aside, -(higher - now["up"] * self.height)])
                )
                self.lay(made, one["dark"], whole @ under, now["seen"] * (1 - 0.92 * lifted))
            if self.film_look:
                self.lay(made, self.worn(one, now, u, seconds), whole @ own, now["seen"])
                continue
            look = self.look(one, u)
            hop = self.just(one["looks"], look, u, seconds)
            own = self.around(
                one["foot"],
                grow * now["wide"] * self.turned(now["turn"]) * (2 - hop),
                grow * now["tall"] * hop,
                now["lean"],
                numpy.array([aside, -higher]),
            )
            self.lay(made, look, whole @ own, now["seen"])
        if self.film_look:
            made = self.film_look.over(made, u)
        return numpy.clip(made, 0, 255).astype(numpy.uint8)

    def now(self, one: dict, u: float, seconds: float) -> dict:
        """Where a piece is at this moment."""
        alive, moves = bool(one["looks"][0].get("life")), self.moves
        walks = any(loop["kind"] == "walk" for loop in one["looks"][0].get("loops") or [])
        if walks:  # in real steps, and as fast as a person does
            moves = [move for move in moves if move["id"] != one["id"] or not self.on_foot(move)]
        now = language.state(moves, one["id"], u, seconds, bool(self.film_look), alive)
        if walks:
            own = [move for move in self.moves if self.on_foot(move) or move["do"] == "then"]
            middle, half = one["foot"][0], 0.45 * one["meter"]
            edges = {
                "left": (middle + half) / one["meter"],
                "right": (self.width - middle + half) / one["meter"],
            }
            aside, by = language.stroll(own, one["id"], u * seconds, seconds, edges)
            now["side"] += aside * one["meter"] / self.width
            now["by"] = tuple(a + b for a, b in zip(now["by"], by))
        return now

    @staticmethod
    def on_foot(move: dict) -> bool:
        return (
            move["do"] == "moves" or move["do"] in ("enters", "leaves") and move["side"] in ("left", "right")
        )

    def place(self, one: dict, now: dict) -> tuple[numpy.ndarray, tuple[float, float, float]]:
        by, meter = now["by"], one.get("meter", self.width / 3)
        right, up = one.get("right", [1, 0, 0]), one.get("up", [0, 0, 1])
        aside = sum(a * b for a, b in zip(by, right)) * meter + now["side"] * self.width
        higher = sum(a * b for a, b in zip(by, up)) * meter + now["up"] * self.height
        grow = now["grow"]
        if one.get("back"):  # going away makes it smaller
            away = -sum(a * b for a, b in zip(by, one["back"])) * meter / self.long
            grow *= 1 / max(0.2, 1 + away * 0.72 / 1)
        wide = grow * now["wide"] * self.turned(now["turn"])
        how = self.around(one["foot"], wide, grow * now["tall"], now["lean"], numpy.array([aside, -higher]))
        return how, (aside, higher, grow)

    # ---------------------------------------------------------------- people who are alive

    def steps(self, one: dict, u: float, seconds: float) -> tuple[dict, dict, float]:
        """The picture it was, the picture it becomes, and how far it is on the way."""
        looks, clock = one["looks"], u * seconds
        begins = [-1.0]
        for look in looks[1:]:
            start = look["from"] * seconds
            last = max(pose["after"] for pose in looks[1:] if pose["from"] == look["from"])
            quick = (
                min(1.0, max(0.1, seconds - start - 0.05) / last) if last else 1.0
            )  # it still has to fit in
            begins.append(start + look["after"] * quick)
        at = max(k for k, begin in enumerate(begins) if begin <= clock + 1e-6)
        if at + 1 < len(looks) and looks[at + 1]["after"]:
            start = looks[at + 1]["from"] * seconds
            begin = max(begins[at], start)
            if clock >= start:
                return looks[at], looks[at + 1], (clock - begin) / max(1e-6, begins[at + 1] - begin)
        if at and not looks[at]["after"]:  # a thing that is suddenly another one
            return looks[at - 1], looks[at], float(language.glide((clock - begins[at]) / FADE))
        return looks[at], looks[at], 1.0

    def worn(self, one: dict, now: dict, u: float, seconds: float) -> dict:
        """The picture at this moment: breathing, typing, or on its way to another pose."""
        old, new, part = self.steps(one, u, seconds)
        if part >= 1 or old is new:
            return self.lively(one, new, now, u, seconds)
        if part <= 0:
            return self.lively(one, old, now, u, seconds)
        return mixed(self.lively(one, old, now, u, seconds), self.lively(one, new, now, u, seconds), part)

    def lively(self, one: dict, look: dict, now: dict, u: float, seconds: float) -> dict:
        look = dict(look)
        for loop in look.get("loops") or []:
            first, second, part = self.turn_of(one, loop, now, u, seconds)
            if loop["kind"] in ("walk", "press"):
                look |= mixed(loop["pictures"][first], loop["pictures"][second], part)
            else:
                look["picture"] = patched(look, loop["pictures"][first], loop["pictures"][second], part)
        if look.get("life"):
            look["picture"] = look["life"].bent(look["picture"], u * seconds, now["nod"])
        return look

    def turn_of(self, one: dict, loop: dict, now: dict, u: float, seconds: float) -> tuple[int, int, float]:
        """Which two pictures of a movement this moment lies between."""
        many, clock = len(loop["pictures"]), u * seconds
        if loop["kind"] == "type":
            at = clock / loop["seconds"] % 1 * many
        elif loop["kind"] == "walk":  # the feet go as far as they do, and at the end both stand on the floor
            end = self.now(one, 1.0, seconds)
            way = math.dist([*now["by"], now["side"] * self.width / one["meter"]],
                            [*end["by"], end["side"] * self.width / one["meter"]])  # fmt: skip
            leaves = any(move["id"] == one["id"] and move["do"] == "leaves" for move in self.moves)
            at = ((way if leaves else -way) / loop["meters"] + 0.05) % 1 * many
        elif loop["kind"] == "wave":
            at = min(many - 1.001, max(0.0, (now["wave"] + 1) / 2 * (many - 1)))
        else:
            comes = max(
                move["to"] for move in self.moves if move["id"] == one["id"] and move["do"] == "enters"
            )
            at = min(
                many - 1.001, float(language.glide((clock - comes * seconds + 0.12) / PRESS)) * (many - 1)
            )
        first = int(at) % many
        return first, (first + 1) % many, at - int(at)

    def where(self, name: str, part: str, u: float, seconds: float) -> tuple[float, float]:
        """Where somebody's head or hand is in the finished picture, without the camera. To measure how softly it
        moves."""
        one = next(layer for layer in self.layers if layer.get("id") == name)
        now = self.now(one, u, seconds)
        old, new, share = self.steps(one, u, seconds)
        spots = []
        for look in (old, new):
            spot = numpy.array(look["points"][part], float)
            for loop in look.get("loops") or []:
                first, second, mix = self.turn_of(one, loop, now, u, seconds)
                a, b = (numpy.array(loop["pictures"][k]["points"][part], float) for k in (first, second))
                spot = a + (b - a) * mix
            if look.get("life"):
                spot = spot + look["life"].at(spot - (look["x"], look["y"]), u * seconds, now["nod"])
            spots.append(spot)
        x, y = spots[0] + (spots[1] - spots[0]) * min(1.0, max(0.0, share))
        x, y, _ = self.place(one, now)[0] @ (x, y, 1)
        return float(x), float(y)

    # ---------------------------------------------------------------- cuts inside the shot

    def cut(self, times: list[float], seconds: float) -> int:
        """At these seconds the picture changes: to a closer view of what matters then, and at the next one back.
        Gives back how many of them it could do. A view that would cut through a word isn't used."""
        self.views, closer, ends = [(0.0, numpy.eye(3))], False, [0.0]
        for at in sorted(times):  # less than half a second is a flicker, not a picture
            if at - ends[-1] >= 0.5 and seconds - at >= 0.5:
                ends.append(at)
        ends = [*ends[1:], seconds]
        for start, end in zip(ends, ends[1:]):
            how = numpy.eye(3) if closer else self.closer(start / seconds, end / seconds, seconds)
            if how is not None:
                self.views.append((start / seconds, how))
                closer = not closer
        return len(self.views) - 1

    def closer(self, begins: float, ends: float, seconds: float) -> numpy.ndarray | None:
        """The best closer view of this stretch: the thing that matters is big in it, and little else is cut in two."""
        moments = [begins + (ends - begins) * part for part in (0.1, 0.5, 0.95)]
        found, there, words, people = [], [], [], []
        for one in self.layers:
            if one["kind"] in ("base", "front", "alive"):
                words += one.get("words") or []
                people += one.get("people") or []
                continue
            looks = [self.look(one, u) for u in moments]
            spots = [
                (look["x"], look["y"], look["x"] + size[1], look["y"] + size[0])
                for look in looks
                for size in [[length * look["scale"] for length in look["picture"].shape[:2]]]
            ]
            box = self.reach(one, spots, moments, seconds)
            if box is None:
                continue
            words += [
                seen
                for word in one.get("words") or []
                if (seen := self.reach(one, [word] * len(moments), moments, seconds))
            ]
            for both in one.get("people") or []:
                both = [self.reach(one, [part] * len(moments), moments, seconds) for part in both]
                people += [both] if all(both) else []
            if one.get("label"):  # nobody goes closer because of a label, they only mustn't cut through it
                continue
            wide, tall = (box[2] - box[0]) / self.width, (box[3] - box[1]) / self.height
            if wide * tall < 0.015 or wide > 0.97 and tall > 0.9:
                continue
            busy = any(
                move["id"] == one["id"] and move["from"] < ends and move["to"] > begins for move in self.moves
            )
            there.append((math.sqrt(min(0.4, wide * tall)) * (1.5 if busy else 1.0), box))
            if wide <= 0.97 and tall <= 0.9:
                found.append(there[-1])
        middle = (self.width * 0.2, self.height * 0.2, self.width * 0.8, self.height * 0.62)
        best, chosen = -0.1, None  # worse than that, and the shot is better as it is
        for worth, box in [*found, (0.05, middle)]:
            for zoom, spot in itertools.product((CLOSEST, 1.46, LEAST), (0.34, 0.42, 0.5, 0.58)):
                view = self.view_of(box, zoom, spot)
                # The camera still moves a little, so words keep away from the edge.
                room = 0.035 * self.width / zoom
                calm = (view[0] + room, view[1] + room, view[2] - room, view[3] - room)
                if any(inside(one, view) > 0 and inside(one, calm) < 1 for one in words):
                    continue
                if any(headless(head, body, view) for head, body in people):
                    continue
                # Half a face at the side is allowed, it only isn't nice.
                cut = sum(0.6 * part * (1 - part) for head, _ in people for part in [inside(head, view)])
                for size, one in there:
                    part = inside(one, view)
                    # Without its upper part, a bee or a person is only a belly.
                    cut += size * (
                        0.4 * 4 * part * (1 - part) + (0.9 if 0 < part < 1 and one[1] < view[1] else 0)
                    )
                score = worth * inside(box, view) + 0.4 * (zoom - LEAST) - cut
                if score > best:
                    best, chosen = score, (zoom, view)
        if chosen is None:
            return None
        zoom, (left, top, *_) = chosen
        return numpy.array([[zoom, 0, -left * zoom], [0, zoom, -top * zoom], [0, 0, 1.0]])

    def view_of(self, box: tuple, zoom: float, spot: float) -> tuple[float, float, float, float]:
        """The part of the picture with this box in its middle, `spot` of the way down, and nothing beyond the edge."""
        wide, high = self.width / zoom, self.height / zoom
        # What is too big to fit is seen from its upper part, where a face is.
        x, y = (box[0] + box[2]) / 2, min((box[1] + box[3]) / 2, box[1] + 0.3 * high)
        left = min(max(0.0, x - wide / 2), self.width - wide)
        top = min(max(0.0, y - spot * high), self.height - high)
        return left, top, left + wide, top + high

    def look(self, one: dict, u: float) -> dict:
        return [pose for pose in one["looks"] if pose["from"] <= u][-1]

    def reach(self, one: dict, spots: list, moments: list[float], seconds: float) -> tuple | None:
        """All the room that something on this piece takes up in these moments. Only roughly: without the camera and
        without turns."""
        boxes = []
        for (left, top, right, low), u in zip(spots, moments):
            now = self.now(one, u, seconds)
            if now["seen"] < 0.5:
                continue
            by, meter, foot, grow = now["by"], one.get("meter", self.width / 3), one["foot"], now["grow"]
            along, up = one.get("right", [1, 0, 0]), one.get("up", [0, 0, 1])
            x = sum(a * b for a, b in zip(by, along)) * meter + now["side"] * self.width
            y = -sum(a * b for a, b in zip(by, up)) * meter - now["up"] * self.height
            across = [foot[0] + (edge - foot[0]) * grow + x for edge in (left, right)]
            down = [foot[1] + (edge - foot[1]) * grow + y for edge in (top, low)]
            boxes.append(
                (
                    max(0.0, across[0]),
                    max(0.0, down[0]),
                    min(self.width, across[1]),
                    min(self.height, down[1]),
                )
            )
        boxes = [box for box in boxes if box[2] - box[0] > 2 and box[3] - box[1] > 2]
        if not boxes:
            return None
        edges = list(zip(*boxes))
        return min(edges[0]), min(edges[1]), max(edges[2]), max(edges[3])

    @property
    def long(self) -> int:
        return max(self.width, self.height)

    @staticmethod
    def just(looks: list, look: dict, u: float, seconds: float) -> float:
        """A change of pose lands with a small squash, so it reads as a move and not as a mistake."""
        if look is looks[0]:
            return 1.0
        after = (u - look["from"]) * seconds
        return 1 - 0.09 * math.exp(-13 * after) * math.cos(30 * after)

    @staticmethod
    def turned(degrees: float) -> float:
        """A flat thing that spins gets narrow and wide again."""
        if degrees % 360 == 0:
            return 1.0
        wide = math.cos(math.radians(degrees))
        return math.copysign(max(0.06, abs(wide)), wide)

    @staticmethod
    def around(middle, wide: float, tall: float, lean: float, shift) -> numpy.ndarray:
        """Grow and turn around one spot, then move."""
        a = math.radians(lean)
        turn = numpy.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]) @ numpy.diag(
            [wide, tall]
        )
        x, y = middle
        made = numpy.eye(3)
        made[:2, :2] = turn
        made[:2, 2] = numpy.array([x, y]) + shift - turn @ numpy.array([x, y])
        return made

    def lay(self, onto: numpy.ndarray, piece: dict, how: numpy.ndarray, seen: float = 1.0) -> None:
        """Lays one cut out piece on the picture, only where it is."""
        high, wide = piece["picture"].shape[:2]
        here = how @ numpy.array(
            [[piece["scale"], 0, piece["x"]], [0, piece["scale"], piece["y"]], [0, 0, 1]]
        )
        corners = here @ numpy.array([[0, wide, 0, wide], [0, 0, high, high], [1, 1, 1, 1]])
        left, right = (
            max(0, math.floor(corners[0].min()) - 1),
            min(self.width, math.ceil(corners[0].max()) + 1),
        )
        top, low = max(0, math.floor(corners[1].min()) - 1), min(self.height, math.ceil(corners[1].max()) + 1)
        if right - left < 1 or low - top < 1:
            return
        here = numpy.array([[1, 0, -left], [0, 1, -top], [0, 0, 1]]) @ here
        size = math.sqrt(abs(numpy.linalg.det(here[:2, :2])))
        picture = piece["picture"]
        if size < 0.5:  # much smaller, so first make it smaller in a clean way
            part = max(0.02, size * 1.6)
            picture = cv2.resize(
                picture,
                (max(1, round(wide * part)), max(1, round(high * part))),
                interpolation=cv2.INTER_AREA,
            )
            here = here @ numpy.diag([wide / picture.shape[1], high / picture.shape[0], 1])
        # half a dot, because the middle of the first dot is at 0.5
        here = (
            numpy.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1]])
            @ here
            @ numpy.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1]])
        )
        moved = cv2.warpAffine(
            picture,
            here[:2],
            (right - left, low - top),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0, 0),
        )
        if seen < 1:
            moved *= seen
        spot = onto[top:low, left:right]
        spot *= 1 - moved[..., 3:] / 255
        spot += moved[..., :3]


def inside(box: tuple, view: tuple) -> float:
    """How much of something is in the view, from 0 to 1. A hair at the edge doesn't count."""
    across = min(box[2], view[2]) - max(box[0], view[0])
    down = min(box[3], view[3]) - max(box[1], view[1])
    part = max(0.0, across) * max(0.0, down) / max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
    return 0.0 if part < 0.02 else 1.0 if part > 0.98 else part


def headless(head: tuple, body: tuple, view: tuple) -> bool:
    """Somebody is in the picture, but their head is above it."""
    across = min(head[2], view[2]) - max(head[0], view[0])
    return across > 0.25 * (head[2] - head[0]) and head[1] < view[1] and inside(body, view) > 0


def best(moves: list[dict]) -> float:
    """The moment that shows the shot best: everything has come in, nothing has left yet."""
    came = [
        one["to"] for one in moves if one["do"] in ("drops", "pops", "enters", "appears") and one["to"] < 0.95
    ]
    gone = [one["from"] for one in moves if one["do"] in ("leaves", "vanishes", "tips")]
    changed = [one["from"] for one in moves if one["do"] == "then"]
    late = min([0.85, *gone])
    return max(0.05, min(late, max([0.45, *(c + 0.06 for c in came), *(c + 0.08 for c in changed)])))


def film(shot: Shot, seconds: float, target: Path, rate: int = 30, quality: str = "18") -> None:
    # Grain is hard to pack. Without an upper limit a long dark shot gets five times as big as any other.
    most = ("-maxrate", "12M", "-bufsize", "12M") if shot.film_look else ()
    order = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{shot.width}x{shot.height}",
        "-r",
        str(rate),
        "-i",
        "-",
    ]
    order += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        quality,
        *most,
        "-g",
        str(rate * 2),
        "-preset",
        "veryfast",
        "-movflags",
        "+faststart",
        str(target),
    ]
    total = max(2, round(seconds * rate))
    with subprocess.Popen(order, stdin=subprocess.PIPE) as made:  # noqa: S603 - only our own words
        for number in range(total):
            made.stdin.write(shot.frame(number / (total - 1), seconds).tobytes())
        made.stdin.close()
    if made.returncode:
        raise RuntimeError("ffmpeg could not write the film")


def main() -> None:
    words = argparse.ArgumentParser(description=__doc__)
    words.add_argument("folder", type=Path)
    words.add_argument("--out", type=Path, required=True)
    words.add_argument("--seconds", type=float, default=2.5)
    words.add_argument("--at", type=float)
    words.add_argument("--rate", type=int, default=30)
    words.add_argument(
        "--cuts", type=float, nargs="*", default=[], help="seconds with a closer view, then back"
    )
    asked = words.parse_args()
    shot = Shot(asked.folder)
    shot.cut(asked.cuts, asked.seconds)
    if asked.out.suffix == ".png":
        moment = best(shot.moves) if asked.at is None else asked.at
        cv2.imwrite(str(asked.out), shot.frame(moment, asked.seconds))
    else:
        film(shot, asked.seconds, asked.out, asked.rate)


if __name__ == "__main__":
    main()
