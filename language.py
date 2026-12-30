"""The small language a storyboard is drawn in. One line of plain words is one thing in the picture.

    ball 0.3 0.2 0.2 at 0 0 1 color #F2B705 shiny
    keeper at 1 0 0 turn 20 face scared right up

Standard library only, so it runs inside Blender, on the NoFlop server and on anybody's computer. It only reads words
and numbers. Nothing in here can start a program, open a file or go online.
"""

from __future__ import annotations

import math
import re

SHAPES = {"box": 3, "ball": 1, "tube": 2, "cone": 3, "ring": 2, "spin": 0, "slab": 1, "rope": 1, "text": 1}
"""Every shape and how many numbers it needs at least."""
FINISHES = ("matte", "shiny", "metal", "glass", "soft", "glow", "wood", "paper", "cloth")
FACES = ("neutral", "happy", "sad", "angry", "scared", "surprised", "smug", "sleepy", "talking")
ARMS = ("down", "up", "wave", "point", "hold", "hips", "out", "chin", "head", "forward", "reach")
HAIR = ("none", "short", "long", "bun", "curly", "spiky", "cap", "hat", "beanie", "helmet")
CLOTHES = ("apron", "tie", "coat", "dress", "vest", "cape", "badge")
LIGHTS = ("day", "warm", "studio", "sunset", "night", "cold", "alarm", "spot")
SIZES = ("macro", "close", "medium", "wide", "far")
SIDES = ("front", "left", "right", "behind", "above", "below", "top")
MOST = {"things": 40, "parts": 90, "places": 12, "put": 28, "moves": 14, "shots": 80}
FAR = 200.0
NUMBER = re.compile(r"[-+]?(\d+(\.\d*)?|\.\d+)")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
NAME = re.compile(r"[a-z][a-z0-9_-]{0,30}(#\d{1,2})?")
WORD = re.compile(r'"((?:[^"\\]|\\.){0,60})"|(\S+)')


class Unclear(ValueError):
    """What is wrong with a line, in words that help whoever wrote it."""


class Words:
    """Walks through one line."""

    def __init__(self, line: str) -> None:
        if not isinstance(line, str) or len(line) > 900:
            raise Unclear("a line is too long")
        self.all = [(m.group(1), m.group(2)) for m in WORD.finditer(line)]
        self.at = 0

    def more(self) -> bool:
        return self.at < len(self.all)

    def word(self) -> str:
        quoted, plain = self.all[self.at]
        self.at += 1
        return plain.lower() if plain is not None else ""

    def peek(self) -> str:
        return (self.all[self.at][1] or "").lower() if self.more() else ""

    def said(self) -> str:
        if not self.more() or self.all[self.at][0] is None:
            raise Unclear('words to show need quotes, like text "99 cents" 0.3')
        quoted = self.all[self.at][0].replace('\\"', '"').replace("\\n", "\n")
        self.at += 1
        return "".join(c for c in quoted if c == "\n" or c.isprintable())[:60]

    def numbers(self, least: int = 0, most: int = 3) -> list[float]:
        found = []
        while len(found) < most and self.more() and NUMBER.fullmatch(self.peek()):
            found.append(max(-FAR, min(FAR, float(self.word()))))
        if len(found) < least:
            raise Unclear(f"{least} numbers are needed after {self.before()}")
        return found

    def before(self) -> str:
        return self.all[self.at - 1][1] or "it" if self.at else "the first word"

    def points(self, each: int) -> list[tuple[float, ...]]:
        found = []
        while self.more() and self.peek().count(",") == each - 1 and len(found) < 80:
            parts = self.peek().split(",")
            if not all(NUMBER.fullmatch(part) for part in parts):
                break
            found.append(tuple(max(-FAR, min(FAR, float(part))) for part in parts))
            self.at += 1
        return found

    def color(self) -> str:
        if not COLOR.fullmatch(self.peek()) and not re.fullmatch(r"\$[1-6]", self.peek()):
            raise Unclear(f"a color like #F2B705 is needed after {self.before()}")
        return self.word()


