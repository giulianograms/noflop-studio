"""What people do while a shot goes on: they breathe, look around a little, type, wave, walk, press a key.

Every movement here begins and ends softly and only turns joints as far as figure.JOINTS lets them. Only numpy, no
Blender in here.
"""

from __future__ import annotations

import math

import numpy as np

try:  # next to this file, as in Blender
    import figure
except ImportError:  # inside our app
    from shared.build_kit import figure

TYPING = 2.4
"""After so many seconds the hands do the same again."""
TAPS = (
    # which hand, which finger, and when it is up. The hands take turns, and nobody types like a clock.
    (-1, 0, 0.12), (1, 1, 0.38), (-1, 2, 0.60), (1, 0, 0.84), (-1, 1, 1.10), (1, 2, 1.32), (1, 3, 1.56),
    (-1, 0, 1.70), (1, 1, 1.96), (-1, 3, 2.16),
)  # fmt: skip
UP = 0.52
"""How long one finger is on its way up and down again."""
FRONT, BACK, STAND = 0.285, 0.34, 0.59
WALK = (FRONT + BACK) / STAND
"""How far a foot reaches to the front and to the back, how much of the time it is on the floor, and how far two steps
go."""


def hill(x) -> float:
    """From 0 up to 1 and back to 0, soft at both ends and at the top."""
    return (0.5 - 0.5 * math.cos(2 * math.pi * x)) ** 1.5 if 0 < x < 1 else 0.0


def moved(arm: dict, by, spin=None, how=None) -> dict:
    """The same arm with its hand a little further. The shoulder stays where it is, the elbow goes along."""
    side, start = arm["side"], arm["start"]
    pole = (arm["elbow"] - start) - (arm["wrist"] - start) * 0.5
    elbow, wrist = figure.bend(start, arm["wrist"] + by, figure.UPPER, figure.LOWER, pole)
    turn = arm["turn"] if spin is None else spin @ arm["turn"]
    turn = figure.jointed(side, elbow - start, wrist - elbow, turn)
    return arm | {"elbow": elbow, "wrist": wrist, "turn": turn, "how": arm["how"] if how is None else how}


def typing(body, seconds: float) -> list[dict]:
    """Both arms at one moment. The fingers go up and down softly, and the hands go to and fro over the keys."""
    arms, whole = [], 2 * math.pi * seconds / TYPING
    for arm in body.arms:
        if arm["name"] != "type":
            arms.append(arm)
            continue
        side, how, busy = arm["side"], arm["how"].copy(), 0.0
        for hand, finger, at in TAPS:
            if hand != side:
                continue
            up = hill(((seconds - at + TYPING / 2) % TYPING - TYPING / 2) / UP + 0.5)
            how[finger * 3 : finger * 3 + 3] -= np.array([5.5, 3.0, 0.5]) * up
            busy += up
        late = 0.0 if side < 0 else 2.1
        by = (0.005 * math.sin(whole + late), 0.0035 * math.sin(whole + late + 1.3),
              0.0016 * min(1.0, busy) + 0.0006 * (1 + math.sin(2 * whole + late)))  # fmt: skip
        arms.append(moved(arm, by, figure.turned(0, 0, 1.4 * math.sin(whole + late + 0.6)), how))
    return arms


def waving(body, part: float) -> list[dict]:
    """The hand on one side for -1 and on the other side for 1. The elbow stays, and the hand comes a little later."""
    arms = []
    for arm in body.arms:
        if arm["name"] not in ("wave", "up"):
            arms.append(arm)
            continue
        swing = figure.turned(0, 15 * part, 0)
        wrist = arm["elbow"] + swing @ (arm["wrist"] - arm["elbow"])
        turn = figure.turned(0, 24 * part, 0) @ arm["turn"]
        turn = figure.jointed(arm["side"], arm["elbow"] - arm["start"], wrist - arm["elbow"], turn)
        arms.append(arm | {"wrist": wrist, "turn": turn})
    return arms


def walking(doing: dict, part: float, slim: bool = False, hood: bool = False):
    """Somebody who walks, at one moment of two steps. The foot that is on the floor goes back as fast as they go
    forward, so it never slides."""
    feet = []
    for side in (-1, 1):
        at = (part + (0.0 if side > 0 else 0.5)) % 1.0
        if at < STAND:
            along = at / STAND
            feet.append(
                (
                    -FRONT + (FRONT + BACK) * along,
                    0.0,
                    -9 + 9 * soft(along / 0.18) + 38 * soft((along - 0.62) / 0.38),
                )
            )
        else:
            along = (at - STAND) / (1 - STAND)
            # It leaves the floor as fast as it was going, and comes down as fast as the floor goes.
            back = WALK * (1 - STAND)
            y = hermite(along, BACK, -FRONT, back, back)
            toes = 38 - 47 * soft(along) + 30 * hill(min(1.0, along / 0.8))
            feet.append((y, 0.05 * math.sin(math.pi * along) ** 2, toes))
    # Lowest when the heel lands and highest when one leg passes the other, so the leg that carries is nearly straight.
    high = 0.915 - 0.02 * math.cos(4 * math.pi * part)
    body = figure.Body(doing | {"body": "walks", "feet": feet, "hip": high}, slim=slim, hood=hood)
    swing = math.cos(2 * math.pi * part)
    for number, arm in enumerate(body.arms):
        if arm["name"] == "down":  # an arm goes to the front with the leg on the other side
            by = figure.turned(17 * swing * arm["side"], 0, 0)
            elbow = arm["start"] + by @ (arm["elbow"] - arm["start"])
            more = by @ figure.turned(-10 * max(0.0, -swing * arm["side"]), 0, 0)
            wrist = elbow + more @ (arm["wrist"] - arm["elbow"])
            turn = figure.jointed(arm["side"], elbow - arm["start"], wrist - elbow, more @ arm["turn"])
            body.arms[number] = arm | {"elbow": elbow, "wrist": wrist, "turn": turn}
    return body


