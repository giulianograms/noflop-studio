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
                self.read(folder, pose) | {"from": pose["from"]} for pose in one.get("poses") or []
            ]
            ready["dark"] = self.read(folder, one["shadow"]) if one.get("shadow") else None
            self.layers.append(ready)
        self.views = [(0.0, numpy.eye(3))]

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
        return {"picture": picture, "x": one.get("x", 0), "y": one.get("y", 0), "scale": one.get("scale", 1)}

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
            now = language.state(self.moves, one["id"], u, seconds)
            if now["seen"] <= 0.004:
                continue
            by, meter = now["by"], one.get("meter", self.width / 3)
            right, up = one.get("right", [1, 0, 0]), one.get("up", [0, 0, 1])
            aside = sum(a * b for a, b in zip(by, right)) * meter + now["side"] * self.width
            higher = sum(a * b for a, b in zip(by, up)) * meter + now["up"] * self.height
            grow = now["grow"]
            if one.get("back"):  # going away makes it smaller
                away = -sum(a * b for a, b in zip(by, one["back"])) * meter / self.long
                grow *= 1 / max(0.2, 1 + away * 0.72 / 1)
            wide = grow * now["wide"] * self.turned(now["turn"])
            if one["dark"] is not None:
                lifted = min(1.0, max(0.0, now["up"] * 2.2))
                small = max(0.02, grow * (1 - 0.35 * lifted))
                own = self.around(
                    one["foot"], small, small, 0.0, numpy.array([aside, -(higher - now["up"] * self.height)])
                )
                self.lay(made, one["dark"], whole @ own, now["seen"] * (1 - 0.92 * lifted))
            look = self.look(one, u)
            hop = self.just(one["looks"], look, u, seconds)
            own = self.around(
                one["foot"],
                wide * (2 - hop),
                grow * now["tall"] * hop,
                now["lean"],
                numpy.array([aside, -higher]),
            )
            self.lay(made, look, whole @ own, now["seen"])
        return numpy.clip(made, 0, 255).astype(numpy.uint8)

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
        found, there, words = [], [], []
        for one in self.layers:
            if one["kind"] in ("base", "front"):
                words += one.get("words") or []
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
                cut = 0.0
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
            now = language.state(self.moves, one["id"], u, seconds)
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