def place_of(words: Words, key: str, found: dict) -> bool:
    """What every line can say: where, how it is turned, how big."""
    if key == "at":
        found["at"] = (words.numbers(1) + [0.0, 0.0])[:3]
    elif key == "turn":
        numbers = words.numbers(1)
        found["turn"] = [0.0, 0.0, numbers[0]] if len(numbers) == 1 else (numbers + [0.0])[:3]
    elif key == "size":
        numbers = [min(60.0, max(0.01, abs(n))) for n in words.numbers(1)]
        found["size"] = numbers * 3 if len(numbers) == 1 else (numbers + [1.0])[:3]
    else:
        return False
    return True


def part(line: str) -> dict:
    """One shape, one figure, one hand or something from the library."""
    words = Words(line)
    kind = words.peek()
    if kind == "person":
        return person(words)
    if kind == "hand":
        return hand(words)
    if kind in ("room", "ground", "water"):
        return around_it(words)
    if kind not in SHAPES:
        return put(line)
    words.word()
    found = {"kind": kind, "at": [0.0, 0.0, 0.0], "turn": [0.0, 0.0, 0.0], "size": [1.0, 1.0, 1.0]}
    if kind == "text":
        found["say"] = words.said()
    found["numbers"] = words.numbers(SHAPES[kind], 3)
    if any(n <= 0 for n in found["numbers"]) and kind not in ("cone",):
        raise Unclear(f"the sizes of a {kind} have to be above zero")
    found["points"] = words.points(3 if kind == "rope" else 2)
    if kind in ("spin", "slab", "rope") and len(found["points"]) < 2:
        raise Unclear(f"a {kind} needs points like 0.1,0 0.2,0.5" + (",0.1" if kind == "rope" else ""))
    if kind == "slab" and len(found["points"]) < 3:
        raise Unclear("a slab needs at least three points")
    while words.more():
        key = words.word()
        if place_of(words, key, found):
            continue
        if key == "color":
            found["color"] = words.color()
        elif key in FINISHES:
            found["finish"] = key
        elif key == "round":
            found["round"] = max(0.0, words.numbers(1, 1)[0])
        elif key == "wrap":
            found["wrap"] = max(0.02, words.numbers(1, 1)[0])
        elif key == "smooth":
            found["smooth"] = True
        elif key == "mirror":
            found["mirror"] = True
        elif key == "repeat":
            count, x, y, z = (words.numbers(2, 4) + [0.0, 0.0])[:4]
            found["repeat"] = [int(min(40, max(1, count))), x, y, z]
        elif key == "around":
            found["around"] = int(min(40, max(1, words.numbers(1, 1)[0])))
        elif COLOR.fullmatch(key):
            found["color"] = key
        else:
            raise Unclear(f"{kind} doesn't know the word {key[:30]}")
    return found


def around_it(words: Words) -> dict:
    """The place itself. A room has a wall behind and a floor, ground goes on to the horizon, water shines."""
    kind = words.word()
    found = {
        "kind": kind,
        "color": "#7CC38A" if kind == "ground" else "#4AA3D8",
        "wall": "#EBD9B8",
        "floor": "#B5713A",
    }
    found |= {"lower": None, "deep": 2.4, "tiles": False, "finish": "wood" if kind == "room" else "matte"}
    while words.more():
        key = words.word()
        if key in ("wall", "floor", "lower", "color"):
            found[key] = words.color()
        elif key == "deep":
            found["deep"] = min(30.0, max(0.8, words.numbers(1, 1)[0]))
        elif key == "tiles":
            found["tiles"] = True
        elif key in FINISHES:
            found["finish"] = key
        elif COLOR.fullmatch(key):
            found["color"] = key
        else:
            raise Unclear(f"{kind} doesn't know the word {key[:30]}")
    return found


def person(words: Words) -> dict:
    words.word()
    found = {
        "kind": "person",
        "skin": "#D9A073",
        "hair": "short",
        "hair_color": "#3B2416",
        "shirt": "#D9482B",
    }
    found |= {
        "pants": "#2B3550",
        "shoes": "#2A211C",
        "extras": {},
        "at": [0.0] * 3,
        "turn": [0.0] * 3,
        "size": [1.0] * 3,
    }
    shirt = False
    while words.more():
        key = words.word()
        if place_of(words, key, found):
            continue
        if key in ("skin", "shirt", "pants", "shoes"):
            found[key] = words.color()
            shirt = shirt or key == "shirt"
        elif key == "hair":
            if words.peek() in HAIR:
                found["hair"] = words.word()
            if COLOR.fullmatch(words.peek()):
                found["hair_color"] = words.word()
        elif key in ("beard", "mustache", *CLOTHES):
            found["extras"][key] = words.word() if COLOR.fullmatch(words.peek()) else None
        elif key in ("glasses", "sunglasses", "crown"):
            found["extras"][key] = None
        else:
            raise Unclear(f"person doesn't know the word {key[:30]}")
    if not shirt and ("coat" in found["extras"] or "tie" in found["extras"]):
        found["shirt"] = "#F7F4EA"
    return found


