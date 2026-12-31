"""People for the dark looks: smooth, life-size figures without a face you would know, like the ones in a shop window.

Nothing is downloaded. A body is written as soft round pieces that melt into each other, and a skin is put around them.
So every pose is one smooth body, and a knee or an elbow never has a seam. Only numpy, no Blender in here.
"""

from __future__ import annotations

import math

import numpy as np

HIGH = 1.78
SHOULDER, UPPER, LOWER = (0.178, 0.012, 1.432), 0.285, 0.255
"""Where an arm starts on somebody who stands, and how long its two parts are."""
THICK, COLLAR = 0.0085, 0.07
"""How far a T-shirt is away from the skin, and how wide it is around the neck."""
JOINTS = {
    # How far a joint goes, in degrees. This is the one rule for every pose and every step between two poses.
    "wrist up": (-20, 20),  # below zero the hand hangs down
    "wrist side": (-15, 15),
    "wrist turn": (-90, 90),  # zero is with the thumb on top
    "elbow": (2, 148),  # zero is a straight arm
    "knee": (0, 140),
    "ankle": (-20, 42),  # above zero the toes point down
    "neck up": (-28, 28),  # above zero they look at the floor
    "neck side": (-68, 68),
}


# ---------------------------------------------------------------- soft pieces, and how they melt together


def turned(x: float = 0, y: float = 0, z: float = 0) -> np.ndarray:
    """Degrees around x, then y, then z."""
    a, b, c = (math.radians(k) for k in (x, y, z))
    one = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    two = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    three = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return three @ two @ one


def egg(p, middle, radii, turn=None):
    """How far every point is from an egg. Below zero is inside."""
    q = p - np.asarray(middle, np.float32)
    if turn is not None:
        q = q @ np.asarray(turn, np.float32)
    r = np.asarray(radii, np.float32)
    far, steep = np.linalg.norm(q / r, axis=-1), np.linalg.norm(q / (r * r), axis=-1)
    return far * (far - 1) / np.maximum(steep, 1e-6)