def soft(x: float) -> float:
    return float(figure.soften(x))


def hermite(t: float, a: float, b: float, va: float, vb: float) -> float:
    """From a to b, leaving with one speed and arriving with another."""
    return (
        (2 * t**3 - 3 * t**2 + 1) * a
        + (t**3 - 2 * t**2 + t) * va
        + (3 * t**2 - 2 * t**3) * b
        + (t**3 - t**2) * vb
    )


def pressing(part: float) -> np.ndarray:
    """The fingers of a hand that presses a key: 0 is just above it, 1 is down on it."""
    how = figure.curled("press").copy()
    how[0:3] -= np.array([12.0, 5.0, 0.0]) * (1 - part)
    return how


# ---------------------------------------------------------------- nobody ever stands quite still


MODES = ("breath", "nod", "turn", "sway")


def rhythm(number: int) -> list[list[list[float]]]:
    """For every mode: how much, how many seconds, and where it begins. Everybody has their own, or a group would
    breathe like one."""
    dice = np.random.default_rng(100 + number)
    own, late = dice.uniform(0.92, 1.1, 4), dice.uniform(0, 2 * math.pi, 7)
    return [
        [[1.0, 4.0 * own[0], late[0]]],
        [[0.9, 5.6 * own[1], late[1]], [0.45, 3.3 * own[1], late[2]]],
        [[1.5, 7.4 * own[2], late[3]], [0.6, 4.4 * own[2], late[4]]],
        [[1.0, 6.2 * own[3], late[5]], [0.35, 3.7 * own[3], late[6]]],
    ]


def along(arm: dict, spots) -> np.ndarray:
    """0 at the shoulder, 1 at the wrist and in the hand."""
    one, two = arm["elbow"] - arm["start"], arm["wrist"] - arm["elbow"]
    a = np.clip((spots - arm["start"]) @ one / float(one @ one), 0, 1) * 0.5
    b = np.clip((spots - arm["elbow"]) @ two / float(two @ two), 0, 1) * 0.5
    return a + b


def drift(body, name: str, spots) -> np.ndarray:
    """How far every spot of one piece goes when each mode is at 1: spots x modes x 3, in meters."""
    spots = np.asarray(spots, float)
    found, seated = np.zeros((len(spots), len(MODES), 3)), body.sits
    q = body.straight(spots.astype(np.float32)).astype(float)
    base = figure.Body.over(body, (0, 0, 0.94))

    def looks(at) -> tuple[np.ndarray, np.ndarray]:
        out = at - body.neck
        side, up = body.up[:, 0], body.up[:, 2]
        return np.cross(side, out) * math.radians(1), np.cross(up, out) * math.radians(1)

    def sways(at) -> np.ndarray:
        low, high = (base[2] - 0.05, 0.75) if seated else (0.05, 1.45)
        part = np.clip((at[..., 2] - low) / high, 0, 1.3) ** 1.3
        return np.stack([0.006 * part, -0.002 * part, np.zeros_like(part)], -1)

    if name in ("body", "shirt"):
        high = figure.soften((q[:, 2] - 1.02) / 0.4)
        chest = np.exp(-(((q[:, 2] - 1.27) / 0.15) ** 2))
        out = np.stack([q[:, 0] * 0.4, q[:, 1], np.zeros(len(q))], 1) @ body.up.T
        out /= np.maximum(0.05, np.linalg.norm(out, axis=1))[:, None]
        found[:, 0] = out * 0.0032 * chest[:, None] + np.array([0, 0, 0.0046]) * high[:, None]
        found[:, 3] = sways(spots)
    elif name in ("skull", "hair"):
        found[:, 0] = (0, -0.0006, 0.0046)
        part = figure.soften((q[:, 2] - 1.47) / 0.1)[:, None]
        found[:, 1], found[:, 2] = (way * part for way in looks(spots))
        found[:, 3] = sways(spots)
    elif name.endswith("hand"):
        arm = body.arms[name == "left hand"]
        part = along(arm, spots)
        rests = arm["name"] == "type" or (seated and arm["name"] in ("down", "hips"))
        free = (1 - part if rests else np.ones(len(part)))[:, None]
        found[:, 0] = np.array([0, 0, 0.0046]) * free
        found[:, 3] = sways(np.broadcast_to(arm["start"], spots.shape)) * free
        if arm["name"] in ("phone", "chin", "head"):  # what touches the head goes with the head
            nod, turn = looks(body.palm(arm))
            found[:, 1], found[:, 2] = part[:, None] ** 2 * nod, part[:, None] ** 2 * turn
    return found