def hand(words: Words) -> dict:
    """The viewer's own hand, coming in from an edge."""
    words.word()
    found = {"kind": "hand", "from": "right", "pose": "grab", "skin": "#D9A073", "sleeve": "#D9482B"}
    found |= {"at": [0.0] * 3, "turn": [0.0] * 3, "size": [1.0] * 3}
    while words.more():
        key = words.word()
        if place_of(words, key, found):
            continue
        if key in ("skin", "sleeve"):
            found[key] = words.color()
        elif key in ("left", "right", "below", "above"):
            found["from"] = key
        elif key in ("grab", "point", "open", "pinch", "fist"):
            found["pose"] = key
        elif key != "from":
            raise Unclear(f"hand doesn't know the word {key[:30]}")
    return found


def put(line: str) -> dict:
    """Something that was built before, standing somewhere."""
    words = Words(line)
    if words.peek() == "hand":
        return hand(words)
    name = words.word()
    if not NAME.fullmatch(name):
        raise Unclear(f"{name[:30] or 'an empty line'} is no name")
    found = {"kind": "thing", "id": name, "name": name.partition("#")[0], "at": [0.0] * 3, "turn": [0.0] * 3}
    found |= {"size": [1.0] * 3, "paint": []}
    while words.more():
        key = words.word()
        if place_of(words, key, found):
            continue
        if key == "paint":
            while COLOR.fullmatch(words.peek()) or re.fullmatch(r"\$[1-6]", words.peek()):
                found["paint"].append(words.word())
        elif key == "says":
            found["says"] = words.said()
        elif key == "face":
            if words.peek() not in FACES:
                raise Unclear("a face is one of " + ", ".join(FACES))
            found["face"] = words.word()
        elif key in ("left", "right"):
            if words.peek() not in ARMS:
                raise Unclear("an arm is one of " + ", ".join(ARMS))
            pose = words.word()
            found[key] = [pose, *words.numbers(3)] if pose == "reach" else [pose]
        elif key == "looks":
            if words.peek() not in ("left", "right", "up", "down", "back"):
                raise Unclear("somebody looks left, right, up, down or back")
            found["looks"] = words.word()
        elif key in ("sits", "lies", "walks", "kneels"):
            found["body"] = key
        elif key == "repeat":
            count, x, y, z = (words.numbers(2, 4) + [0.0, 0.0])[:4]
            found["repeat"] = [int(min(40, max(1, count))), x, y, z]
        elif key == "around":
            found["around"] = int(min(40, max(1, words.numbers(1, 1)[0])))
        elif key == "mirror":
            found["mirror"] = True
        elif key == "in":  # held by somebody, and from then on it goes where the hand goes
            who = words.word() if words.more() else ""
            if not NAME.fullmatch(who):
                raise Unclear("in needs the name of the person who holds it")
            found["in"] = [who, words.word() if words.peek() in ("left", "right") else "right"]
        else:
            raise Unclear(f"{name} doesn't know the word {key[:30]}")
    return found


def camera(line: str) -> dict:
    """on bee flower close from left above"""
    words = Words(line or "")
    found = {"on": [], "size": "medium", "from": [], "tilt": 0.0}
    while words.more():
        key = words.word()
        if key in SIZES:
            found["size"] = key
        elif key in ("from", "on", "and", "shot"):
            continue
        elif key in SIDES:
            found["from"].append(key)
        elif key == "low":
            found["from"].append("below")
        elif key == "high":
            found["from"].append("above")
        elif key == "tilt":
            found["tilt"] = max(-25.0, min(25.0, words.numbers(1, 1)[0]))
        elif NAME.fullmatch(key):
            found["on"].append(key)
        else:
            raise Unclear(f"the camera doesn't know the word {key[:30]}")
    return found