def limb(p, a, b, ra, rb):
    """A round piece from a to b that gets thinner or thicker on the way."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    way = b - a
    t = np.clip((p - a) @ way / max(1e-9, float(way @ way)), 0, 1)
    return np.linalg.norm(p - a - t[..., None] * way, axis=-1) - (ra + (rb - ra) * t)


def melt(a, b, k):
    """Two pieces become one, with a soft bridge between them."""
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def carve(a, b, k):
    """Takes b out of a, with a soft edge."""
    return -melt(-a, b, k)


def meet(a, b, k):
    return -melt(-a, -b, k)


BLOCK = 6


def measured(how, axes: list, step: float) -> np.ndarray:
    """How far every dot is from the surface. First only one dot in every block, and then all of them where the surface
    is near. That is many times faster, and the skin is the same."""
    shape = tuple(len(axis) for axis in axes)
    blocks = [np.arange(0, n, BLOCK) for n in shape]
    middles = [axis[np.minimum(k + BLOCK // 2, len(axis) - 1)] for axis, k in zip(axes, blocks)]
    rough = np.stack(np.meshgrid(*middles, indexing="ij"), -1).reshape(-1, 3)
    far = np.concatenate([how(rough[k : k + 200_000]) for k in range(0, len(rough), 200_000)])
    value = far.reshape([len(k) for k in blocks]).astype(np.float32)
    for axis in range(3):
        value = np.repeat(value, BLOCK, axis)
    value = value[tuple(slice(0, n) for n in shape)].copy()
    near = np.argwhere(np.abs(far).reshape([len(k) for k in blocks]) < step * BLOCK * 1.9)
    inner = np.stack(np.meshgrid(*[np.arange(BLOCK)] * 3, indexing="ij"), -1).reshape(-1, 3)
    for k in range(0, len(near), 1500):
        at = (near[k : k + 1500, None] * BLOCK + inner[None]).reshape(-1, 3)
        at = at[(at < np.array(shape)).all(1)]
        spots = np.stack([axis[at[:, n]] for n, axis in enumerate(axes)], 1)
        value[tuple(at.T)] = how(spots)
    return value


def skin(how, low, high, step: float) -> tuple[np.ndarray, np.ndarray]:
    """Puts a skin around everything that is below zero: one corner in every cell that the surface goes through."""
    axes = [np.arange(a - 2 * step, b + 3 * step, step, dtype=np.float32) for a, b in zip(low, high)]
    shape = tuple(len(axis) for axis in axes)
    value = measured(how, axes, step)
    inside = value < 0
    total = np.zeros([n - 1 for n in shape] + [3], np.float32)
    count = np.zeros([n - 1 for n in shape], np.float32)
    corner = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]

    def part(what, at):
        return what[tuple(slice(o, n - 1 + o) for o, n in zip(at, shape))]

    for a in corner:
        for axis in range(3):
            if a[axis]:
                continue
            b = tuple(1 if k == axis else a[k] for k in range(3))
            va, vb = part(value, a), part(value, b)
            cross = part(inside, a) != part(inside, b)
            t = np.where(cross, va / np.where(cross, va - vb, 1), 0)
            for k in range(3):
                total[..., k] += np.where(cross, a[k] + (t if k == axis else 0), 0)
            count += cross
    used = count > 0
    number = np.full(count.shape, -1, np.int64)
    number[used] = np.arange(int(used.sum()))
    where = np.argwhere(used).astype(np.float32)
    points = (where + total[used] / count[used][:, None]) * step + np.array(
        [axis[0] for axis in axes], np.float32
    )
    faces = []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        cut = [slice(1, n - 1) for n in shape]
        cut[axis] = slice(0, shape[axis] - 1)
        nxt = list(cut)
        nxt[axis] = slice(1, shape[axis])
        a, b = inside[tuple(cut)], inside[tuple(nxt)]
        at = np.argwhere(a != b)
        if not len(at):
            continue
        out = a[tuple(at.T)]
        base = at + np.array([0 if k == axis else 1 for k in range(3)])

        def cell(du, dv, base=base, u=u, v=v):
            spot = base.copy()
            spot[:, u] -= du
            spot[:, v] -= dv
            return number[tuple(spot.T)]

        four = np.stack([cell(1, 1), cell(0, 1), cell(0, 0), cell(1, 0)], 1)
        four[~out] = four[~out][:, ::-1]
        faces.append(four)
    return points, np.concatenate(faces)


# ---------------------------------------------------------------- the head


def head(p):
    """Around the middle of the head, looking toward minus y. About 0.23 high."""
    flip = p * np.array([1, 1, 1], np.float32)
    side = flip.copy()
    side[:, 0] = np.abs(side[:, 0])  # both sides are the same
    d = egg(p, (0, 0.018, 0.034), (0.077, 0.096, 0.09))
    d = melt(d, egg(p, (0, -0.032, -0.012), (0.061, 0.066, 0.088)), 0.035)
    d = melt(d, egg(p, (0, -0.046, -0.066), (0.049, 0.047, 0.046)), 0.03)
    d = melt(d, egg(side, (0.041, -0.012, -0.06), (0.019, 0.038, 0.03), turned(28, 0, 0)), 0.03)  # jaw
    d = melt(d, egg(p, (0, -0.082, -0.095), (0.018, 0.014, 0.013)), 0.026)  # chin
    d = melt(d, egg(side, (0.036, -0.058, -0.02), (0.026, 0.026, 0.022)), 0.034)  # cheeks
    d = carve(d, egg(side, (0.03, -0.111, 0.003), (0.019, 0.02, 0.0115)), 0.022)  # where the eyes lie
    d = melt(d, egg(side, (0.027, -0.0865, 0.0225), (0.021, 0.0095, 0.0062), turned(0, 3, 24)), 0.02)  # brows
    d = melt(
        d, egg(side, (0.0305, -0.0805, 0.0025), (0.0155, 0.0115, 0.0095), turned(0, 0, 16)), 0.005
    )  # closed lids
    d = melt(d, limb(p, (0, -0.093, 0.014), (0, -0.1125, -0.025), 0.0056, 0.0088), 0.014)  # nose
    d = melt(d, egg(side, (0.0095, -0.1025, -0.029), (0.0068, 0.0088, 0.0058)), 0.007)
    d = melt(d, egg(p, (0, -0.0905, -0.058), (0.0265, 0.0145, 0.0165)), 0.012)  # around the mouth
    d = melt(
        d, egg(side, (0.007, -0.1015, -0.0535), (0.0155, 0.007, 0.0048), turned(0, 10, 0)), 0.004
    )  # lips
    d = melt(d, egg(p, (0, -0.1005, -0.0645), (0.0185, 0.0078, 0.0058)), 0.0035)
    d = carve(d, egg(p, (0, -0.1115, -0.0585), (0.025, 0.0085, 0.0012)), 0.003)
    ear = egg(side, (0.0785, 0.012, 0.0), (0.0075, 0.0185, 0.0305), turned(-10, 0, -18))
    ear = carve(ear, egg(side, (0.0885, 0.008, 0.003), (0.0075, 0.0105, 0.0195), turned(-10, 0, -18)), 0.006)
    d = melt(d, ear, 0.007)
    return d


def hair(p):
    """Short hair: a second skin over the upper part, with a clear line around the face."""
    side = p.copy()
    side[:, 0] = np.abs(side[:, 0])
    d = egg(p, (0, 0.021, 0.0385), (0.0815, 0.1005, 0.094))
    d = melt(d, egg(p, (0.012, -0.052, 0.098), (0.05, 0.034, 0.024), turned(24, 8, 0)), 0.03)
    x, y, z = side[:, 0], p[:, 1], p[:, 2]
    line = np.where(y < -0.03, 0.074 - 0.35 * np.maximum(0, x - 0.035), 0.0)  # over the forehead
    line = np.where(
        (y >= -0.03) & (y < 0.02), 0.074 + (y + 0.03) * -1.35 - 0.2 * np.maximum(0, x - 0.035), line
    )
    line = np.where(y >= 0.02, np.maximum(-0.055, 0.0065 - (y - 0.02) * 1.3), line)
    wave = 0.0011 * np.sin(p[:, 0] * 210 + p[:, 1] * 60) + 0.0009 * np.sin(p[:, 1] * 170 - p[:, 0] * 90)
    return meet(d + wave, line - z, 0.006)


def long_hair(p):
    side = p.copy()
    side[:, 0] = np.abs(side[:, 0])
    d = egg(p, (0, 0.026, 0.036), (0.089, 0.108, 0.1))
    d = melt(d, limb(side, (0.05, 0.05, 0.03), (0.062, 0.058, -0.2), 0.05, 0.034), 0.05)
    d = melt(d, limb(p, (0, 0.075, 0.03), (0, 0.085, -0.22), 0.055, 0.045), 0.05)
    face = egg(p, (0, -0.1, -0.022), (0.066, 0.105, 0.112))
    wave = 0.0014 * np.sin(side[:, 0] * 190 + p[:, 1] * 40)
    return carve(d + wave, face, 0.012)


def bun(p):
    d = melt(hair(p), egg(p, (0, 0.105, 0.085), (0.04, 0.038, 0.038)), 0.012)
    return d


def cap(p):
    d = egg(p, (0, 0.02, 0.04), (0.086, 0.104, 0.092))
    d = meet(d, 0.036 - p[:, 2] + 0.12 * (p[:, 1] - 0.02), 0.006)
    brim = egg(p, (0, -0.105, 0.046), (0.07, 0.072, 0.0085), turned(8, 0, 0))
    return melt(d, brim, 0.008)


def hood(p):
    d = egg(p, (0, 0.03, 0.028), (0.112, 0.128, 0.122))
    d = melt(d, egg(p, (0, 0.055, -0.13), (0.135, 0.105, 0.085)), 0.07)
    d = melt(d, limb(p, (0, 0.03, 0.145), (0, 0.075, 0.135), 0.02, 0.03), 0.05)
    return carve(d, egg(p, (0, -0.105, -0.012), (0.074, 0.125, 0.108)), 0.014)


HAIR = {"none": None, "short": hair, "curly": hair, "spiky": hair, "long": long_hair, "bun": bun, "cap": cap,
        "hat": cap, "beanie": cap, "helmet": cap, "hood": hood}  # fmt: skip


# ---------------------------------------------------------------- a hand


FINGERS = {
    # where each finger starts on the palm, how long its three parts are, how thick
    "index": ((0.092, -0.028), (0.044, 0.026, 0.021), 0.0092),
    "middle": ((0.096, -0.008), (0.048, 0.029, 0.022), 0.0096),
    "ring": ((0.091, 0.012), (0.044, 0.027, 0.021), 0.0091),
    "little": ((0.081, 0.030), (0.034, 0.021, 0.018), 0.0081),
}
CURLS = {
    # how far every joint of index, middle, ring and little is bent, then the thumb, then how far they are spread
    "relaxed": ((22, 26, 16), (28, 32, 18), (34, 36, 20), (38, 40, 22), 18, 1.0),
    "flat": ((4, 5, 4), (4, 5, 4), (5, 5, 4), (6, 6, 4), 8, 1.5),
    "type": ((19, 33, 16), (17, 29.5, 14.5), (18.5, 32.5, 16), (27, 46, 22), 6, 1.0),
    "press": ((16, 14, 6), (46, 70, 30), (56, 78, 34), (58, 80, 34), 30, 1.0),
    "point": ((4, 6, 4), (72, 88, 46), (76, 90, 48), (78, 90, 48), 46, 0.4),
    "grab": ((46, 48, 26), (48, 50, 28), (50, 52, 28), (52, 54, 30), 34, 1.0),
    "pinch": ((44, 46, 18), (50, 52, 24), (56, 58, 28), (60, 62, 30), 40, 1.0),
    "fist": ((82, 98, 52), (84, 100, 54), (86, 100, 54), (86, 100, 54), 58, 0.2),
}


def curled(pose) -> np.ndarray:
    """Every bend of a hand in one row of 14 numbers, so a hand can be on its way from one pose to another."""
    if not isinstance(pose, str):
        return np.asarray(pose, float)
    *bends, thumb, spread = CURLS[pose]
    return np.array([*(more for one in bends for more in one), thumb, spread], float)


def fingers(pose) -> list[list[tuple[np.ndarray, float]]]:
    """The joints of every finger. The wrist is at 0 0 0, the fingers go toward x, the palm looks down."""
    found, bends = [], curled(pose)
    thumb, spread = bends[12], bends[13]
    for number, (name, ((x, y), lengths, thick)) in enumerate(FINGERS.items()):
        at, angle = np.array([x, y, 0.004]), 0.0
        aside = {"index": -7, "middle": -1, "ring": 5, "little": 12}[name] * spread
        joints = [(at, thick * 1.06)]
        for part, length in enumerate(lengths):
            angle += bends[number * 3 + part]
            a, b = math.radians(angle), math.radians(aside)
            at = at + length * np.array([math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), -math.sin(a)])
            joints.append((at, thick * (1.0 - 0.07 * part)))
        found.append(joints)
    a = math.radians(thumb)
    start = np.array([0.026, -0.030, -0.006])
    one = start + 0.044 * np.array([0.74, -0.62, -0.26 - 0.3 * math.sin(a)])
    two = one + 0.034 * np.array([math.cos(a) * 0.94, -0.34 + 0.8 * math.sin(a), -0.25 - 0.45 * math.sin(a)])
    three = two + 0.027 * np.array(
        [math.cos(a) * 0.96, -0.08 + 0.95 * math.sin(a), -0.15 - 0.4 * math.sin(a)]
    )
    found.append([(start, 0.0145), (one, 0.0118), (two, 0.0108), (three, 0.0092)])
    return found


def flat_limb(p, a, b, above, across, thick, turn=(0.0, 0.0)):
    """A piece from a to b that is wider than it is thick, like a forearm. `above` is its flat side, `turn` how many
    degrees that side is turned at a and at b. `across` and `thick` say half of its size at both ends."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    long = float(np.linalg.norm(b - a)) or 1e-6
    way = (b - a) / long
    up = np.asarray(above, np.float32)
    up = up - way * float(up @ way)
    up = up / np.linalg.norm(up)
    side = np.cross(up, way)
    q = p - a
    along = q @ way
    t = np.clip(along / long, 0, 1)
    angle = np.radians(turn[0] + (turn[1] - turn[0]) * t)
    x, y = q @ side, q @ up
    x, y = np.cos(angle) * x + np.sin(angle) * y, np.cos(angle) * y - np.sin(angle) * x
    wide, high = (np.interp(t, np.linspace(0, 1, len(sizes)), sizes) for sizes in (across, thick))
    rest = (along - t * long) / ((wide + high) / 2)
    far = np.sqrt((x / wide) ** 2 + (y / high) ** 2 + rest**2)
    steep = np.sqrt((x / wide**2) ** 2 + (y / high**2) ** 2 + (rest / ((wide + high) / 2)) ** 2)
    return (far * (far - 1) / np.maximum(steep, 1e-6)).astype(np.float32)