MOVES = {
    "drops": "in", "pops": "in", "enters": "side", "leaves": "side", "moves": "by", "grows": "to", "shrinks": "to",
    "spins": "", "tips": "side", "shakes": "", "hops": "", "sways": "", "floats": "", "talks": "", "waves": "",
    "nods": "", "pushes": "in", "pulls": "out", "pans": "side", "rises": "", "appears": "", "vanishes": "",
}  # fmt: skip
DEFAULTS = {"drops": (0.0, 0.22), "pops": (0.0, 0.18), "enters": (0.0, 0.35), "leaves": (0.65, 1.0)}
DEFAULTS |= {"appears": (0.0, 0.05), "vanishes": (0.95, 1.0), "tips": (0.4, 0.7)}


def move(line: str) -> dict:
    """bee enters left from 0 to 0.4"""
    words = Words(line)
    name = words.word()
    if not NAME.fullmatch(name) or words.peek() not in (*MOVES, "then"):
        raise Unclear("a move is a name and one of " + ", ".join(MOVES))
    verb = words.word()
    if verb == "then":
        return after(name, words)
    start, end = DEFAULTS.get(verb, (0.0, 1.0))
    found = {"id": name, "do": verb, "side": "left", "numbers": [], "from": start, "to": end}
    while words.more():
        key = words.word()
        if key in ("left", "right", "up", "down"):
            found["side"] = key
        elif key in ("by", "to") and not found["numbers"] and found.get("begun") is None:
            found["numbers"] = words.numbers(1)
        elif key == "from":
            found["begun"] = True
            found["from"] = min(1.0, max(0.0, words.numbers(1, 1)[0]))
        elif key == "to":
            found["to"] = min(1.0, max(0.0, words.numbers(1, 1)[0]))
        elif key in ("in", "out", "over", "slowly", "fast"):
            if key in ("slowly", "fast"):
                found["speed"] = key
        elif NUMBER.fullmatch(key):
            found["numbers"].append(max(-FAR, min(FAR, float(key))))
        else:
            raise Unclear(f"{verb} doesn't know the word {key[:30]}")
    found.pop("begun", None)
    if found["to"] <= found["from"]:
        found["to"] = min(1.0, found["from"] + 0.25)
        found["from"] = min(found["from"], found["to"] - 0.05)
    return found


def after(name: str, words: Words) -> dict:
    """keeper then face scared right up from 0.5: from that moment on it looks different"""
    rest = [f'"{said}"' if said is not None else plain for said, plain in words.all[words.at :]]
    start = 0.5
    if len(rest) >= 4 and rest[-4] == "from" and rest[-2] == "to":  # it stays like that, so there is no end
        rest = rest[:-2]
    if len(rest) >= 2 and rest[-2] in ("from", "at") and NUMBER.fullmatch(rest[-1]):
        start, rest = min(0.95, max(0.05, float(rest[-1]))), rest[:-2]
    if not rest:
        raise Unclear("then needs what changes, like then face scared from 0.5")
    return {
        "id": name,
        "do": "then",
        "from": start,
        "to": 1.0,
        "words": " ".join(rest),
        "side": "left",
        "numbers": [],
    }


def changed(thing: dict, words: str) -> dict:
    """The same thing with a few words changed. Its place stays what it was unless the words say otherwise."""
    new, now = put(f"{thing['name']} {words}"), dict(thing)
    for key, value in new.items():
        if key in ("face", "left", "right", "looks", "body", "says", "in") or (
            key in ("at", "turn", "size", "paint") and f"{key} " in words
        ):
            now[key] = value
    return now


def readable(lines, read, most: int, where: str, wrong: list[str]) -> list[dict]:
    """Everything that can be read. A line that can't is left out and noted, the rest still makes a picture."""
    found = []
    for line in list(lines or [])[:most]:
        try:
            found.append(read(line))
        except Unclear as problem:
            wrong.append(f"{where}: {problem} ({str(line)[:80]})")
    return found