def soft_line(places, values, many: int = 33) -> np.ndarray:
    """A round curve through a few numbers."""
    line = np.interp(np.linspace(0, 1, many), places, values)
    for _ in range(12):
        line[1:-1] = (line[:-2] + 2 * line[1:-1] + line[2:]) / 4
    return line


FOREARM = (
    soft_line((0, 0.2, 0.45, 0.72, 0.9, 1), (0.0395, 0.0435, 0.0405, 0.0335, 0.0298, 0.0290)),
    soft_line((0, 0.2, 0.45, 0.72, 0.9, 1), (0.0385, 0.0405, 0.0358, 0.0280, 0.0236, 0.0222)),
)
"""Half of how wide and half of how thick it is, from the elbow to the wrist."""


def forearm(p, elbow, turn: float):
    """From the elbow into the hand, seen from the hand: the wrist is at 0 0 0. The bend of the wrist is spread over
    a hand's width and the turn over the whole forearm, so there is no knob and nothing is pinched."""
    elbow = np.asarray(elbow, float)
    long = float(np.linalg.norm(elbow))
    out, up = elbow / long, np.array([0, 0, 1.0])
    begin, end, soft = out * 0.05, np.array([0.05, 0.0, 0.0005]), 1 - 0.05 / long
    part = np.linspace(0, 1, 33)
    sizes = [np.interp(part * soft, part, size) for size in FOREARM]
    d = flat_limb(p, elbow, begin, up, *sizes, (turn, turn * 0.12))
    last, steps = begin, 7
    for k in range(1, steps + 1):  # a round corner instead of a sharp one
        t = k / steps
        here = (1 - t) ** 2 * begin + t * t * end
        wide = [np.interp((k - 1 + m) / steps, (0, 0.5, 1), (sizes[0][-1], 0.0292, 0.0375)) for m in (0, 1)]
        high = [np.interp((k - 1 + m) / steps, (0, 0.5, 1), (sizes[1][-1], 0.0218, 0.0165)) for m in (0, 1)]
        twist = [turn * 0.12 * (1 - (k - 1 + m) / steps) for m in (0, 1)]
        d = np.minimum(d, flat_limb(p, last, here, up, wide, high, twist))
        last = here
    return d


def hand(p, pose, left: bool = False, elbow=(-LOWER, 0, 0), turn: float = 0.0):
    """One hand and the forearm behind it. Seen from above it is a left hand when `left`, so the thumb is on the other
    side. `elbow` is where the elbow is, seen from the hand."""
    if left:
        p, elbow, turn = p * np.array([1, -1, 1], np.float32), np.asarray(elbow) * (1, -1, 1), -turn
    palm = egg(p, (0.052, 0.002, 0.001), (0.05, 0.0425, 0.0155))
    d = melt(forearm(p, elbow, turn), palm, 0.016)
    d = melt(d, egg(p, (0.034, -0.02, -0.007), (0.03, 0.0185, 0.0145), turned(0, 0, -20)), 0.014)
    for name, joints in zip((*FINGERS, "thumb"), fingers(pose)):
        one = None
        for (a, ra), (b, rb) in zip(joints, joints[1:]):
            piece = limb(
                p, a, b, ra, rb
            )  # just as thick as the next one where they meet, so there are no beads
            one = piece if one is None else np.minimum(one, piece)
        d = melt(d, one, 0.012 if name == "thumb" else 0.0065)
    return d


# ---------------------------------------------------------------- joints


def within(joint: str, degrees: float) -> float:
    low, high = JOINTS[joint]
    return min(high, max(low, degrees))


def unit(way) -> np.ndarray:
    way = np.asarray(way, float)
    return way / max(1e-9, float(np.linalg.norm(way)))


def between(a, b) -> np.ndarray:
    """The shortest turn that takes one direction to the other."""
    a, b = unit(a), unit(b)
    axis, same = np.cross(a, b), float(a @ b)
    if same < -0.99999:  # right behind it, so over any side
        axis = unit(np.cross(a, (1, 0, 0) if abs(a[0]) < 0.9 else (0, 1, 0)))
        return 2 * np.outer(axis, axis) - np.eye(3)
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + k + k @ k / (1 + same)