def understand(scene: dict, library: dict | None = None) -> tuple[dict, list[str]]:
    """The whole file, line by line. Also says what it couldn't read."""
    wrong: list[str] = []
    library = library or {}
    things, places, shots = {}, {}, []
    for name, own in library.items():
        things[name] = {
            "paint": own.get("paint", []),
            "parts": readable(own["parts"], part, 200, name, wrong),
        }
    for one in list(scene.get("things") or [])[: MOST["things"]]:
        name = str(one.get("name", "")).lower().strip()
        if not NAME.fullmatch(name) or name in SHAPES or name in ("person", "hand", "camera"):
            wrong.append(f"{name[:30]} can't be the name of a thing")
            continue
        things[name] = {"paint": [], "parts": readable(one.get("parts"), part, MOST["parts"], name, wrong)}
    for one in list(scene.get("places") or [])[: MOST["places"]]:
        name = str(one.get("name", "")).lower().strip()
        sky = str(one.get("sky") or "")
        places[name] = {
            "light": one.get("light") if one.get("light") in LIGHTS else "day",
            "sky": sky if COLOR.fullmatch(sky) else "#CFE4EE",
            "parts": readable(one.get("parts"), part, MOST["parts"], name, wrong),
        }
    for one in list(scene.get("shots") or [])[: MOST["shots"]]:
        where = f"shot {one.get('number')}"
        standing, seen = [], {}
        for thing in readable(one.get("put"), put, MOST["put"], where, wrong):
            if thing["kind"] == "thing" and thing["name"] not in things:
                wrong.append(f"{where}: nobody built {thing['name']}")
                continue
            base = thing.get("id") or "hand"
            seen[base] = seen.get(base, 0) + 1
            thing["id"] = base if seen[base] == 1 else f"{base.partition('#')[0]}#{seen[base]}"
            standing.append(thing)
        names = {thing["id"] for thing in standing}
        for thing in standing:
            if thing.get("in") and thing["in"][0] not in names - {thing["id"]}:
                wrong.append(f"{where}: nobody called {thing.pop('in')[0]} is there to hold {thing['id']}")
        look = readable([one.get("camera") or ""], camera, 1, where, wrong) or [camera("")]
        look[0]["on"] = [name for name in look[0]["on"] if name in names]
        moves = [m for m in readable(one.get("moves"), move, MOST["moves"], where, wrong)
                 if m["id"] in names or m["id"] == "camera"]  # fmt: skip
        place = str(one.get("place") or "").lower().strip()
        light = one.get("light") if one.get("light") in LIGHTS else places.get(place, {}).get("light", "day")
        shots.append(
            {"number": one.get("number"), "place": place if place in places else None, "light": light}
            | {"put": standing, "camera": look[0], "moves": moves}
        )
    return {"things": things, "places": places, "shots": shots, "finish": scene.get("finish") or "toy"}, wrong


# ---------------------------------------------------------------- how something moves