def about(axis, degrees: float) -> np.ndarray:
    """Turns around one line."""
    x, y, z = unit(axis)
    a, k = math.radians(degrees), np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def part_way(a, b, u: float) -> np.ndarray:
    """A direction or a turn on its way to another one, always equally fast."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.ndim == 1:
        whole = between(a, b)
        size = np.linalg.norm(a) + (np.linalg.norm(b) - np.linalg.norm(a)) * u
        return part_turn(whole, u) @ unit(a) * size
    return part_turn(b @ a.T, u) @ a


def part_turn(whole: np.ndarray, u: float) -> np.ndarray:
    angle = math.degrees(math.acos(max(-1.0, min(1.0, (float(np.trace(whole)) - 1) / 2))))
    if angle < 1e-4:
        return np.eye(3)
    if angle > 179.9:
        values, vectors = np.linalg.eigh(whole + whole.T)
        return about(vectors[:, int(np.argmax(values))], angle * u)
    axis = np.array([whole[2, 1] - whole[1, 2], whole[0, 2] - whole[2, 0], whole[1, 0] - whole[0, 1]])
    return about(axis, angle * u)


def wrist_of(side: int, upper, fore, turn) -> dict[str, float]:
    """How a hand sits on its forearm, in degrees."""
    upper, fore = unit(upper), unit(fore)
    x, y, z = (float(fore @ turn[:, k]) for k in range(3))
    found = {
        "wrist up": -math.degrees(math.atan2(z, math.hypot(x, y))),
        "wrist side": -math.degrees(math.atan2(y, x)),
        "elbow": math.degrees(math.acos(max(-1.0, min(1.0, float(upper @ fore))))),
    }
    # When the arm is nearly straight, the whole arm turns and not only the forearm.
    hinge, above = np.cross(upper, fore), between(turn[:, 0], fore) @ turn[:, 2]
    if found["elbow"] < 20:
        return found | {"wrist turn": 0.0}
    out = -side * unit(hinge)
    return found | {
        "wrist turn": side * math.degrees(math.atan2(float(np.cross(out, above) @ fore), float(out @ above)))
    }


def folded(upper, fore) -> np.ndarray:
    """The forearm, but never closer to the upper arm than an elbow lets it."""
    most = JOINTS["elbow"][1]
    if math.degrees(math.acos(max(-1.0, min(1.0, float(unit(upper) @ unit(fore)))))) <= most:
        return fore
    return about(unit(np.cross(upper, fore)), most) @ unit(upper) * float(np.linalg.norm(fore))


def jointed(side: int, upper, fore, turn) -> np.ndarray:
    """The hand as far as the wrist lets it go."""
    fore = unit(fore)
    for _ in range(3):  # bending a hand back turns it a hair, so it takes more than one look
        now = wrist_of(side, upper, fore, turn)
        more = within("wrist turn", now["wrist turn"]) - now["wrist turn"]
        if abs(more) > 1e-6:
            turn = about(fore, side * more) @ turn
        up, aside = (math.radians(within(name, now[name])) for name in ("wrist up", "wrist side"))
        wanted = np.array([math.cos(up) * math.cos(aside), -math.cos(up) * math.sin(aside), -math.sin(up)])
        turn = between(turn @ wanted, fore) @ turn
    return turn


# ---------------------------------------------------------------- the body


def bend(start, end, a: float, b: float, toward) -> tuple[np.ndarray, np.ndarray]:
    """Where the elbow is when the hand is there, and where the hand really gets to."""
    start, end = np.asarray(start, float), np.asarray(end, float)
    way = end - start
    far = float(np.linalg.norm(way)) or 1e-6
    most = math.radians(JOINTS["elbow"][1])
    reach = max(min(far, (a + b) * 0.9995), math.sqrt(a * a + b * b + 2 * a * b * math.cos(most)))
    way = way / far
    end = start + way * reach
    along = (a * a - b * b + reach * reach) / (2 * reach)
    out = math.sqrt(max(0.0, a * a - along * along))
    pole = np.asarray(toward, float)
    pole = pole - way * float(pole @ way)
    size = float(np.linalg.norm(pole))
    pole = pole / size if size > 1e-6 else np.array([0, 0, -1.0])
    return start + way * along + pole * out, end


ARMS = {
    # where the wrist is, seen from the shoulder: out to the side, to the front, up. Where the elbow points. The
    # fingers, where the hand points, and where its back looks. The elbow moves until the wrist is at ease.
    "down": ((0.055, -0.035, -0.525), (0.4, 1.0, 0), "relaxed", None, (1, -0.25, 0)),
    "up": ((0.10, -0.03, 0.51), (1.0, -0.4, 0), "flat", None, (0.3, 1, 0)),
    "wave": ((0.24, -0.12, 0.33), (0.6, 0.2, -1), "flat", (0.1, 0, 1), (0, 1, 0)),
    "point": ((0.33, -0.39, 0.03), (0.6, 0, -1), "point", None, (0.12, 0, 1)),
    "hold": ((-0.055, -0.33, -0.205), (0.5, 0.35, -1), "grab", (-0.35, -1, 0.1), (0.9, 0, 0.6)),
    "hips": ((0.045, -0.02, -0.375), (1.0, 0.75, 0), "relaxed", (-0.6, -0.35, -0.75), (0.75, -0.3, -0.5)),
    "out": ((0.44, -0.14, -0.13), (0.1, 0.4, -1), "flat", (1, -0.4, 0.2), (-0.1, 0.2, -1)),
    "chin": ((-0.075, -0.205, 0.02), (0.5, -0.5, -1), "pinch", (-0.45, 0.1, 1), (0.5, -1, 0.2)),
    "head": ((-0.02, 0.0, 0.30), (1.0, 0.1, 0.2), "flat", (-0.8, 0.2, 0.55), (0.5, 0, 0.8)),
    "forward": ((-0.01, -0.50, -0.06), (0.5, 0.2, -1), "relaxed", None, (0.12, 0, 1)),
    "crossed": ((-0.235, -0.225, -0.225), (0.9, -0.1, -0.7), "relaxed", (-1, 0.1, 0.12), (0, -1, 0.15)),
    "phone": ((-0.028, -0.135, 0.08), (0.9, -0.5, -1), "grab", (-0.25, 0.25, 1), (1, -0.5, 0.2)),
    "type": ((-0.055, -0.305, -0.245), (0.45, 0.3, -1), "type", (-0.26, -1, 0), (0.0, 0, 1)),
}


# Where the keys are for somebody who sits at a desk: to the side, away from them, and up. 0.75 is the desk.
KEYS = (0.0, 0.5, 0.776)
SOLE = np.array([(0.0, -0.159, -0.083), (0.0, 0.07, -0.083), (0.03, -0.12, -0.083), (-0.03, -0.12, -0.083)])


class Body:
    """Somebody in one pose. Everything is in meters, the feet are at z 0 and the face looks toward minus y."""

    def __init__(self, doing: dict | None = None, slim: bool = False, hood: bool = False) -> None:
        doing = doing or {}
        self.slim, self.hood = (0.9 if slim else 1.0), hood
        body = doing.get("body") or "stands"
        self.sits = body == "sits"
        low = {"sits": -0.355, "kneels": -0.42, "walks": -0.035}.get(body, 0.0)
        self.hip = np.array([0, 0.0, 0.94 + low])
        # How far the upper body leans to the front and turns, and how far the head goes down and to the side.
        nod, aside = {
            "up": (-20, 0),
            "down": (22, 0),
            "left": (2, -38),
            "right": (2, 38),
            "back": (4, 66),
        }.get(doing.get("looks"), (4 if self.sits else 0, 0))
        lean, twist = doing.get("lean", 9 if self.sits else 0), 44 if doing.get("looks") == "back" else 0
        self.spine = np.array([lean, twist], float)
        self.look = np.array([nod, aside], float)
        self.keys = doing.get("keys") or KEYS
        self.hip[2] = doing.get("hip") or self.hip[2]
        self.legs = [
            self.leg(side, body, foot) for side, foot in zip((-1, 1), doing.get("feet") or (None, None))
        ]
        self.stand()
        # Their right hand is on the left of the picture when they look at us. The words mean the picture.
        self.arms = [
            self.arm(side, doing.get(word) or ["down"]) for side, word in ((-1, "left"), (1, "right"))
        ]

    def stand(self) -> None:
        """Everything that follows from the hip, the spine and the look."""
        self.up = turned(self.spine[0], 0, 0)
        self.look = np.array([within("neck up", self.look[0]), within("neck side", self.look[1])])
        self.neck = self.over((0, 0.012, 1.50))
        self.nod = self.up @ turned(0, 0, self.spine[1]) @ turned(self.look[0], 0, self.look[1])
        self.face = self.neck + self.nod @ np.array([0, -0.012, 0.142])

    def leg(self, side: int, body: str, step: tuple | None = None) -> tuple:
        """The hip, the knee, the ankle, and which way the foot is turned. A step is how far the foot is behind them,
        how high it is, and how far the toes point down."""
        hip = self.hip + np.array([side * 0.088, 0.0, -0.02])
        toes, out = 0.0, side * 7.0  # how far the toes point down and to the outside
        if body == "kneels":
            knee = hip + np.array([side * 0.03, -0.05, -0.42])
            ankle = knee + unit((0, 0.41, 0.075)) * 0.415
            return hip, knee, ankle, self.foot(knee, ankle, 38.0)
        if body == "sits":
            spot, pole = np.array([side * 0.115, -0.44 - 0.03 * side, 0]), (side * 0.15, -1, 1)
        elif body == "walks":
            spot, pole, out = np.array([side * 0.075, side * -0.24, 0]), (0, -1, 0), side * 3.0
            toes = 34.0 if side < 0 else -8.0
            if step:
                spot[1], toes = step[0], step[2]
        else:
            # Nearly straight. Bent any further, the knees hang over the shins when you look from above.
            spot, pole = np.array([side * 0.105, 0.03, 0]), (side * 0.1, -1, 0)
        turn = turned(0, 0, out) @ turned(toes, 0, 0)
        low = np.append(-(SOLE @ turn.T)[:, 2], 0.083)
        spot[2] = low.max() + 0.002  # the shoe stands on the floor
        if step and step[1] > 1e-4:  # in the air it goes over softly from the toes to the heel
            soft = step[1] * 0.45
            spot[2] += step[1] + soft * math.log(float(np.exp((low - low.max()) / soft).mean()) + 1)
        long = (0.44, 0.43) if body == "sits" else (0.423, 0.416)
        knee, ankle = bend(hip, spot, *long, pole)
        return hip, knee, ankle, self.footed(knee, ankle, turn)

    @staticmethod
    def foot(knee, ankle, down: float) -> np.ndarray:
        """A foot that sits on its shin like that."""
        shin = unit(ankle - knee)
        front = unit(np.cross(shin, (1, 0, 0)))
        a = math.radians(within("ankle", down))
        toward = front * math.cos(a) + shin * math.sin(a)
        side = unit(np.cross(toward, np.cross((1, 0, 0), toward)))
        side = side if side[0] > 0 else -side
        return np.stack([side, -toward, np.cross(side, -toward)], 1)

    def footed(self, knee, ankle, turn) -> np.ndarray:
        """The foot as far as the ankle lets it go."""
        now = ankle_of(knee, ankle, turn)
        more = within("ankle", now) - now
        return turn if abs(more) < 1e-6 else about(turn[:, 0], more) @ turn

    def over(self, spot) -> np.ndarray:
        """Something on the upper body, after it leaned forward and turned."""
        x, y, z = np.asarray(spot, float)
        a = math.radians(self.spine[1] * float(risen(z)))
        x, y = math.cos(a) * x - math.sin(a) * y, math.sin(a) * x + math.cos(a) * y
        return self.up @ np.array([x, y, z - 0.94]) + self.hip

    def shoulder(self, side: int) -> np.ndarray:
        return self.over((side * SHOULDER[0] * self.slim, *SHOULDER[1:]))

    def arm(self, side: int, pose: list) -> dict:
        name = pose[0]
        start = self.shoulder(side)
        (x, y, z), pole, how, way, above = ARMS.get(name, ARMS["down"])
        if name == "reach":
            end, how, way = np.array(pose[1:4], float), pose[4] if len(pose) > 4 else "relaxed", None
            pole, above = (0.7, 0.4, -1), (0.12, 0, 1)
        else:
            if name == "crossed" and side < 0:  # the arm behind the other one, its hand is tucked away
                (x, y, z), way = (-0.225, -0.165, -0.27), (-1, 0.12, 0.05)
            if name in ("down", "hips") and self.sits:  # the hands lie on the legs
                (x, y, z), pole, how = (-0.045, -0.315, -0.345), (0.7, 0.5, -0.3), "flat"
                way, above = (-0.15, -1, -0.12), (0.12, 0, 1)
            # What the arm does to the body moves with the body, what it does to the room doesn't.
            own = np.eye(3) if name in ("type", "forward", "point") else self.up @ turned(0, 0, self.spine[1])
            end = start + own @ np.array([side * x, y, z])
        flip = np.array([side, 1, 1])
        way = None if way is None else unit(flip * way)
        if name == "type" and self.sits:  # the fingers rest on the keys, wherever the shoulders are
            turn = facing(way, flip * above)
            tips = [(turn @ (finger[-1][0] * (1, side, 1)), finger[-1][1]) for finger in fingers(how)[:4]]
            far, low = np.mean([at[1] for at, _ in tips]), min(at[2] - r for at, r in tips)
            aside, away, high = self.keys
            end = np.array([aside + side * 0.118, -min(0.58, max(0.44, away)) - far, high - low])
        return self.settled(side, start, end, flip * pole, curled(how), way, flip * above) | {"name": name}

    def settled(self, side: int, start, end, pole, how, way, above) -> dict:
        """The hand comes first. The elbow goes around until the hand is at ease on the forearm, and only as far away
        from where it wants to be as it takes."""
        best = None
        line = unit(np.asarray(end, float) - start)
        for swing in range(-100, 101, 4) if way is not None else (0,):
            elbow, wrist = bend(start, end, UPPER, LOWER, about(line, swing) @ np.asarray(pole, float))
            upper, fore = elbow - start, wrist - elbow
            turn = facing(fore if way is None else way, above)
            now = wrist_of(side, upper, fore, turn)
            cost = (swing / 75) ** 2 + 3 * self.inside(elbow, wrist, side)
            # What the hand wants is only a wish. The rule for the joints comes after it.
            for joint, calm, worth in (("wrist up", 9, 12), ("wrist side", 6, 9), ("wrist turn", 70, 25)):
                cost += (max(0.0, abs(now[joint]) - calm) / worth) ** 2
            if best is None or cost < best[0]:
                best = (cost, elbow, wrist, turn)
        _, elbow, wrist, turn = best
        turn = jointed(side, elbow - start, wrist - elbow, turn)
        return {"side": side, "start": start, "elbow": elbow, "wrist": wrist, "how": how, "turn": turn}

    def inside(self, elbow, wrist, side: int) -> float:
        """How deep an arm is inside of the upper body."""
        spots = np.array([elbow, elbow * 0.7 + wrist * 0.3, elbow * 0.35 + wrist * 0.65])
        x, y, z = self.straight(spots).T
        near = np.hypot(x / (0.165 * self.slim), y / 0.115)
        return float(np.sum(np.where((z > 0.9) & (z < 1.45), np.maximum(0, 1.28 - near), 0)))

    @property
    def joints(self) -> list[tuple[str, float]]:
        """Every joint and how far it is bent."""
        found = [("neck up", self.look[0]), ("neck side", self.look[1])]
        for hip, knee, ankle, foot in self.legs:
            bent = float(unit(knee - hip) @ unit(ankle - knee))
            found += [("knee", math.degrees(math.acos(max(-1.0, min(1.0, bent)))))]
            found += [("ankle", ankle_of(knee, ankle, foot))]
        for arm in self.arms:
            ways = arm["elbow"] - arm["start"], arm["wrist"] - arm["elbow"]
            found += list(wrist_of(arm["side"], *ways, arm["turn"]).items())
        return found

    def toward(self, other: Body, u: float) -> Body:
        """Part of the way to another pose. Every joint turns there, so nothing gets longer or shorter."""
        made = object.__new__(Body)
        made.slim, made.hood, made.sits = self.slim, self.hood, other.sits if u > 0.5 else self.sits
        for key in ("hip", "spine", "look"):
            setattr(made, key, getattr(self, key) + (getattr(other, key) - getattr(self, key)) * u)
        made.stand()
        made.legs, made.arms = [], []
        for (hip, knee, ankle, foot), (hip2, knee2, ankle2, foot2) in zip(self.legs, other.legs):
            begin = hip + (hip2 - hip) * u
            middle = begin + part_way(knee - hip, knee2 - hip2, u)
            end = middle + part_way(ankle - knee, ankle2 - knee2, u)
            made.legs.append((begin, middle, end, made.footed(middle, end, part_way(foot, foot2, u))))
        for one, two in zip(self.arms, other.arms):
            start, side = made.shoulder(one["side"]), one["side"]
            upper, upper2 = one["elbow"] - one["start"], two["elbow"] - two["start"]
            elbow = start + part_way(upper, upper2, u)
            fore = part_way(one["wrist"] - one["elbow"], two["wrist"] - two["elbow"], u)
            wrist = elbow + folded(elbow - start, fore)
            turn = jointed(side, elbow - start, wrist - elbow, part_way(one["turn"], two["turn"], u))
            how = one["how"] + (two["how"] - one["how"]) * u
            made.arms.append(
                {"side": side, "start": start, "elbow": elbow, "wrist": wrist, "how": how, "turn": turn}
                | {"name": two["name"]}
            )
        return made

    # ------------------------------------------------------------ what it looks like

    def torso(self, p):
        q = self.straight(p)
        q = q / np.array([self.slim, 1, 1], np.float32)
        side = q.copy()
        side[:, 0] = np.abs(side[:, 0])
        d = egg(p, self.hip + np.array([0, 0.012, 0.012]), (0.158, 0.112, 0.115))
        d = melt(d, egg(q, (0, -0.002, 1.09), (0.142, 0.103, 0.15)), 0.09)
        d = melt(d, egg(q, (0, 0.006, 1.29), (0.163, 0.112, 0.185)), 0.09)
        d = melt(d, egg(side, (0.072, -0.062, 1.335), (0.082, 0.04, 0.074)), 0.06)  # chest
        d = melt(d, egg(side, (0.085, 0.062, 1.35), (0.085, 0.055, 0.115)), 0.06)  # back
        d = melt(d, limb(side, (0.02, 0.03, 1.525), (0.155, 0.018, 1.452), 0.044, 0.047), 0.05)
        d = melt(d, limb(q, (0, 0.022, 1.46), (0, 0.010, 1.54), 0.06, 0.053), 0.045)
        return d

    def flesh(self, p):
        """The body without the arms, but with the shoulders inside of the sleeves. What the collar leaves open
        belongs to the head, it has the same skin."""
        d = np.maximum(self.torso(p), -(self.open_part(p) - 0.004))
        for arm in self.arms:
            start, elbow = arm["start"], arm["elbow"]
            d = melt(d, egg(p, start + (elbow - start) * 0.08, (0.066, 0.062, 0.068)), 0.045)
            d = melt(d, limb(p, start, start + (elbow - start) * 0.3, 0.052, 0.047), 0.03)
        both = None
        for hip, knee, ankle, _ in self.legs:
            leg = melt(limb(p, hip, knee, 0.088, 0.058), egg(p, knee, (0.055, 0.056, 0.057)), 0.03)
            leg = melt(leg, limb(p, knee, ankle, 0.053, 0.04), 0.025)
            shin = ankle - knee
            back = unit(np.cross((1, 0, 0), shin)) * 0.014  # the calf
            leg = melt(leg, limb(p, knee + shin * 0.2 + back, knee + shin * 0.45 + back, 0.049, 0.046), 0.04)
            both = leg if both is None else melt(both, leg, 0.012)
        return melt(d, both, 0.035)

    def straight(self, p):
        """The same spots, seen from a body that stands upright."""
        base = np.array([0, 0, 0.94], np.float32)
        q = (p - self.hip.astype(np.float32)) @ self.up.astype(np.float32) + base
        if abs(self.spine[1]) > 1e-3:
            a = -np.radians(self.spine[1] * risen(q[:, 2]))
            x, y = np.cos(a) * q[:, 0] - np.sin(a) * q[:, 1], np.sin(a) * q[:, 0] + np.cos(a) * q[:, 1]
            q = np.stack([x, y, q[:, 2]], 1).astype(np.float32)
        return q

    def shirt(self, p):
        """A T-shirt that lies close. Its hem, its collar and the ends of its sleeves are what you see of it."""
        q = self.straight(p)
        neck = np.where(q[:, 2] > 1.38, self.around_neck(q) - COLLAR, 1.0)
        # Close to the neck it gets thin and lies on the skin, with a knitted rim.
        thin = np.clip(1 - neck / 0.045, 0, 1)
        rim = np.clip(1 - np.abs(neck - 0.009) / 0.0105, 0, 1)
        d = self.torso(p) - (THICK - 0.0045 * thin * thin + 0.0022 * np.sqrt(rim))
        for arm in self.arms:
            start, way = arm["start"], arm["elbow"] - arm["start"]
            along = (p - start.astype(np.float32)) @ unit(way).astype(np.float32)
            one = melt(
                egg(p, start + way * 0.08, (0.066, 0.062, 0.068)),
                limb(p, start, arm["elbow"], 0.052, 0.0405),
                0.03,
            )
            d = melt(d, meet(one - THICK, along - 0.165, 0.005), 0.045)
        return meet(d, np.maximum(0.965 - q[:, 2], -neck), 0.005)

    @staticmethod
    def around_neck(q):
        """How far away from the middle of the neck, a little less in front, where a collar lies lower."""
        y = q[:, 1] - 0.013
        return np.hypot(q[:, 0], np.where(y < 0, y * 0.9, y))

    def open_part(self, p):
        """The place under the neck that no shirt lies on."""
        q = self.straight(p)
        return np.maximum(self.around_neck(q) - COLLAR - 0.022, 1.385 - q[:, 2])

    def shoes(self, p):
        d = None
        for _, knee, ankle, foot in self.legs:
            q = (p - ankle.astype(np.float32)) @ foot.astype(np.float32)
            heel, toe = np.array([0.0, 0.03, -0.045]), np.array([0.0, -0.125, -0.045])
            one = melt(limb(q, heel, toe, 0.040, 0.034), egg(q, toe * 0.4, (0.043, 0.07, 0.04)), 0.03)
            one = np.maximum(one, -0.083 - q[:, 2])
            one = melt(one, limb(p, ankle + (knee - ankle) * 0.06, ankle, 0.041, 0.043), 0.03)
            d = one if d is None else np.minimum(d, one)
        return d

    def reach_of(self, arm: dict) -> tuple[np.ndarray, np.ndarray, float]:
        """The elbow and the shoulder seen from the hand, and how far the forearm turns between the two."""
        elbow, start = (arm["turn"].T @ (arm[key] - arm["wrist"]) for key in ("elbow", "start"))
        hinge = np.cross(elbow - start, -elbow)
        if np.linalg.norm(hinge) < 0.02 * UPPER:
            return elbow, start, 0.0
        return elbow, start, max(-70.0, min(70.0, flat_side(elbow, hinge)))

    def whole_arm(self, p, arm: dict):
        """From inside the sleeve to the tips of the fingers, all in one piece, seen from the hand."""
        elbow, start, turn = self.reach_of(arm)
        d = hand(p, arm["how"], arm["side"] < 0, elbow, turn)
        return melt(d, limb(p, start + (elbow - start) * 0.25, elbow, 0.0485, 0.0400), 0.016)

    def arm_mesh(self, arm: dict, fine: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
        elbow, start, _ = self.reach_of(arm)
        spots = np.array([elbow, start + (elbow - start) * 0.25])
        low = np.minimum((-0.075, -0.085, -0.13), spots.min(0) - 0.06)
        high = np.maximum((0.215, 0.085, 0.045), spots.max(0) + 0.06)
        points, faces = skin(lambda p: self.whole_arm(p, arm), low, high, 0.0031 * fine)
        return (points @ arm["turn"].T + arm["wrist"]).astype(np.float32), faces

    @staticmethod
    def follow(points, before: dict, now: dict) -> np.ndarray:
        """The skin of an arm after a small movement. Every spot goes with the bones next to it, so from one picture to
        the next the skin is the same one."""
        points, flip = np.asarray(points, float), np.array([1, before["side"], 1])
        inner = (points - before["wrist"]) @ before["turn"]
        gone, moved = inner.copy(), np.full(len(inner), 1e9)
        for old, new in zip(fingers(before["how"]), fingers(now["how"])):
            old, new = ([at * flip for at, _ in joints] for joints in (old, new))
            far, spot = np.full(len(inner), 1e9), inner.copy()
            for a, b, c, d in zip(old, old[1:], new, new[1:]):
                way = b - a
                t = (inner - a) @ way / float(way @ way)
                near = np.linalg.norm(inner - a - np.clip(t, 0, 1)[:, None] * way, axis=1)
                far = np.minimum(far, near)
                part = soften((t * np.linalg.norm(way) + 0.007) / 0.014)[:, None]
                spot += part * (c + (inner - a) @ between(way, d - c).T - spot)
            mine, part = far < moved, 1 - soften((far - 0.011) / 0.012)[:, None]
            gone[mine], moved = (inner + part * (spot - inner))[mine], np.where(mine, far, moved)
        hand = gone @ now["turn"].T + now["wrist"]
        turn = between(before["wrist"] - before["elbow"], now["wrist"] - now["elbow"])
        fore = (points - before["wrist"]) @ turn.T + now["wrist"]
        turn = between(before["elbow"] - before["start"], now["elbow"] - now["start"])
        upper = (points - before["start"]) @ turn.T + now["start"]
        long = unit(before["wrist"] - before["elbow"])
        part = soften(((points - before["wrist"]) @ long + 0.06) / 0.085)[:, None]
        arm = fore + part * (hand - fore)
        part = soften(((points - before["elbow"]) @ unit(before["elbow"] - before["start"]) + 0.075) / 0.1)[
            :, None
        ]
        along = soften(((points - before["elbow"]) @ long + 0.05) / 0.1)[:, None]
        return (upper + np.maximum(part, along) * (arm - upper)).astype(np.float32)

    @staticmethod
    def palm(arm: dict) -> np.ndarray:
        """The middle of the hand."""
        return arm["wrist"] + arm["turn"] @ np.array([0.075, 0, -0.012])

    def meshes(self, hair: str = "short", fine: float = 1.0) -> list[tuple[str, np.ndarray, np.ndarray]]:
        """Every piece with its corners and its faces."""
        spots = [self.hip, self.neck, self.over((0, 0, 1.3))]
        spots += [
            arm["start"] + (arm["elbow"] - arm["start"]) * part for arm in self.arms for part in (0, 0.3)
        ]
        spots += [spot for leg in self.legs for spot in leg[:3]]
        low, high = np.min(spots, 0) - 0.17, np.max(spots, 0) + 0.17
        low[2] = max(low[2], min(leg[2][2] for leg in self.legs) - 0.1)

        found = [("body", *skin(self.flesh, low, high, 0.0105 * fine))]
        spots = [self.hip, self.neck, *(arm["start"] for arm in self.arms)]
        spots += [arm["start"] + (arm["elbow"] - arm["start"]) * 0.65 for arm in self.arms]
        found.append(("shirt", *skin(self.shirt, np.min(spots, 0) - (0.1, 0.16, 0.08),
                                     np.max(spots, 0) + (0.1, 0.16, 0.06), 0.005 * fine)))  # fmt: skip
        feet = np.array([leg[2] for leg in self.legs])
        found.append(("shoes", *skin(self.shoes, feet.min(0) - (0.09, 0.2, 0.2), feet.max(0) + (0.09, 0.2, 0.12),
                                     0.008 * fine)))  # fmt: skip
        found += self.heads(hair, fine)
        for arm in self.arms:
            found.append(("right hand" if arm["side"] < 0 else "left hand", *self.arm_mesh(arm, fine)))
        return found

    def heads(self, hair: str = "short", fine: float = 1.0) -> list[tuple[str, np.ndarray, np.ndarray]]:
        found = []
        on_top = HAIR.get("hood" if self.hood else hair, HAIR["short"])
        for name, how, step in (("skull", self.top, 0.0033), ("hair", on_top, 0.0038)):
            if how is None:
                continue
            points, faces = skin(how, (-0.15, -0.16, -0.29), (0.15, 0.19, 0.17), step * fine)
            found.append((name, (points @ self.nod.T + self.face).astype(np.float32), faces))
        return found

    def top(self, p):
        """The head, the neck, and the skin inside of the collar. The neck stays where the body is, and only its upper
        end goes with the head."""
        there = p @ self.nod.T.astype(np.float32) + self.face.astype(np.float32)
        low, middle = (
            self.nod.T @ (self.over(spot) - self.face) for spot in ((0, 0.016, 1.46), (0, 0.008, 1.54))
        )
        neck = limb(p, (0, 0.02, -0.05), middle, 0.0525, 0.054)
        neck = melt(neck, limb(p, middle, low, 0.054, 0.06), 0.02)
        chest = np.maximum(self.torso(there), self.open_part(there))
        return melt(melt(head(p), neck, 0.03), chest, 0.012)


def soften(x):
    """From 0 to 1 without a jump, not even in how fast it gets faster."""
    x = np.clip(x, 0, 1)
    return x * x * x * (x * (6 * x - 15) + 10)


def risen(z):
    """How much of a turn of the shoulders is there at this height. Nothing at the hip, all of it at the chest."""
    return soften((np.asarray(z) - 0.98) / 0.34)


def ankle_of(knee, ankle, foot) -> float:
    """How far the toes point down, seen from the shin. Zero is a foot at a right angle."""
    toward, shin = -np.asarray(foot)[:, 1], unit(np.asarray(ankle) - knee)
    return math.degrees(math.asin(max(-1.0, min(1.0, float(toward @ shin)))))


def facing(way, above) -> np.ndarray:
    """A hand that points there, with its back to `above`."""
    along, above = unit(way), np.asarray(above, float)
    if abs(float(unit(above) @ along)) > 0.97:
        above = np.array([0.3, 1.0, 0.2])
    above = unit(above - along * float(above @ along))
    return np.stack([along, np.cross(above, along), above], 1)


def flat_side(elbow, hinge) -> float:
    """Near the elbow the flat side of a forearm lies along its hinge. How many degrees away from the hand that is."""
    way = unit(-np.asarray(elbow))
    up = unit(np.array([0, 0, 1.0]) - way * way[2])
    side = np.cross(up, way)
    hinge = unit(hinge)
    degrees = math.degrees(math.atan2(float(hinge @ side), float(hinge @ up)))
    return (degrees + 90) % 180 - 90