def ease(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def spring(u: float) -> float:
    """Goes a little too far and comes back."""
    if u <= 0:
        return 0.0
    if u >= 1:
        return 1.0
    return 1 + 2.4 * (u - 1) ** 3 + 1.4 * (u - 1) ** 2


STILL = {"by": (0.0, 0.0, 0.0), "grow": 1.0, "wide": 1.0, "tall": 1.0, "turn": 0.0, "lean": 0.0, "seen": 1.0, "side": 0.0,
         "up": 0.0}  # fmt: skip


def state(moves: list[dict], name: str, u: float, seconds: float) -> dict:
    """Where something is at one moment of its shot. `u` goes from 0 to 1, `seconds` is how long the shot is.

    by: meters away from its place. side and up: parts of the picture away from its place, for coming and going.
    grow, wide, tall: how big. turn: degrees around its own middle. lean: degrees sideways. seen: 0 is invisible."""
    now = dict(STILL)
    x, y, z = now["by"]
    clock = u * seconds
    for one in moves:
        if one["id"] != name:
            continue
        begins, ends = one["from"], one["to"]
        length = max(0.08, (ends - begins) * seconds)
        part = (clock - begins * seconds) / length
        inside = 0 <= part <= 1
        p, do = ease(part), one["do"]
        if do == "drops":
            fall = min(1.0, max(0.0, part))
            now["up"] += 1.1 * (1 - fall * fall)
            if part > 1:
                after = (part - 1) * length
                dent = 0.16 * math.exp(-9 * after) * math.cos(26 * after)
                now["tall"] *= 1 - dent
                now["wide"] *= 1 + 0.6 * dent
        elif do in ("pops", "appears"):
            grow = spring(part) if do == "pops" else 1.0
            now["grow"] *= max(0.001, grow)
            now["seen"] *= 1.0 if part > 0 else 0.0
        elif do == "vanishes":
            now["seen"] *= 1.0 if part < 0.5 else 0.0
        elif do in ("enters", "leaves"):
            far = (1 - p) if do == "enters" else p
            if one["side"] in ("left", "right"):
                now["side"] += (-1.1 if one["side"] == "left" else 1.1) * far
            else:
                now["up"] += (1.1 if one["side"] == "up" else -1.1) * far
            if inside:
                now["up"] += 0.012 * abs(math.sin(clock * 9))
                now["lean"] += 3 * math.sin(clock * 9)
        elif do == "moves":
            dx, dy, dz = (one["numbers"] + [0.0, 0.0, 0.0])[:3]
            x, y, z = x + dx * p, y + dy * p, z + dz * p
        elif do in ("grows", "shrinks"):
            wanted = one["numbers"][0] if one["numbers"] else (1.35 if do == "grows" else 0.6)
            now["grow"] *= 1 + (min(12.0, max(0.02, wanted)) - 1) * p
        elif do == "spins":
            now["turn"] += 360 * (one["numbers"][0] if one["numbers"] else 1) * p
        elif do == "tips":
            now["lean"] += (-82 if one["side"] == "left" else 82) * min(1.0, max(0.0, part)) ** 2
        elif do == "shakes" and inside:
            now["side"] += 0.006 * math.sin(clock * 47) + 0.003 * math.sin(clock * 71)
            now["lean"] += 1.6 * math.sin(clock * 39)
        elif do == "hops" and inside:
            beat = abs(math.sin(clock * 6.5))
            now["up"] += 0.035 * beat
            now["tall"] *= 0.95 + 0.07 * beat
            now["wide"] *= 1.03 - 0.04 * beat
        elif do in ("sways", "waves", "nods") and inside:
            now["lean"] += (4 if do == "sways" else 2.5) * math.sin(clock * (2.4 if do == "sways" else 7))
        elif do == "floats" and inside:
            now["up"] += 0.014 * math.sin(clock * 2.2)
            now["lean"] += 1.6 * math.sin(clock * 1.4)
        elif do == "talks" and inside:
            now["tall"] *= 1 + 0.012 * math.sin(clock * 15)
    now["by"] = (x, y, z)
    return now


def eye(moves: list[dict], u: float, seconds: float) -> dict:
    """The camera at one moment: how much closer, and how far to the side and up in parts of the picture."""
    now = {"near": 1.0, "side": 0.0, "up": 0.0, "lean": 0.0}
    own = [one for one in moves if one["id"] == "camera"]
    if not own:  # it never stands quite still
        own = [
            {
                "id": "camera",
                "do": "pushes",
                "side": "left",
                "numbers": [],
                "from": 0.0,
                "to": 1.0,
                "speed": "slowly",
            }
        ]
    for one in own:
        p = ease((u - one["from"]) / max(0.02, one["to"] - one["from"]))
        much = {"slowly": 0.6, "fast": 1.8}.get(one.get("speed"), 1.0)
        if one["do"] in ("pushes", "grows"):
            now["near"] *= 1 + 0.14 * much * p
        elif one["do"] in ("pulls", "shrinks"):
            now["near"] *= 1 + 0.16 * much * (1 - p)
        elif one["do"] in ("pans", "moves", "enters"):
            now["side"] += (-0.07 if one["side"] == "left" else 0.07) * much * (p - 0.5) * 2
            now["near"] *= 1 / (1 - 0.14 * much)  # as close as it takes to never see past the edge
        elif one["do"] == "rises":
            now["up"] += 0.07 * much * (p - 0.5) * 2
            now["near"] *= 1 / (1 - 0.14 * much)
        elif one["do"] == "shakes" and one["from"] <= u <= one["to"]:
            clock, gone = (u - one["from"]) * seconds, math.exp(-3 * (u - one["from"]) * seconds)
            now["side"] += 0.012 * gone * math.sin(clock * 53)
            now["up"] += 0.012 * gone * math.sin(clock * 61)
            now["near"] *= 1.03
    return now
