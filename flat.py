"""Draws the flat looks of a storyboard: cut paper, pen drawings, big words, receipts, maps, pixels and more.

    python flat.py scene.json layers out/ --size 405x720 --shots 1,2
    python flat.py scene.json still 1 shot-1.png

The scene is data, never a program: small pieces of SVG and a few words of its own such as <words>, <person> and
<map>. Everything is read through a list of what is allowed, so a drawing can't open a file or go online. After that
every look gets its own finish: paper gets grain, uneven edges and shadows, pens wobble, receipts fade.
Needs numpy, OpenCV, Pillow and resvg-py.
"""
# ruff: noqa: E501 - drawings are long lines

from __future__ import annotations

import argparse
import copy
import html
import json
import math
import re
import sys
import tempfile
import zlib
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405 - only after declarations and entities were refused, see read()

import cv2
import numpy
from PIL import ImageColor, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import language
except ImportError:  # inside the NoFlop server it is part of a package
    from shared.build_kit import language

Element = ElementTree.Element
MOST = {
    "letters": 120_000,
    "elements": 2500,
    "depth": 14,
    "pieces": 90,
    "layers": 24,
    "path": 30_000,
    "groups": 40,
}
FAR = 20_000.0
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
SAID = ("text", "tspan")
SHAPES = ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon")
SHADES = ("linearGradient", "radialGradient", "stop", "clipPath", "mask")
OWN = ("words", "person", "face", "sheet", "bubble", "receipt", "map", "bars")
PLAIN = {
    "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "width", "height", "offset", "dx", "dy",
    "fill-opacity", "stroke-opacity", "stroke-width", "stroke-miterlimit", "stroke-dashoffset", "stop-opacity", "opacity",
    "font-size", "letter-spacing",
}  # fmt: skip
WORDS = {
    "fill-rule": ("nonzero", "evenodd"), "clip-rule": ("nonzero", "evenodd"), "stroke-linecap": ("butt", "round", "square"),
    "stroke-linejoin": ("miter", "round", "bevel"), "text-anchor": ("start", "middle", "end"),
    "gradientUnits": ("userSpaceOnUse", "objectBoundingBox"), "clipPathUnits": ("userSpaceOnUse", "objectBoundingBox"),
    "maskUnits": ("userSpaceOnUse", "objectBoundingBox"), "spreadMethod": ("pad", "reflect", "repeat"),
    "paint-order": ("stroke", "normal"),
}  # fmt: skip
COLORS = ("fill", "stroke", "stop-color")
CLASSES = ("one", "plain", "glow", "deep", "marker", "card", "land", "curl", "ink")
FONTS = {
    "Anton": "Anton.ttf",
    "Barlow Condensed": "BarlowCondensed-Bold.ttf",
    "Caveat": "Caveat-Bold.ttf",
    "Space Grotesk": "SpaceGrotesk-Bold.ttf",
    "DM Mono": "DMMono-Medium.ttf",
    "KenPixel": "kenpixel.ttf",
}
SHORT = {"anton": "Anton", "barlow": "Barlow Condensed", "caveat": "Caveat", "grotesk": "Space Grotesk"}
SHORT |= {
    "space": "Space Grotesk",
    "mono": "DM Mono",
    "pixel": "KenPixel",
    "hand": "Caveat",
    "ken": "KenPixel",
}
LOOKS = {
    # the letters, the ink, the color behind everything, how far apart near and far things move
    "paper": ("Barlow Condensed", "#2B2320", "#EBD8B4", 0.15),
    "hand_drawn": ("Caveat", "#221E1C", "#F6F0E2", 0.05),
    "big_words": ("Anton", "#1D1A19", "#F4B62C", 0.05),
    "kinetic": ("Anton", "#1D1A19", "#F3E9D6", 0.08),
    "slideshow": ("Space Grotesk", "#2A2522", "#F1E8D8", 0.07),
    "motion_graphics": ("Space Grotesk", "#EAF2F5", "#10161F", 0.1),
    "story_cards": ("Space Grotesk", "#211D1C", "#DDE6E2", 0.12),
    "flat_cartoon": ("Barlow Condensed", "#2B2320", "#BFE0E2", 0.15),
    "receipts": ("DM Mono", "#3A3640", "#B9835A", 0.06),
    "map_zoom": ("Barlow Condensed", "#2B2A2E", "#A9CBD2", 0.05),
    "pixel_game": ("KenPixel", "#1E1B2E", "#7EC8E3", 0.12),
}


FOR_THE_AI = """You draw every shot of a short vertical video as flat pictures, written as data. Answer with one JSON:

{"engine":"2d","look":"paper","wide":false,"defs":"","shots":[{"number":1,"back":"<svg shapes>",
"layers":[{"name":"bee","at":[540,820],"size":1,"turn":0,"svg":"<svg shapes around 0 0>"}],
"swaps":[{"name":"bee-sad","svg":"..."}],"moves":["bee drops from 0 to 0.2","bee then bee-sad from 0.6"]}]}

THE CANVAS is 1080 wide and 1920 high (wide: 1920 by 1080), y goes down. "back" is what stays still: start with one
<rect> over the whole canvas, then big shapes. Everything that moves is a layer, listed from back to front, drawn
around its own 0 0 and put somewhere with "at". Make 3 to 6 layers. Leave out <svg> tags, styles, scripts, images,
filters and animations. "defs" may hold gradients, clipPaths and your own <symbol id="...">.

COMPOSITION. One idea per shot, one main thing, and it is big: 45 to 75 percent of the width. Its middle sits at y 700
to 1000. Captions are added later at y 1200 to 1430, so put no words, faces or key details there. Fill the space below
with ground, a table, a crowd or a pattern, never with nothing. Keep words 80 away from the edges. Let large shapes run
off the edges. Overlap things, so there is a front, a middle and a back. Use 4 or 5 colors: a strong background, one
dark, one light and one accent that is only on the thing that matters. Check that every thing differs clearly from what
is behind it. Change the background color or the distance from shot to shot, so two neighbors never look the same.

SHAPES: path, rect, circle, ellipse, line, polyline, polygon, g, text, with fill, stroke and transform. Colors are
#RRGGBB. Pattern fills: "dots #A #B 40", "stripes ...", "lines ...", "grid ...", "check ...". Build something new from 5
to 15 simple shapes: first the outline that makes it recognizable, then shade, then one small detail. The look adds
grain, edges, light and shadows by itself, so never draw those.

READY SYMBOLS are about 200 high at size 200: <use href="#n-bee" at="0 0" size="700" turn="-8" flip="yes" paint="#F4B62C #2B2320"/>
SYMBOLS_HERE
paint changes their main colors in order. Prefer a symbol to a bad drawing of your own.

READY WORDS
<words box="x y width height" fill="#..." accent="#..." look="stack">ONE LINE|*OTHER* LINE</words> big letters that fill
the box, | starts a line, *this* gets the accent. look="even" keeps all lines the same size.
<person at="0 0" size="900" face="angry" hair="bun" hair-color="#..." skin="#..." shirt="#..." pants="#..." left="hips" right="point" looks="left" wears="glasses beard" tie="#..." coat="#..." apron="#..." dress="#..."/>
<face .../> takes the same words and shows only head and shoulders, for a reaction.
face: neutral happy sad angry scared surprised smug sleepy talking. hair: short long bun curly spiky cap hat beanie none.
left and right are the arms as we see them: down up wave point hold hips out chin head forward. wears: glasses
sunglasses beard mustache.
<sheet box="x y w h" edge="torn" fill="#..." turn="-3"/> paper to put things on, edge straight, round, torn or zigzag.
<bubble box="x y width" side="right" fill="#..." size="70">What they say</bubble> a chat bubble, ... shows three dots.
<receipt at="0 0" width="700" turn="-3">*SHOP NAME*|---|COFFEE .. $4.50|!*TOTAL .. $4.50*</receipt> ! marks a line.
<bars box="x y w h" values="12 19 34" names="2010|2015|2020" shown="$12|$19|$34" pick="3" fill="#..." accent="#..."/>
<map center="longitude latitude" across="40" land="#..." show="FR:#E2503A US-TX:#F4B62C" states="yes"><pin at="lon lat" name="Paris"/><route from="lon lat" to="lon lat"/></map>
real outlines, across is how many degrees fit in the width, codes have two letters. Use the same center in back and layer.

LETTERS. At most 5 words in a picture, only where they add something the voice doesn't say: a number, a name, a sign.
Spell every word right and use the real number from the script. Never invent a number, a quote, a logo or a real
person. <text> stands on its y, with font-size at least 70. Fonts: anton, barlow, grotesk, caveat, mono, pixel.

CLASSES: class="marker" is a see-through highlighter, "deep" gives letters a solid side, "glow" makes light, "one"
keeps a group together as one piece, "plain" turns the finish off.

MOVES, times from 0 to 1 of the shot: NAME drops, pops, appears, vanishes, enters left, leaves right, moves 0.5 0 0.3,
grows 1.4, shrinks 0.6, spins, tips right, shakes, hops, sways, floats, "then" OTHER, and "camera pushes", "pulls",
"pans left", "rises", "shakes". The three numbers after "moves" are right, away from us and up, and 1 is 360 pixels.
Things grow, shrink and tip from their foot. A shot has room for 14 moves. Something happens in the first quarter of every shot. The main thing acts out the word
that is spoken. Two or three moves are enough.

BY LOOK
paper: layered scenery like a paper theater, thick shapes, no thin lines. hand_drawn: one page, "back" stays empty,
big drawings, dashed lines, arrows and two or three notes in caveat, one accent color. big_words and kinetic: the words
are the picture, <words> fills most of it, at most one symbol, a new background color each shot; here 6 words are fine.
slideshow: a short headline on top, one large illustration, much calm color. motion_graphics: dark background, bright
stroked paths that connect round nodes, one accent. story_cards: two or three bubbles and one character that reacts.
flat_cartoon: a full scene with people who act. receipts: papers on a table, one marked line. map_zoom: <map> in "back",
pins and names in a layer. pixel_game: big simple shapes, a ground, a hero, a score line, pixel letters."""


class Unclear(ValueError):
    """What is wrong with a drawing, in words that help whoever made it."""


def for_the_ai() -> str:
    """The instructions with the symbols that are really there."""
    library = json.loads((HERE / "flat_library.json").read_text("utf-8"))
    return FOR_THE_AI.replace("SYMBOLS_HERE", "Names, each with n- in front: " + ", ".join(library) + ".")


# ---------------------------------------------------------------- colors, numbers and letters


def hexed(color: str, otherwise: str = "#888888") -> str:
    try:
        return "#" + "".join(f"{part:02x}" for part in ImageColor.getrgb(color)[:3])
    except (ValueError, AttributeError):
        return otherwise


def rgb(color: str) -> tuple[int, int, int]:
    return ImageColor.getrgb(hexed(color))[:3]


def shade(color: str, how: str) -> str:
    """A minus makes a color darker and a little deeper, a plus makes it lighter."""
    red, green, blue = rgb(color)
    for sign in how:
        if sign == "-":
            red, green, blue = red * 0.76, green * 0.74, blue * 0.78
        else:
            red, green, blue = (x + (255 - x) * 0.3 for x in (red, green, blue))
    return f"#{round(red):02x}{round(green):02x}{round(blue):02x}"


def light(color: str) -> float:
    red, green, blue = rgb(color)
    return (0.3 * red + 0.59 * green + 0.11 * blue) / 255


def counted(said, otherwise: int) -> int:
    """The number of a shot as it is. Pictures of other ways have numbers in the millions."""
    try:
        return int(said)
    except (TypeError, ValueError, OverflowError):
        return otherwise


def numbers(words: str | None, count: int, otherwise: tuple) -> list[float]:
    found = [max(-FAR, min(FAR, float(n))) for n in re.findall(NUMBER, str(words or ""))[:count]]
    return found + [float(n) for n in otherwise[len(found) :]]


def short(number: float) -> str:
    return f"{number:.2f}".rstrip("0").rstrip(".") if "." in f"{number:.2f}" else f"{number:.0f}"


@lru_cache(maxsize=16)
def letters(font: str):
    return ImageFont.truetype(str(HERE / "fonts" / FONTS[font]), 1000)


@lru_cache(maxsize=4000)
def drawable(font: str, letter: str) -> bool:
    if letter.isspace():
        return True
    small = letters(font).font_variant(size=40)
    return bytes(small.getmask(letter)) != bytes(small.getmask("\uffff"))


def family(asked: str | None, words: str, otherwise: str) -> str:
    """The font that was asked for, or the closest one that has all the letters."""
    first = re.sub(r"[^a-z ]", "", str(asked or "").lower()).strip()
    wanted = next((name for key, name in SHORT.items() if first.startswith(key)), otherwise)
    return max(
        (wanted, "Space Grotesk", "Barlow Condensed"),
        key=lambda name: sum(drawable(name, letter) for letter in words),
    )


def wide(words: str, font: str, size: float, gap: float = 0.0) -> float:
    return letters(font).getlength(words) * size / 1000 + gap * max(0, len(words) - 1)


def tall(words: str, font: str) -> tuple[float, float]:
    """How far the ink goes above and below the line the letters stand on, for a size of 1."""
    _, top, _, low = letters(font).getbbox(words or "H", anchor="ls")
    return -top / 1000, low / 1000


def quoted(words: str) -> str:
    return html.escape(words, quote=True)


# ---------------------------------------------------------------- reading a drawing safely


def read(fragment: object, most: int = MOST["letters"]) -> Element:
    """Plain shapes only. No declarations, no entities, nothing that points outside."""
    text = str(fragment or "")
    if len(text) > most:
        raise Unclear("the drawing is too long")
    text = re.sub(r"<!--.*?-->|<\?xml[^>]*\?>", "", text, flags=re.S)
    if "<!" in text or "<?" in text:
        raise Unclear("only plain SVG shapes are read")
    text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d{1,6}|#x[0-9a-fA-F]{1,5});)(\w{2,12};)?", named, text)
    try:
        return ElementTree.fromstring(f'<g xmlns:xlink="link">{text}</g>')  # noqa: S314 - nothing to expand is left
    except ElementTree.ParseError as problem:
        raise Unclear(f"this is not complete SVG: {problem}") from None


def named(found: re.Match) -> str:
    known = html.unescape(found.group(0)) if found.group(1) else "&"
    return (
        known
        if known != found.group(0) and "&" not in known and "<" not in known
        else "&amp;" + (found.group(1) or "")
    )


def matrix(transform: str) -> numpy.ndarray:
    made = numpy.eye(3)
    for name, inside in re.findall(r"(\w+)\(([^)]*)\)", transform or ""):
        n = numbers(inside, 6, ())
        one = numpy.eye(3)
        if name == "translate" and n:
            one[:2, 2] = n[0], n[1] if len(n) > 1 else 0
        elif name == "scale" and n:
            one[0, 0], one[1, 1] = n[0], n[1] if len(n) > 1 else n[0]
        elif name == "rotate" and n:
            c, s = math.cos(math.radians(n[0])), math.sin(math.radians(n[0]))
            x, y = (n[1], n[2]) if len(n) > 2 else (0, 0)
            one[:2] = [[c, -s, x - c * x + s * y], [s, c, y - s * x - c * y]]
        elif name == "matrix" and len(n) == 6:
            one[:2] = [[n[0], n[2], n[4]], [n[1], n[3], n[5]]]
        elif name in ("skewX", "skewY") and n:
            one[(0, 1) if name == "skewX" else (1, 0)] = math.tan(math.radians(max(-80, min(80, n[0]))))
        made = made @ one
    return made


class Drawing:
    """One scene: its look, its own symbols and shades, and how a fragment becomes clean pieces."""

    def __init__(self, scene: dict) -> None:
        self.look = scene.get("look") if scene.get("look") in LOOKS else "paper"
        self.font, self.ink, self.paper, self.parallax = LOOKS[self.look]
        self.wide, self.high = (1920, 1080) if scene.get("wide") else (1080, 1920)
        self.library = json.loads((HERE / "flat_library.json").read_text("utf-8"))
        self.notes: list[str] = []
        self.where, self.count, self.groups = "", 0, 0
        self.shades: dict[str, Element] = {}
        self.symbols: dict[str, Element] = {}
        self.patterns: dict[str, str] = {}
        try:
            self.define(read(scene.get("defs")))
        except Unclear as problem:
            self.note(f"defs: {problem}")

    def note(self, words: str) -> None:
        words = f"{self.where}: {words}" if self.where else words
        if words not in self.notes and len(self.notes) < 60:
            self.notes.append(words)

    def define(self, defs: Element) -> None:
        for one in defs.iter():
            tag, name = self.tag(one), str(one.get("id", ""))
            if not re.fullmatch(r"[A-Za-z][\w-]{0,40}", name):
                continue
            if tag in ("linearGradient", "radialGradient", "clipPath", "mask"):
                self.shades[name] = one
            elif tag in ("g", "symbol", *SHAPES):
                self.symbols[name] = one
        ready = {}
        for name, one in list(self.shades.items())[:40]:
            clean = Element(self.tag(one), self.allowed(one, None) | {"id": name})
            self.bare(clean)
            for child in one if clean.tag.endswith("Gradient") else ():
                if self.tag(child) == "stop":
                    clean.append(Element("stop", self.allowed(child, None)))
            if clean.tag in ("clipPath", "mask"):
                for child in one:
                    for part in self.clean(child, 8):
                        self.bare(part)
                        clean.append(part)
            ready[name] = clean
        self.shades = ready

    @staticmethod
    def bare(part: Element) -> None:
        """What is inside a mask can't have a mask of its own."""
        for one in part.iter():
            for key in ("mask", "clip-path"):
                one.attrib.pop(key, None)

    @staticmethod
    def tag(one: Element) -> str:
        return str(one.tag).rpartition("}")[2]

    # ------------------------------------------------------------ what may stay

    def allowed(self, one: Element, kind: str | None) -> dict[str, str]:
        """Only the attributes we know, with values that make sense."""
        raw, found = {}, {}
        for key, value in one.attrib.items():
            key = key.rpartition("}")[2]
            if key == "style":
                for line in str(value)[:2000].split(";"):
                    name, _, said = line.partition(":")
                    raw.setdefault(name.strip(), said.replace("!important", "").strip())
            else:
                raw[key] = str(value).strip()
        for key, value in raw.items():
            if key in PLAIN:
                number = re.match(rf"({NUMBER})(%?)", value)
                if number:
                    n = max(-FAR, min(FAR, float(number.group(1))))
                    n = (
                        abs(n)
                        if key in ("width", "height", "r", "rx", "ry", "stroke-width", "font-size")
                        else n
                    )
                    found[key] = (
                        short(min(n, 1400) if key == "font-size" else n) if abs(n) > 1 else f"{n:.4f}"
                    )
                    found[key] += number.group(2)
            elif key in WORDS and value in WORDS[key]:
                found[key] = value
            elif key in COLORS:
                color = self.color(value)
                if color:
                    found[key] = color
            elif key in ("d", "points"):
                if len(value) <= MOST["path"] and re.fullmatch(
                    r"[MmLlHhVvCcSsQqTtAaZz0-9eE+\-., \t\r\n]*", value
                ):
                    if all(abs(float(n)) <= FAR for n in re.findall(NUMBER, value)):
                        found[key] = value
            elif key in ("transform", "gradientTransform"):
                clean = " ".join(
                    f"{name}({' '.join(short(n) if abs(n) > 5 else f'{n:.4f}' for n in numbers(inside, 6, ()))})"
                    for name, inside in re.findall(
                        r"(translate|scale|rotate|matrix|skewX|skewY)\s*\(([^)]*)\)", value
                    )[:8]
                )
                if clean:
                    found[key] = clean
            elif key == "stroke-dasharray":
                dashes = [abs(n) for n in numbers(value, 8, ())]
                if dashes and sum(dashes) >= 4:
                    found[key] = " ".join(short(n) for n in dashes)
            elif key in ("clip-path", "mask"):
                name = re.fullmatch(r"url\(\s*['\"]?#([\w-]+)['\"]?\s*\)", value)
                if name and name.group(1) in self.shades and self.groups < MOST["groups"]:
                    self.groups += 1
                    found[key] = f"url(#{name.group(1)})"
            elif key == "class":
                words = [word for word in value.split() if word in CLASSES]
                if words:
                    found[key] = " ".join(words)
        return found

    def color(self, value: str) -> str | None:
        value = value.strip()
        if value in ("none", "transparent"):
            return "none"
        if value == "ink" or value == "currentColor":
            return self.ink
        name = re.fullmatch(r"url\(\s*['\"]?#([\w-]+)['\"]?\s*\)(.*)", value)
        if name:
            return f"url(#{name.group(1)})" if name.group(1) in self.shades else "#B9B4AA"
        words = value.split()
        if words and words[0] in PATTERNS:
            return self.pattern(words)
        if len(value) <= 40 and re.fullmatch(
            r"#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,20}|(rgb|rgba|hsl)\([0-9., %]+\)", value
        ):
            try:
                return hexed(value, "") or None
            except IndexError:
                return None
        return None

    def pattern(self, words: list[str]) -> str:
        """dots #F4B62C #E2A01C 40"""
        colors = [hexed(word) for word in words[1:] if word.startswith("#")] + ["#F4B62C", "#E2A01C"]
        size = max(8.0, min(400.0, next((float(w) for w in words[1:] if re.fullmatch(NUMBER, w)), 40.0)))
        name = f"p-{words[0]}-{colors[0][1:]}-{colors[1][1:]}-{size:.0f}"
        self.patterns[name] = PATTERNS[words[0]].format(
            name=name,
            a=colors[0],
            b=colors[1],
            s=short(size),
            h=short(size / 2),
            q=short(size / 4),
            t=short(size / 9),
        )
        return f"url(#{name})"

    # ------------------------------------------------------------ making it clean

    def clean(self, one: Element, depth: int = 0) -> list[Element]:
        """The same drawing with only what we know in it. Ready symbols and our own words become shapes here."""
        tag = self.tag(one)
        self.count += 1
        if depth > MOST["depth"] or self.count > MOST["elements"]:
            self.note("the drawing has too many parts, the rest was left out")
            return []
        if tag in SHAPES:
            return [Element(tag, self.allowed(one, tag))]
        if tag == "text":
            return self.said(one)
        if tag in ("g", "svg", "a", "symbol"):
            group = Element("g", self.allowed(one, tag))
            for key in ("x", "y", "width", "height"):
                group.attrib.pop(key, None)
            for child in one:
                group.extend(self.clean(child, depth + 1))
            return [group] if len(group) else []
        if tag == "use":
            return self.symbol(one, depth)
        if tag in OWN:
            made = []
            for child in read(getattr(self, tag)(one), 1_500_000):
                made += self.clean(child, depth + 1)
            return made
        if tag in ("defs", "title", "desc", "metadata", *SHADES):
            return []
        self.note(f"<{tag[:20]}> is not part of the drawing words")
        return []

    def symbol(self, one: Element, depth: int) -> list[Element]:
        href = next((str(v) for k, v in one.attrib.items() if k.rpartition("}")[2] == "href"), "")
        name = href.strip().lstrip("#")
        ready = self.library.get(name.removeprefix("n-"))
        if ready:
            asked = [hexed(color, "") for color in str(one.get("paint", "")).replace(",", " ").split()]
            paints = [
                asked[k] if k < len(asked) and asked[k] else color for k, color in enumerate(ready["paint"])
            ]

            def painted(found: re.Match) -> str:
                return shade(paints[min(int(found.group(1)), len(paints)) - 1], found.group(2) or "")

            inside = list(read(re.sub(r"\$(\d)([-+]{0,2})", painted, ready["svg"])))
        elif name in self.symbols:
            inside = [self.symbols[name]]
        else:
            self.note(f"there is no symbol called {name[:30]}")
            return []
        kept = self.allowed(one, "use")
        group = Element("g", {k: v for k, v in kept.items() if k in ("opacity", "class")})
        times = (
            ready is None and numbers(one.get("size"), 1, (1,))[0] <= 20
        )  # their own symbol, made bigger so many times
        group.set("transform", self.stand(one, 1 if times else 200, kept.get("transform", "")))
        for child in inside:
            group.extend(self.clean(child, depth + 1))
        return [group] if len(group) else []

    @staticmethod
    def stand(one: Element, unit: float, before: str = "") -> str:
        """at, size, turn and flip, the way every ready thing is put somewhere."""
        x, y = numbers(one.get("at") or f"{one.get('x', 0)} {one.get('y', 0)}", 2, (0, 0))
        size = max(1.0, min(9000.0, numbers(one.get("size"), 1, (unit,))[0])) / unit
        turn = numbers(one.get("turn"), 1, (0,))[0]
        side = -size if str(one.get("flip", "")).lower() in ("yes", "true", "1", "x") else size
        return f"{before} translate({short(x)} {short(y)}) rotate({short(turn)}) scale({side:.4f} {size:.4f})".strip()

    def said(self, one: Element) -> list[Element]:
        """Letters. They are measured, so a word that is too long becomes smaller and never runs off the picture."""
        found = self.allowed(one, "text")
        parts = [(found, one.text or "")]
        for child in one:
            if self.tag(child) == "tspan":
                parts.append((self.allowed(child, "tspan"), "".join(child.itertext())))
            parts.append(({}, child.tail or ""))
        parts = [(about, re.sub(r"\s+", " ", words)[:90]) for about, words in parts[:24]]
        whole = "".join(words for _, words in parts).strip()
        if not whole:
            return []
        font = family(self.asked(one), whole, self.font)
        missing = sorted({letter for letter in whole if not drawable(font, letter)})
        if missing:
            self.note(f"these letters can't be drawn: {' '.join(missing)[:40]}")
            parts = [
                (about, "".join(letter for letter in words if letter not in missing))
                for about, words in parts
            ]
        size = float(found.get("font-size", "60").rstrip("%"))
        gap = float(found.get("letter-spacing", "0").rstrip("%"))
        rows, now = [], ""
        for about, words in parts:
            if about is not found and ("x" in about or "dy" in about or "y" in about):
                rows.append(now)
                now = ""
            now += words
        longest = max([*rows, now], key=lambda row: wide(row.strip(), font, size, gap)).strip()
        long = wide(longest, font, size, gap)
        fit = numbers(one.get("fit"), 1, (0,))[0]
        limit = fit or self.wide * 0.93
        if long > 0 and (fit or long > limit):
            if not fit:
                self.note(f'"{longest[:30]}" was too wide and was made smaller')
            size, gap = size * limit / long, gap * limit / long
        text = Element("text", {"fill": self.ink} | found | {"font-size": short(size), "font-family": font})
        if gap:
            text.set("letter-spacing", short(gap))
        text.text, last = parts[0][1].lstrip(), None
        for about, words in parts[1:]:
            if about:
                last = Element("tspan", about)
                last.text = words
                text.append(last)
            elif last is not None:
                last.tail = words
        return [text]

    @staticmethod
    def asked(one: Element) -> str:
        style = re.search(r"font-family\s*:\s*([^;]+)", str(one.get("style", "")))
        return str(one.get("font") or one.get("font-family") or (style.group(1) if style else ""))

    # ------------------------------------------------------------ our own words

    def words(self, one: Element) -> str:
        """Lines of big letters that fill a box, like a poster. *This* gets the other color."""
        x, y, w, h = numbers(one.get("box"), 4, (90, 420, self.wide - 180, 640))
        lines = [
            line.strip() for line in "".join(one.itertext()).replace("\n", "|").split("|") if line.strip()
        ][:8]
        if not lines:
            return ""
        plain = [line.replace("*", "") for line in lines]
        font = family(
            self.asked(one), "".join(plain), self.font if self.look != "slideshow" else "Space Grotesk"
        )
        fill, accent = hexed(one.get("fill", self.ink)), hexed(one.get("accent", "#E2503A"))
        even, space = one.get("look") == "even", numbers(one.get("gap"), 1, (0.12,))[0]
        sizes = [w / max(1.0, wide(line, font, 1)) for line in plain]
        if even:
            sizes = [min(sizes)] * len(sizes)
        reach = [tall(line, font) for line in plain]
        inks = [size * (up + low) for size, (up, low) in zip(sizes, reach)]
        gap = max(6.0, space * sum(inks) / len(inks))
        whole = sum(inks) + gap * (len(inks) - 1)
        if whole > h:  # too high, so the highest lines give way first
            top = max(inks)
            while sum(min(top, ink) for ink in inks) + gap * (len(inks) - 1) > h and top > 8:
                top *= 0.98
            sizes = [size * min(1, top / ink) for size, ink in zip(sizes, inks)]
            inks = [min(top, ink) for ink in inks]
            whole = sum(inks) + gap * (len(inks) - 1)
        most = (
            1.0 if even or font == "Caveat" else 1.32
        )  # heavy letters may become a bit wider to close the block
        wider = [
            min(most, max(1.0, w / max(1.0, wide(line, font, size)))) for line, size in zip(plain, sizes)
        ]
        closed = min(wide(line, font, size) * more for line, size, more in zip(plain, sizes, wider)) > 0.9 * w
        align = one.get("align", "left" if closed and not even else "middle")
        kind = " ".join(word for word in str(one.get("class", "")).split() if word in CLASSES)
        made, at = [], y + (h - whole) / 2
        for line, size, (up, _), ink, more in zip(lines, sizes, reach, inks, wider):
            long = wide(line.replace("*", ""), font, size) * more
            start = x + {"left": 0.0, "right": w - long}.get(align, (w - long) / 2)
            for number, part in enumerate(line.split("*")):
                if part.strip():
                    color = accent if number % 2 else fill
                    lead = len(part) - len(part.lstrip())
                    made.append(
                        f'<text transform="translate({short(start + wide(part[:lead], font, size) * more)} {short(at + size * up)}) scale({more:.3f} 1)" '
                        f'x="0" y="0" font="{font}" fit="{short(wide(part.strip(), font, size))}" font-size="{short(size)}" fill="{color}" class="{kind}">{quoted(part.strip())}</text>'
                    )
                start += wide(part, font, size) * more
            at += ink + gap
        return "".join(made)

    def sheet(self, one: Element) -> str:
        """A piece of paper or card to put things on. edge: straight, round, torn or zigzag."""
        x, y, w, h = numbers(one.get("box"), 4, (140, 400, 800, 900))
        fill, edge = hexed(one.get("fill", "#FFFBF0")), one.get("edge", "straight")
        turn = f'transform="rotate({numbers(one.get("turn"), 1, (0,))[0]} {x + w / 2} {y + h / 2})"'
        if edge in ("torn", "zigzag"):
            dice = numpy.random.default_rng(zlib.crc32(f"{x}{y}{w}{h}".encode()))
            step = 26 if edge == "zigzag" else 15

            def side(x1, y1, x2, y2, out):
                count = max(4, int(math.hypot(x2 - x1, y2 - y1) / step))
                nx, ny = (y2 - y1) / math.hypot(x2 - x1, y2 - y1), -(x2 - x1) / math.hypot(x2 - x1, y2 - y1)
                for k in range(count):
                    push = (
                        (k % 2) * step * 0.6
                        if edge == "zigzag"
                        else out + dice.normal(0, 3.4) + 6 * math.sin(k * 0.23 + x1)
                    )
                    yield x1 + (x2 - x1) * k / count + nx * push, y1 + (y2 - y1) * k / count + ny * push

            def around(out):
                rough = [
                    side(x, y, x + w, y, out),
                    side(x + w, y, x + w, y + h, 0 if edge == "zigzag" else out),
                ]
                rough += [
                    side(x + w, y + h, x, y + h, out),
                    side(x, y + h, x, y, 0 if edge == "zigzag" else out),
                ]
                if edge == "zigzag":
                    rough[1], rough[3] = [(x + w, y)], [(x, y + h)]
                return "M" + "L".join(f"{short(a)} {short(b)}" for line in rough for a, b in line) + "Z"

            under = (
                f'<path class="card" d="{around(9)}" fill="{shade(fill, "++")}"/>' if edge == "torn" else ""
            )
            return f'<g {turn}>{under}<path class="{"plain" if under else "card"}" d="{around(0)}" fill="{fill}"/></g>'
        corner = 34 if edge == "round" else 5
        return f'<rect class="card" x="{x}" y="{y}" width="{w}" height="{h}" rx="{corner}" fill="{fill}" {turn}/>'

    def bubble(self, one: Element) -> str:
        """Something somebody says in a chat. The bubble grows with its words."""
        x, y, w = numbers(one.get("box"), 3, (90, 500, 900))
        right = one.get("side") == "right"
        fill = hexed(one.get("fill", "#F4B62C" if right else "#FFFFFF"))
        ink = hexed(one.get("ink", "#211D1C" if light(fill) > 0.45 else "#FFFFFF"))
        words, size = (
            re.sub(r"\s+", " ", "".join(one.itertext())).strip()[:160],
            numbers(one.get("size"), 1, (62,))[0],
        )
        font = family(self.asked(one), words, "Space Grotesk")
        rows, pad = [""], size * 0.72
        for word in words.split(" "):
            longer = f"{rows[-1]} {word}".strip()
            if wide(longer, font, size) > w - 2 * pad and rows[-1]:
                rows.append(word)
            else:
                rows[-1] = longer
        dots = words in ("...", "")
        long = size * 2.1 if dots else max(wide(row, font, size) for row in rows)
        full, high = long + 2 * pad, len(rows) * size * 1.2 + 1.5 * pad
        left, r = (x + w - full if right else x), min(high / 2, size * 0.8)
        foot, way = (left + full, 1) if right else (left, -1)
        tail = f"M{foot - way * r * 1.3} {y + high}Q{foot} {y + high} {foot + way * size * 0.42} {y + high + size * 0.16}Q{foot} {y + high - size * 0.3} {foot} {y + high - r * 1.2}L{foot - way * r * 1.6} {y + high - r}Z"
        shape = f'<g class="card one"><path d="{tail}" fill="{fill}"/><rect x="{left}" y="{y}" width="{full}" height="{high}" rx="{r}" fill="{fill}"/></g>'
        if dots:
            return shape + "".join(
                f'<circle class="plain" cx="{left + pad + size * (0.25 + 0.8 * k)}" cy="{y + high / 2}" r="{size * 0.2}" fill="{shade(fill, "--")}"/>'
                for k in range(3)
            )
        up = tall("Hx", font)[0]
        return shape + "".join(
            f'<text class="plain" x="{left + pad}" y="{y + 0.75 * pad + size * (1.2 * k + 0.6 + up / 2)}" font="{font}" font-size="{size}" fill="{ink}">{quoted(row)}</text>'
            for k, row in enumerate(rows)
        )

    def receipt(self, one: Element) -> str:
        """A printed receipt. Lines are split by |, two dots push the end to the right, --- is a line, *big* is big, and
        a line that starts with ! gets a yellow marker."""
        x, y = numbers(one.get("at"), 2, (self.wide / 2, self.high * 0.42))
        w, turn = numbers(one.get("width"), 1, (640,))[0], numbers(one.get("turn"), 1, (0,))[0]
        size, ink = w / 15.5, hexed(one.get("ink", "#3A3640"))
        rows, at, pad = [], size * 1.9, size * 1.1
        for line in "".join(one.itertext()).replace("\n", "|").split("|")[:26]:
            line, marked, before = line.strip(), line.strip().startswith("!"), len(rows)
            line = line.lstrip("! ")
            big = line.startswith("*") and line.endswith("*") and len(line) > 2
            own, line = size * (1.75 if big else 1), line.strip("*").strip()
            if not line:
                at += size * 0.6
            elif set(line) <= {"-"}:
                rows.append(
                    f'<path class="ink" d="M{-w / 2 + pad} {at - size * 0.3}L{w / 2 - pad} {at - size * 0.3}" stroke="{ink}" stroke-width="{size * 0.09}" stroke-dasharray="{size * 0.42} {size * 0.24}" fill="none"/>'
                )
                at += size * 0.95
            elif ".." in line:
                name, _, price = line.partition("..")
                name, price = name.strip(), price.strip(" .")
                own = min(own, (w - 2.4 * pad) / max(0.1, wide(name + price, "DM Mono", 1)))
                at += (own - size) * 0.8
                rows.append(
                    f'<text class="ink" x="{-w / 2 + pad}" y="{at}" font="mono" font-size="{own}" fill="{ink}">{quoted(name)}</text>'
                )
                rows.append(
                    f'<text class="ink" x="{w / 2 - pad}" y="{at}" font="mono" font-size="{own}" text-anchor="end" fill="{ink}">{quoted(price)}</text>'
                )
                at += size * 1.5 + (own - size) * 0.5
            else:
                own = min(own, (w - 2 * pad) / max(0.1, wide(line, "DM Mono", 1)))
                at += (own - size) * 0.8
                rows.append(
                    f'<text class="ink" x="0" y="{at}" font="mono" font-size="{own}" text-anchor="middle" fill="{ink}">{quoted(line)}</text>'
                )
                at += size * 1.5 + (own - size) * 0.5
            if marked and len(rows) > before:
                spot = numbers(re.search(r' y="([^"]+)"', rows[-1]).group(1), 1, (0,))[0]
                rows.append(
                    f'<rect class="marker" x="{-w / 2 + pad * 0.6}" y="{spot - own * 0.98}" width="{w - pad * 1.2}" height="{own * 1.24}" fill="{hexed(one.get("mark", "#FFD84A"))}"/>'
                )
        high, teeth = at + size * 0.5, 22
        edge = "".join(
            f"L{w / 2 - w * k / teeth} {high + (size * 0.42 if k % 2 else 0)}" for k in range(teeth + 1)
        )
        top = "".join(f"L{-w / 2 + w * k / teeth} {size * 0.42 if k % 2 else 0}" for k in range(teeth + 1))
        paper = f'<path class="card curl" d="M{-w / 2} 0{top}L{w / 2} {high}{edge}Z" fill="{hexed(one.get("fill", "#FBF8F0"))}"/>'
        return f'<g transform="translate({x} {y - high / 2}) rotate({turn} 0 {high / 2})">{paper}{"".join(rows)}</g>'

    def bars(self, one: Element) -> str:
        """Bars from real numbers, so their height is right."""
        x, y, w, h = numbers(one.get("box"), 4, (120, 420, self.wide - 240, 640))
        values = [abs(n) for n in numbers(one.get("values"), 9, ())] or [1.0]
        names = [name.strip()[:16] for name in str(one.get("names", "")).split("|")]
        shown = [name.strip()[:12] for name in str(one.get("shown", "")).split("|")]
        fill, accent = hexed(one.get("fill", "#2A9D8F")), hexed(one.get("accent", "#E2503A"))
        chosen = int(numbers(one.get("pick"), 1, (len(values),))[0]) - 1
        step, made = w / len(values), []
        thick = step * 0.68
        size = min(
            64.0,
            *(thick * 1.25 / max(0.1, wide(name, self.font, 1)) for name in names if name),
            1e9 if any(names) else 64.0,
        )
        big = min(
            110.0,
            *(step * 0.94 / max(0.1, wide(name, self.font, 1)) for name in shown if name),
            1e9 if any(shown) else 90.0,
        )
        low = y + h - (size * 1.5 if any(names) else 0)
        room = low - y - (big * 1.25 if any(shown) else 0)
        for k, value in enumerate(values):
            high, left = max(8.0, room * value / max(values)), x + step * k + (step - thick) / 2
            color = accent if k == chosen else fill
            made.append(
                f'<rect x="{left}" y="{low - high}" width="{thick}" height="{high}" rx="{min(12, thick / 6)}" fill="{color}"/>'
            )
            for name, spot, own, paint in (
                (names, low + size * 1.15, size, self.ink),
                (shown, low - high - big * 0.28, big, color if self.look != "paper" else self.ink),
            ):
                if k < len(name) and name[k]:
                    made.append(
                        f'<text x="{left + thick / 2}" y="{spot}" font-size="{own}" text-anchor="middle" fill="{hexed(one.get("ink", paint))}">{quoted(name[k])}</text>'
                    )
        return "".join(made)

    def map(self, one: Element) -> str:
        """Real outlines of countries, from Natural Earth. show="FR:#E2503A US-TX:#F4B62C" gives some a color."""
        world = outlines()
        lon, lat = numbers(one.get("center"), 2, (10, 30))
        lat, span = max(-70.0, min(78.0, lat)), max(4.0, min(360.0, numbers(one.get("across"), 1, (60,))[0]))
        x, y, w, h = numbers(one.get("box"), 4, (0, 0, self.wide, self.high))
        unit, middle = w / math.radians(span), mercator(lat)

        def spot(east: float, north: float) -> tuple[float, float]:
            away = (east - lon + 180) % 360 - 180 if span < 200 else east - lon
            return x + w / 2 + math.radians(away) * unit, y + h / 2 - (mercator(north) - middle) * unit

        land, line = hexed(one.get("land", "#EFE3C4")), hexed(one.get("line", "#B7A98A"))
        chosen = dict(part.split(":", 1) for part in str(one.get("show", "")).split() if ":" in part)
        chosen = {name.upper(): hexed(color, "#E2503A") for name, color in list(chosen.items())[:40]}
        plain, special, room = [], [], 60 + 0.4 * max(w, h)

        def outline(shape: list) -> str:
            found = []
            for part in shape:
                points = [spot(*point) for point in part]
                xs, ys = [p[0] for p in points], [p[1] for p in points]
                if (
                    max(xs) < x - room
                    or min(xs) > x + w + room
                    or max(ys) < y - room
                    or min(ys) > y + h + room
                ):
                    continue
                if max(xs) - min(xs) > math.radians(330) * unit and span < 200:
                    continue
                if (max(xs) - min(xs)) * (max(ys) - min(ys)) < 9:
                    continue
                near, last = [], None
                for a, b in points:
                    a, b = max(-9000.0, min(9000.0, a)), max(-9000.0, min(9000.0, b))
                    if last is None or abs(a - last[0]) + abs(b - last[1]) > 1.2:
                        near.append(f"{a:.1f} {b:.1f}")
                        last = (a, b)
                if len(near) > 2:
                    found.append("M" + "L".join(near) + "Z")
            return "".join(found)

        for code, shape in world["countries"].items():
            d = outline(shape)
            if d:
                (special if code in chosen else plain).append((code, d))
        states = []
        if one.get("states") or any(code.startswith("US-") for code in chosen):
            for code, shape in world["states"].items():
                d = outline(shape)
                if d:
                    (special if code in chosen else states).append((code, d))
        thick = short(max(1.6, min(4.0, 200 / span)))
        around = f'stroke="{line}" stroke-width="{thick}" stroke-linejoin="round"'
        made = [
            f'<path class="land" d="{part}" fill="{land}" {around}/>'
            for part in packed([d for _, d in plain])
        ]
        made += [
            f'<path class="plain" d="{part}" fill="none" {around}/>'
            for part in packed([d for _, d in states])
        ]
        made += [
            f'<path class="land" d="{part}" fill="{chosen[code]}" {around}/>'
            for code, d in special
            for part in packed([d])
        ]
        if one.get("sea"):
            made.insert(
                0,
                f'<rect class="plain" x="{x}" y="{y}" width="{w}" height="{h}" fill="{hexed(one.get("sea"))}"/>',
            )
        for child in list(one)[:14]:
            tag, size = self.tag(child), numbers(child.get("size"), 1, (120,))[0]
            if tag == "pin":
                a, b = spot(*numbers(child.get("at"), 2, (lon, lat)))
                made.append(
                    f'<use href="#n-pin" at="{a} {b - size * 0.49}" size="{size}" paint="{hexed(child.get("fill", "#E2503A"))}"/>'
                )
                name = str(child.get("name", ""))[:26]
                if name:
                    made.append(
                        f'<text x="{a}" y="{b + size * 0.62}" font-size="{size * 0.55}" text-anchor="middle" stroke="{land}" stroke-width="{size * 0.1}" paint-order="stroke" stroke-linejoin="round" fill="{self.ink}">{quoted(name)}</text>'
                    )
            elif tag == "route":
                a, b = spot(*numbers(child.get("from"), 2, (lon, lat)))
                c, d = spot(*numbers(child.get("to"), 2, (lon, lat)))
                bend = 0.22 * math.hypot(c - a, d - b)
                made.append(
                    f'<path d="M{a} {b}Q{(a + c) / 2} {(b + d) / 2 - bend} {c} {d}" fill="none" stroke="{hexed(child.get("fill", "#E2503A"))}" stroke-width="11" stroke-linecap="round" stroke-dasharray="26 22"/>'
                )
        return "".join(made)

    def face(self, one: Element) -> str:
        """Only the head and shoulders, for a reaction."""
        return self.person(one, True)

    def person(self, one: Element, near: bool = False) -> str:
        """Somebody, about 200 high. The same words as in the 3D sets: face, left, right, hair, looks."""
        paint = {
            "skin": "#E0A57A",
            "hair-color": "#3B2416",
            "shirt": "#E2503A",
            "pants": "#27364B",
            "shoes": "#2B2320",
        }
        paint = {key: hexed(one.get(key, color)) for key, color in paint.items()}
        for key, color in (
            ("tie", "#C8392B"),
            ("coat", "#27364B"),
            ("apron", "#F7F3E8"),
            ("dress", "#E2503A"),
        ):
            if one.get(key):
                paint[key] = hexed(one.get(key), color)
        return f'<g transform="{self.stand(one, 200)}">{figure(paint, one, near)}</g>'


PATTERNS = {
    "dots": '<pattern id="{name}" width="{s}" height="{s}" patternUnits="userSpaceOnUse"><rect width="{s}" height="{s}" fill="{a}"/><circle cx="{q}" cy="{q}" r="{t}" fill="{b}"/><circle cx="{h}" cy="{h}" r="0" fill="{b}"/><g transform="translate({h} {h})"><circle cx="{q}" cy="{q}" r="{t}" fill="{b}"/></g></pattern>',
    "stripes": '<pattern id="{name}" width="{s}" height="{s}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="{s}" height="{s}" fill="{a}"/><rect width="{h}" height="{s}" fill="{b}"/></pattern>',
    "lines": '<pattern id="{name}" width="{s}" height="{s}" patternUnits="userSpaceOnUse"><rect width="{s}" height="{s}" fill="{a}"/><rect width="{s}" height="3" fill="{b}"/></pattern>',
    "grid": '<pattern id="{name}" width="{s}" height="{s}" patternUnits="userSpaceOnUse"><rect width="{s}" height="{s}" fill="{a}"/><path d="M0 0H{s}M0 0V{s}" stroke="{b}" stroke-width="4"/></pattern>',
    "check": '<pattern id="{name}" width="{s}" height="{s}" patternUnits="userSpaceOnUse"><rect width="{s}" height="{s}" fill="{a}"/><path d="M0 0H{h}V{h}H0ZM{h} {h}H{s}V{s}H{h}Z" fill="{b}"/></pattern>',
}


def mercator(north: float) -> float:
    return math.log(math.tan(math.pi / 4 + math.radians(max(-84.0, min(84.0, north))) / 2))


def packed(paths: list[str]) -> list[str]:
    """Together in as few long lines as may be read."""
    found = [""]
    for d in paths:
        for ring in re.findall(r"M[^M]+", d):
            if len(ring) > MOST["path"]:
                continue
            if len(found[-1]) + len(ring) > MOST["path"]:
                found.append("")
            found[-1] += ring
    return [d for d in found if d]


@lru_cache(maxsize=1)
def outlines() -> dict:
    raw = json.loads((HERE / "flat_world.json").read_text("utf-8"))

    def points(line: str) -> list[tuple[float, float]]:
        steps = numpy.array(line.split(), dtype=float).reshape(-1, 2).cumsum(axis=0) / 50
        return [(float(a), float(b)) for a, b in steps]

    return {
        kind: {code: [points(line) for line in one["land"]] for code, one in raw[kind].items()}
        for kind in ("countries", "states")
    }


# ---------------------------------------------------------------- people

ARMS = {  # shoulder at 25 -18, then the elbow, then the hand, for the arm on the right of the picture
    "down": ((37, 8), (33, 36)), "up": ((47, -34), (45, -72)), "wave": ((50, -10), (62, -48)), "point": ((44, -8), (76, -24)),
    "hold": ((40, 12), (14, 14)), "hips": ((50, 8), (29, 24)), "out": ((46, -16), (74, -14)), "chin": ((42, 10), (12, -28)),
    "head": ((56, -40), (29, -74)), "forward": ((42, 0), (52, 12)),
}  # fmt: skip


def figure(paint: dict, one: Element, near: bool) -> str:
    skin, hair, shirt, pants, shoes = (
        paint[key] for key in ("skin", "hair-color", "shirt", "pants", "shoes")
    )
    dark, mood = "#2B2320", one.get("face", "neutral")
    style, extras = one.get("hair", "short"), str(one.get("wears", "")).split()
    dx, dy = {"left": (-8, 0), "right": (8, 0), "up": (0, -7), "down": (0, 7)}.get(
        one.get("looks", ""), (0, 0)
    )

    def path(d, fill, more=""):
        return f'<path d="{d}" fill="{fill}" {more}/>'

    def line(d, color, thick, more=""):
        return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{thick}" stroke-linecap="round" stroke-linejoin="round" {more}/>'

    def oval(x, y, a, b, fill, more=""):
        return f'<ellipse cx="{x}" cy="{y}" rx="{a}" ry="{b}" fill="{fill}" {more}/>'

    sleeve = paint.get("coat") or shirt
    behind, front = "", ""
    for side, name in ((-1, "left"), (1, "right")):
        pose = one.get(name, "down")
        (ex, ey), (hx, hy) = ARMS.get(pose, ARMS["down"])
        ex, hx = side * ex, side * hx
        arm = line(
            f"M{side * 24} -17Q{ex} {ey} {hx * 0.94 + ex * 0.06:.1f} {hy * 0.94 + ey * 0.06:.1f}",
            shade(sleeve, "-"),
            15,
        )
        arm += f'<circle cx="{hx}" cy="{hy}" r="8.500" fill="{skin}"/>'
        if pose == "point":
            arm += line(f"M{hx} {hy}L{hx + side * 13} {hy - 4}", skin, 6)
        if pose in ("up", "head", "wave", "out", "point"):
            behind += arm
        else:
            front += arm
    low = "".join(
        line(f"M{side * 12} 38L{side * 13} 86", pants, 19)
        + path(
            f"M{side * 13 - 10} 99Q{side * 13 - 11} 84 {side * 13} 84Q{side * 13 + 13} 84 {side * 13 + 13} 99Z",
            shoes,
        )
        for side in (-1, 1)
    )
    body = path("M-31 -12Q-31 -32 -12 -33L12 -33Q31 -32 31 -12L28 46L-28 46Z", shirt)
    if "dress" in paint:
        low = "".join(
            line(f"M{side * 11} 50L{side * 12} 88", skin, 11) + oval(side * 13, 94, 12, 6, shoes)
            for side in (-1, 1)
        )
        body = path(
            "M-29 -12Q-29 -32 -12 -33L12 -33Q29 -32 29 -12L26 14L44 62Q0 74 -44 62L-26 14Z", paint["dress"]
        )
    neck = path("M-9 -42L9 -42L9 -31Q0 -22 -9 -31Z", shade(skin, "-"))
    if "apron" in paint:
        body += path("M-14 -14L14 -14L15 8L25 12L25 54L-25 54L-25 12L-15 8Z", paint["apron"]) + line(
            "M-14 -14L-15 -32M14 -14L15 -32", paint["apron"], 4
        )
    if "coat" in paint:
        body += path("M-31 -12Q-31 -32 -12 -33L-4 -33L-7 52L-31 52Z", paint["coat"]) + path(
            "M31 -12Q31 -32 12 -33L4 -33L7 52L31 52Z", paint["coat"]
        )
    if "tie" in paint:
        body += path("M-9 -34L0 -26L9 -34L6 -22L-6 -22Z", "#FFFFFF") + path(
            "M-4 -26L4 -26L7 8L0 17L-7 8Z", paint["tie"]
        )

    x, y = dx, -62 + dy * 0.4
    back, top = "", ""
    if style == "long":
        back = path(
            "M-37 -62Q-39 -103 0 -103Q39 -103 37 -62L42 -20Q30 -10 16 -18L-16 -18Q-30 -10 -42 -20Z", hair
        )
    if style == "bun":
        back = f'<circle cx="0" cy="-106" r="14" fill="{hair}"/>'
    if style == "curly":
        back = "".join(
            f'<circle cx="{33 * math.cos(a):.1f}" cy="{-72 + 29 * math.sin(a):.1f}" r="14" fill="{hair}"/>'
            for a in (math.pi * (0.95 + 1.1 * k / 6) for k in range(7))
        )
    if style in ("short", "long", "bun", "curly"):
        top = path(
            f"M-33.500 -58Q-37 -98 0 -99Q37 -98 33.500 -58Q31 -76 {20 + dx} -86Q{-4 + dx} -79 {-22 + dx} -86Q-32 -76 -33.500 -58Z",
            hair,
        )
    elif style in ("cap", "hat", "beanie", "helmet"):
        top = path("M-34 -72Q-34 -102 0 -103Q34 -102 34 -72Z", hair)
        if style == "cap":
            top += path(
                f"M{-25 + dx * 2} -79Q{dx * 3} -88 {25 + dx * 2} -79Q{22 + dx * 3} -70 {dx * 4} -72Q{-22 + dx * 3} -70 {-25 + dx * 2} -79Z",
                shade(hair, "-"),
            )
        elif style == "hat":
            top = path("M-27 -80L-24 -112Q0 -106 24 -112L27 -80Z", hair) + oval(
                0, -79, 50, 7.5, shade(hair, "-")
            )
        elif style == "beanie":
            top += f'<rect x="-35" y="-81" width="70" height="13" rx="6" fill="{shade(hair, "-")}"/>'
    elif style == "spiky":
        top = path(
            "M-33 -62L-42 -86L-27 -84L-26 -106L-10 -92L2 -112L13 -92L29 -104L28 -83L42 -84L33 -62Q24 -78 0 -78Q-24 -78 -33 -62Z",
            hair,
        )
    head = "".join(oval(side * 32, -59, 6, 8, shade(skin, "-")) for side in (-1, 1)) + oval(
        0, -62, 32, 34, skin
    )
    blush = "#" + "".join(f"{round(a * 0.72 + b * 0.28):02x}" for a, b in zip(rgb(skin), (232, 84, 70)))
    look = (
        "".join(oval(x + side * 19, y + 10, 5.5, 3.6, blush, 'class="plain"') for side in (-1, 1))
        if mood in ("happy", "smug", "neutral", "talking")
        else ""
    )
    for side in (-1, 1):
        ex = x + side * 11.5
        if mood in ("scared", "surprised"):
            look += oval(ex, y, 7.2, 8, "#FFFFFF", 'class="plain"') + oval(
                ex, y + 1, 3, 3.4, dark, 'class="plain"'
            )
        elif mood == "sleepy":
            look += line(f"M{ex - 5} {y + 1}Q{ex} {y + 5} {ex + 5} {y + 1}", dark, 2.6, 'class="plain"')
        else:
            look += oval(ex, y, 3.7, 4.8 * (0.65 if mood == "smug" else 1), dark, 'class="plain"')
        inner, outer = {
            "angry": (5, -3),
            "sad": (-4, 3),
            "scared": (-4, 2),
            "smug": (0, -4 if side > 0 else 1),
        }.get(mood, (0, 0))
        up = {"surprised": -5, "scared": -4, "angry": 2}.get(mood, 0) - 12
        look += line(
            f"M{ex - side * 5.5} {y + up + inner}Q{ex} {y + up - 2} {ex + side * 6} {y + up + outer}",
            shade(hair, "-") if style != "none" else dark,
            3.4,
            'class="plain"',
        )
    look += path(
        f"M{x - 1} {y + 2}Q{x + 5 + dx * 0.3} {y + 9} {x - 1} {y + 9.5}Z", shade(skin, "-"), 'class="plain"'
    )
    m = y + 17
    look += {
        "happy": path(f"M{x - 11} {m - 1}Q{x} {m + 2} {x + 11} {m - 1}Q{x + 9} {m + 11} {x} {m + 11}Q{x - 9} {m + 11} {x - 11} {m - 1}Z", "#7A231C", 'class="plain"') + path(f"M{x - 9} {m}Q{x} {m + 2} {x + 9} {m}L{x + 7.5} {m + 3.5}L{x - 7.5} {m + 3.5}Z", "#FFFFFF", 'class="plain"'),
        "sad": line(f"M{x - 8} {m + 5}Q{x} {m - 2} {x + 8} {m + 5}", dark, 2.8, 'class="plain"'),
        "angry": line(f"M{x - 8} {m + 4}Q{x} {m - 1} {x + 8} {m + 4}", dark, 3, 'class="plain"'),
        "scared": oval(x, m + 4, 6.5, 7.5, "#7A231C", 'class="plain"'),
        "surprised": oval(x, m + 4, 5.5, 7, "#7A231C", 'class="plain"'),
        "talking": oval(x, m + 3, 8, 5.5, "#7A231C", 'class="plain"'),
        "smug": line(f"M{x - 7} {m + 3}Q{x + 2} {m + 5} {x + 9} {m - 2}", dark, 2.8, 'class="plain"'),
    }.get(mood, line(f"M{x - 7} {m + 1}Q{x} {m + 4.5} {x + 7} {m + 1}", dark, 2.8, 'class="plain"'))  # fmt: skip
    if "beard" in extras or style == "beard":
        head += path(
            f"M-32 -60Q-33 -24 0 -21Q33 -24 32 -60Q26 -46 {12 + dx} -48Q{dx} -52 {-12 + dx} -48Q-26 -46 -32 -60Z",
            hair,
        )
    if "mustache" in extras:
        look += path(
            f"M{x} {m - 4}Q{x + 8} {m - 7} {x + 13} {m + 1}Q{x + 5} {m + 2} {x} {m - 1}Q{x - 5} {m + 2} {x - 13} {m + 1}Q{x - 8} {m - 7} {x} {m - 4}Z",
            hair,
            'class="plain"',
        )
    if "glasses" in extras:
        look += "".join(
            f'<circle class="plain" cx="{x + side * 11.5}" cy="{y}" r="9.500" fill="none" stroke="{dark}" stroke-width="2.600"/>'
            for side in (-1, 1)
        ) + line(f"M{x - 2} {y}L{x + 2} {y}", dark, 2.6, 'class="plain"')
    if "sunglasses" in extras:
        look += path(
            f"M{x - 23} {y - 6}L{x + 23} {y - 6}L{x + 20} {y + 7}L{x + 4} {y + 7}L{x} {y - 1}L{x - 4} {y + 7}L{x - 20} {y + 7}Z",
            dark,
            'class="plain"',
        )
    whole = f"{back}{behind}{low if not near else ''}{neck}{body}{front}{head}{look}{top}"
    return f'<g transform="translate(0 112) scale(1.9)">{whole}</g>' if near else whole


# ---------------------------------------------------------------- pieces and pictures


class Piece:
    """One shape, one word or one group that belongs together."""

    def __init__(self, svg: Element, one: Element, chain: list[dict], paints: dict) -> None:
        self.svg, self.tag = svg, one.tag
        self.kind = {"text": "text", "g": "group"}.get(one.tag, "shape")
        self.classes = set(str(one.get("class", "")).split()).union(
            *(str(a.get("class", "")).split() for a in chain)
        )
        made = numpy.eye(3)
        for about in [*chain, one.attrib]:
            made = made @ matrix(about.get("transform", ""))
        self.scale = max(0.001, math.sqrt(abs(float(numpy.linalg.det(made[:2, :2])))))
        self.fill, self.stroke = paints.get("fill", "#000000"), paints.get("stroke", "none")
        self.letters = float(one.get("font-size", 60)) * self.scale if one.tag == "text" else 0.0
        self.box: tuple[float, float, float, float] | None = None

    @property
    def small(self) -> float:
        return min(self.box[2] - self.box[0], self.box[3] - self.box[1]) if self.box else 0.0


HEIRS = ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "fill-opacity", "stroke-opacity",
         "font-size", "text-anchor", "letter-spacing", "fill-rule")  # fmt: skip


def pieces(parts: list[Element], chain: list[dict] | None = None, paints: dict | None = None) -> list[Piece]:
    """Every shape on its own, so each can get its own edge and its own shadow."""
    found, chain, paints = [], chain or [], paints or {}
    for one in parts:
        own = paints | {key: one.get(key) for key in HEIRS if one.get(key)}
        whole = (
            one.get("opacity")
            or one.get("mask")
            or one.get("clip-path")
            or "one" in str(one.get("class", ""))
        )
        if one.tag == "g" and not whole:
            found += pieces(list(one), [*chain, {k: v for k, v in one.attrib.items() if k not in HEIRS}], own)
            continue
        alone = copy.deepcopy(one)
        for key, value in own.items():
            alone.attrib.setdefault(key, value)
        for about in reversed(chain):
            holder = Element("g", {k: v for k, v in about.items() if k == "transform"})
            holder.append(alone)
            alone = holder
        found.append(Piece(alone, one, chain, own))
    return found


def fewer(found: list[Piece], most: int) -> list[Piece]:
    """Very many small shapes are drawn together, in the same order."""
    if len(found) <= most:
        return found
    each, made = math.ceil(len(found) / most), []
    for k in range(0, len(found), each):
        some = found[k : k + each]
        group = Element("g")
        group.extend(piece.svg for piece in some)
        made.append(Piece(group, group, [], {"fill": some[0].fill}))
        made[-1].classes = some[0].classes
    return made


def only(svg: Element, what: str, ink: str = "", thick: float = 0.0) -> Element:
    """The same shape as only its color or only its line."""
    made = copy.deepcopy(svg)
    for one in made.iter():
        if one.tag == "g":
            for key in ("fill", "stroke"):
                one.attrib.pop(key, None)
        elif one.tag in SHAPES:
            if what == "fill":
                one.set("stroke", "none")
            else:
                if one.get("stroke", "none") == "none" and one.get("fill") != "none":
                    one.set("stroke", ink)
                    one.set("stroke-width", f"{thick:.3f}")
                    one.set("stroke-linejoin", "round")
                    one.set("stroke-linecap", "round")
                one.set("fill", "none")
    return made


class Camera:
    """Turns SVG into numbers. Colors are already multiplied with how solid they are, from 0 to 1, blue first."""

    def __init__(self, drawing: Drawing, scale: float) -> None:
        import resvg_py

        self.tool, self.drawing, self.scale = resvg_py, drawing, scale
        self.fonts = [str(HERE / "fonts" / name) for name in FONTS.values()]

    def shades(self, inside: str) -> str:
        found, seen, todo = [], set(), re.findall(r"url\(#([\w-]+)\)", inside)
        while todo and len(seen) < 60:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            if name in self.drawing.patterns:
                found.append(self.drawing.patterns[name])
            elif name in self.drawing.shades:
                text = ElementTree.tostring(self.drawing.shades[name], encoding="unicode")
                found.append(text)
                todo += re.findall(r"url\(#([\w-]+)\)", text)
        return "".join(found)

    def take(
        self,
        svg: Element,
        left: int,
        top: int,
        width: int,
        height: int,
        scale: float | None = None,
        crisp: bool = False,
    ) -> numpy.ndarray:
        """left, top, width and height are dots of the finished picture."""
        s = scale or self.scale
        inside = ElementTree.tostring(svg, encoding="unicode")
        text = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{left / s:.4f} {top / s:.4f} {width / s:.4f} {height / s:.4f}" width="{width}" height="{height}"><defs>{self.shades(inside)}</defs>{inside}</svg>'
        ways = {"shape_rendering": "crisp_edges", "text_rendering": "optimize_speed"} if crisp else {}
        fonts = {"font_files": self.fonts} if "<text" in inside else {}
        try:
            made = self.tool.svg_to_bytes(svg_string=text, skip_system_fonts=True, **fonts, **ways)
        except (KeyboardInterrupt, SystemExit, MemoryError):
            raise
        except BaseException as problem:  # noqa: BLE001 - the renderer has its own kind of panic
            raise Unclear(f"this drawing can't be shown: {str(problem)[:80]}") from None
        picture = cv2.imdecode(numpy.frombuffer(bytes(made), numpy.uint8), cv2.IMREAD_UNCHANGED)
        picture = picture.astype(numpy.float32) / 255
        picture[..., :3] *= picture[..., 3:]
        return picture

    def find(self, piece: Piece, room: tuple[float, float, float, float]) -> None:
        """Where a piece is, from a tiny picture of it."""
        tiny = 0.1
        left, top = math.floor(room[0] * tiny), math.floor(room[1] * tiny)
        width, height = math.ceil(room[2] * tiny) - left, math.ceil(room[3] * tiny) - top
        seen = self.take(piece.svg, left, top, width, height, tiny)[..., 3] > 0
        if seen.any():
            rows, columns = numpy.flatnonzero(seen.any(axis=1)), numpy.flatnonzero(seen.any(axis=0))
            piece.box = (
                (left + columns[0]) / tiny,
                (top + rows[0]) / tiny,
                (left + columns[-1] + 1) / tiny,
                (top + rows[-1] + 1) / tiny,
            )


class Sheet:
    """What is being put together. Pieces are laid on it one after the other."""

    def __init__(self, box: tuple[float, float, float, float], scale: float) -> None:
        self.left, self.top = math.floor(box[0] * scale), math.floor(box[1] * scale)
        self.width, self.height = (
            max(1, math.ceil(box[2] * scale) - self.left),
            max(1, math.ceil(box[3] * scale) - self.top),
        )
        self.picture = numpy.zeros((self.height, self.width, 4), numpy.float32)

    def lay(self, piece: numpy.ndarray, left: int, top: int, how: str = "over") -> None:
        x1, y1 = max(left, self.left), max(top, self.top)
        x2, y2 = (
            min(left + piece.shape[1], self.left + self.width),
            min(top + piece.shape[0], self.top + self.height),
        )
        if x1 >= x2 or y1 >= y2:
            return
        spot = self.picture[y1 - self.top : y2 - self.top, x1 - self.left : x2 - self.left]
        part = piece[y1 - top : y2 - top, x1 - left : x2 - left]
        solid = part[..., 3:]
        if how == "marker":  # like a real marker, what is under it stays readable
            color = part[..., :3] / numpy.maximum(solid, 1e-4)
            below = spot[..., 3:]
            spot[..., :3] = spot[..., :3] * (1 - solid + solid * color) + part[..., :3] * (1 - below)
            spot[..., 3:] = below + solid * (1 - below)
            return
        spot *= 1 - solid
        spot += part


# ---------------------------------------------------------------- grain, wobble and shadows


@lru_cache(maxsize=40)
def tile(kind: str, scale: float) -> numpy.ndarray:
    """One seamless square of unevenness, always the same, so a video never flickers."""
    side, dice = 768, numpy.random.default_rng(zlib.crc32(kind.encode()))
    raw = dice.standard_normal((side, side)).astype(numpy.float32)

    def soft(picture, across, down=None):
        room = min(side, int(4 * max(across, down or across)) + 2)
        big = numpy.pad(picture, room, mode="wrap")
        return cv2.GaussianBlur(big, (0, 0), across, sigmaY=down or across)[room:-room, room:-room]

    if kind == "fine":
        raw = soft(raw, 0.9)
    elif kind == "even":
        raw = soft(raw, 0.95) - soft(raw, 2.4)
    elif kind == "mottle":
        raw = soft(raw, 34) / 0.01 + soft(raw, 9) / 0.06
    elif kind.startswith("wobble"):
        raw = soft(raw, 30)
    elif kind.startswith("crawl"):
        raw = soft(raw, 7)
    elif kind == "streak":
        raw = soft(raw, 90, 1.7) / 0.05 + soft(raw, 40, 5) / 0.05
    elif kind == "rows":
        raw = soft(raw, 160, 1.0)
    elif kind == "fiber":
        raw = numpy.zeros((side, side), numpy.float32)
        for _ in range(900):
            x, y, a, long = (
                dice.uniform(0, side),
                dice.uniform(0, side),
                dice.uniform(0, math.pi),
                dice.uniform(8, 34),
            )
            bend, points = dice.normal(0, 0.5), []
            for _ in range(6):
                points.append((x, y))
                x, y, a = x + math.cos(a) * long / 5, y + math.sin(a) * long / 5, a + bend / 5
            for east in (-side, 0, side):
                for south in (-side, 0, side):
                    moved = (numpy.array([points]) + (east, south)).astype(numpy.int32)
                    if ((moved > -40) & (moved < side + 40)).all():
                        cv2.polylines(raw, moved, False, float(dice.choice([-1, 1])), 1, cv2.LINE_AA)
    raw = cv2.resize(
        raw,
        (max(8, round(side * scale)),) * 2,
        interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR,
    )
    if kind == "even":  # as many low as high numbers, from 0 to 1, for dots of grain
        ready = numpy.empty(raw.size, numpy.float32)
        ready[numpy.argsort(raw, axis=None)] = numpy.linspace(0, 1, raw.size, dtype=numpy.float32)
        return ready.reshape(raw.shape)
    return (raw - raw.mean()) / max(1e-6, raw.std())


def field(kind: str, like: numpy.ndarray, scale: float, seed: int = 0) -> numpy.ndarray:
    from_tile = tile(kind, scale)
    side = from_tile.shape[0]
    rows = (numpy.arange(like.shape[0]) + (seed * 7919) % side) % side
    columns = (numpy.arange(like.shape[1]) + (seed * 104729) % side) % side
    return from_tile[rows][:, columns]


def warped(picture: numpy.ndarray, far: float, scale: float, seed: int, crawl: float = 0.3) -> numpy.ndarray:
    """Nothing cut or drawn by hand has a perfect edge."""
    far *= scale
    high, across = picture.shape[:2]
    x, y = numpy.meshgrid(numpy.arange(across, dtype=numpy.float32), numpy.arange(high, dtype=numpy.float32))
    x += far * (field("wobble1", picture, scale, seed) + crawl * field("crawl1", picture, scale, seed))
    y += far * (field("wobble2", picture, scale, seed) + crawl * field("crawl2", picture, scale, seed))
    return cv2.remap(
        picture,
        x.astype(numpy.float32),
        y.astype(numpy.float32),
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
    )


def moved(picture: numpy.ndarray, x: float, y: float) -> numpy.ndarray:
    return cv2.warpAffine(
        picture,
        numpy.float32([[1, 0, x], [0, 1, y]]),
        (picture.shape[1], picture.shape[0]),
        borderMode=cv2.BORDER_CONSTANT,
    )


def blurred(picture: numpy.ndarray, far: float) -> numpy.ndarray:
    if far < 0.25:
        return picture
    if far > 5:  # wide and soft doesn't need every dot
        part = 2.5 / far
        size = (max(1, round(picture.shape[1] * part)), max(1, round(picture.shape[0] * part)))
        tiny = cv2.GaussianBlur(
            cv2.resize(picture, size, interpolation=cv2.INTER_AREA),
            (0, 0),
            2.5,
            borderType=cv2.BORDER_CONSTANT,
        )
        return cv2.resize(tiny, (picture.shape[1], picture.shape[0]), interpolation=cv2.INTER_LINEAR)
    return cv2.GaussianBlur(picture, (0, 0), far, borderType=cv2.BORDER_CONSTANT)


def dark(solid: numpy.ndarray, strong: float, color: tuple = (0.05, 0.07, 0.11)) -> numpy.ndarray:
    seen = solid * strong
    return numpy.dstack([seen * color[0], seen * color[1], seen * color[2], seen])


def smooth(low: float, high: float, x: numpy.ndarray) -> numpy.ndarray:
    t = numpy.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


class Finish:
    """What makes a look feel like the real thing."""

    def __init__(self, camera: Camera, seed: int) -> None:
        self.camera, self.s, self.seed = camera, camera.scale, seed
        self.look, self.ink = camera.drawing.look, camera.drawing.ink
        self.small = min(1.0, 0.45 + 0.55 * self.s)  # on a small picture the same grain would look like sand
        self.page = numpy.float32(rgb(camera.drawing.paper)[::-1]) / 255

    PADS = {"paper": 46, "hand_drawn": 16, "motion_graphics": 80, "story_cards": 60, "receipts": 60}

    def put(self, sheet: Sheet, piece: Piece, number: int) -> None:
        pad, s = self.PADS.get(self.look, 60 if "card" in piece.classes else 40), self.s
        left, top = math.floor((piece.box[0] - pad) * s), math.floor((piece.box[1] - pad) * s)
        left, top = max(left, sheet.left - math.ceil(pad * s)), max(top, sheet.top - math.ceil(pad * s))
        right = min(math.ceil((piece.box[2] + pad) * s), sheet.left + sheet.width + math.ceil(pad * s))
        low = min(math.ceil((piece.box[3] + pad) * s), sheet.top + sheet.height + math.ceil(pad * s))
        if right <= left or low <= top:
            return
        self.spot = (left, top, right - left, low - top)
        self.sheet, self.piece, self.number = sheet, piece, self.seed + 31 * number + 7
        if "marker" in piece.classes:
            picture = warped(self.take(), 1.6, s, self.number)
            picture *= (0.86 + 0.1 * numpy.clip(field("streak", picture, s, self.number), -1.4, 1.4))[
                ..., None
            ]
            self.lay(picture, how="marker")
        elif "card" in piece.classes and self.look != "paper":
            self.card()
        elif self.look in ("motion_graphics", "hand_drawn", "paper", "map_zoom"):
            getattr(self, self.look)()
        elif self.look in ("big_words", "kinetic"):
            self.printed()
        elif self.look == "receipts":
            (self.thermal if piece.kind == "text" or "ink" in piece.classes else self.cut)()
        elif piece.kind == "text" or "plain" in piece.classes:
            self.lay(self.take())
        else:
            self.shaded()

    def take(self, what: str = "", ink: str = "", thick: float = 0.0) -> numpy.ndarray:
        svg = only(self.piece.svg, what, ink, thick) if what else self.piece.svg
        return self.camera.take(svg, *self.spot)

    def lay(self, picture: numpy.ndarray, how: str = "over") -> None:
        self.sheet.lay(picture, self.spot[0], self.spot[1], how)

    # ------------------------------------------------------------ each look

    def paper(self) -> None:
        self.cut(3.0)

    def cut(self, far: float = 1.8) -> None:
        """Cut from paper with scissors: grain, a lit edge, a dark edge, and a shadow on what is below."""
        s, piece = self.s, self.piece
        size = piece.letters * 0.7 if piece.kind == "text" else piece.small
        k = max(0.12, min(1.0, size / 190))
        printed = piece.kind == "text" and piece.letters < 66
        picture = warped(self.take(), far * max(0.22, min(1.0, size / 150)), s, self.number)
        solid = picture[..., 3]
        tone = (
            1
            + 0.042 * self.small * field("fine", solid, s, self.number)
            + 0.02 * field("mottle", solid, s, self.number)
        )
        tone = tone + 0.05 * field("fiber", solid, s, self.number) * 0.4
        if not printed:
            edge = 1.7 * max(0.45, k)
            lit = numpy.clip(solid - moved(solid, edge * s, edge * s * 1.1), 0, 1)
            deep = numpy.clip(solid - moved(solid, -edge * s, -edge * s * 1.1), 0, 1)
            picture[..., :3] += (solid[..., None] - picture[..., :3]) * lit[..., None] * 0.42
            tone = tone * (1 - 0.3 * deep)
            wide_ = blurred(moved(solid, 9 * k * s, 15 * k * s), 13 * k * s)
            near = blurred(moved(solid, 2.4 * k * s, 4 * k * s), 3 * k * s)
            self.lay(dark(1 - (1 - wide_ * 0.3) * (1 - near * 0.42), 1.0))
        picture[..., :3] = numpy.clip(picture[..., :3] * tone[..., None], 0, solid[..., None])
        self.lay(picture)

    def hand_drawn(self) -> None:
        """A marker for the color and a pen for the line. The color never fits the line exactly."""
        s, piece, n = self.s, self.piece, self.number
        if (
            piece.kind == "text"
            or "plain" in piece.classes
            or (piece.kind == "shape" and piece.fill == "none")
        ):
            self.pen(self.take(), 1.1 if piece.kind == "text" else 2.2)
            return
        size = piece.small
        color = self.take("fill")
        solid = warped(color, 2.2, s, n)[..., 3]
        under = numpy.dstack([solid * c for c in self.page] + [solid])
        self.lay(under)
        filled = warped(
            moved(color, 4.5 * s * min(1, size / 120), -3.5 * s * min(1, size / 120)), 3.2, s, n + 5
        )
        strokes = field("streak", solid, s, n + 3)
        much = 0.86 + 0.075 * numpy.clip(strokes, -1.8, 1.6) + 0.02 * field("fine", solid, s, n)
        inner = blurred(filled[..., 3], 7 * s)
        much = much + 0.12 * (1 - smooth(0.55, 0.98, inner))
        self.lay(filled * numpy.clip(much, 0.3, 1)[..., None])
        if size >= 22 and not (piece.fill.startswith("#") and light(piece.fill) < 0.22):
            thick = max(3.6, min(8.5, 2.9 + size * 0.016))
            self.pen(self.take("line", self.ink, thick / piece.scale), 2.2)

    def pen(self, picture: numpy.ndarray, far: float) -> None:
        s, n = self.s, self.number
        line = warped(picture, far, s, n, 0.35)
        solid = line[..., 3]
        rough = (
            blurred(solid, 0.9 * s)
            + 0.1 * field("crawl1", solid, s, n + 11) * (solid > 0.01)
            + 0.05 * field("fine", solid, s, n)
        )
        kept = smooth(0.3, 0.62, rough) if s > 0.6 else numpy.clip(rough * 1.25, 0, 1)
        dry = 1 - 0.3 * smooth(1.3, 2.4, field("streak", solid, s, n + 2))
        self.lay(line / numpy.maximum(solid, 1e-4)[..., None] * (kept * dry * (solid > 0.004))[..., None])

    def printed(self) -> None:
        """Ink pressed on paper, with a few spots that didn't take it. Deep letters get a solid side."""
        s, piece = self.s, self.piece
        picture = self.take()
        solid = picture[..., 3]
        big = piece.kind == "text" and piece.letters > 150
        if "deep" in piece.classes or (self.look == "kinetic" and big and "plain" not in piece.classes):
            far, side, step = 0.07 * (piece.letters or 260) * s, solid, 1.0
            while step < far:
                side = numpy.maximum(side, moved(side, min(step, far - step + 1), min(step, far - step + 1)))
                step *= 2
            own = piece.fill if piece.fill.startswith("#") else self.ink
            behind = self.ink if light(own) > 0.5 else "#E2503A" if light(own) < 0.25 else shade(own, "--")
            color = numpy.float32(rgb(behind)[::-1]) / 255
            self.lay(numpy.dstack([side * c for c in color] + [side]))
        worn = field("fine", solid, s, self.number) + 0.5 * field("mottle", solid, s, self.number + 3)
        kept = 1 - (0.5 if piece.kind == "text" else 0.0) * smooth(2.25, 3.1, worn)
        picture[..., :3] *= (
            1 + 0.012 * field("mottle", solid, s, self.number) + 0.012 * field("fine", solid, s, 5)
        )[..., None]
        self.lay(numpy.clip(picture, 0, 1) * kept[..., None])

    def shaded(self) -> None:
        """Soft light from the top left. The shadow side is made of grain, or of fine lines like in an old book."""
        s, piece = self.s, self.piece
        picture = self.take()
        solid = picture[..., 3]
        if piece.small > 26 and piece.fill != "none":
            left, top, right, low = (v * s for v in piece.box)
            x = (numpy.arange(self.spot[2], dtype=numpy.float32) + self.spot[0] - left) / max(
                1.0, right - left
            )
            y = (numpy.arange(self.spot[3], dtype=numpy.float32) + self.spot[1] - top) / max(1.0, low - top)
            way = 0.42 * x[None, :] + 0.58 * y[:, None]
            strong = min(1.0, piece.small / 110)
            if self.look == "slideshow":
                gap = max(4.4, 11.0 * s)
                rows = (numpy.arange(self.spot[3], dtype=numpy.float32) + self.spot[1])[:, None]
                columns = (numpy.arange(self.spot[2], dtype=numpy.float32) + self.spot[0])[None, :]
                run = (
                    rows
                    + 0.5 * columns
                    + 16 * s * numpy.sin(columns / (70 * s))
                    + 2 * s * field("wobble1", solid, s, 3)
                ) / gap
                line = numpy.abs((run % 1) - 0.5) * 2
                shadow = smooth(0.5, 1.05, way) * 0.85
                soft = max(0.12, 0.8 / gap)
                on = numpy.clip((shadow - line) / soft + 0.5, 0, 1) * (shadow > 0.02) * 0.42 * strong
            else:
                on = (
                    numpy.clip(
                        (smooth(0.4, 1.15, way) * 0.85 - field("even", solid, s, self.number)) * 9, 0, 1
                    )
                    * 0.32
                    * strong
                )
                bright = (
                    numpy.clip(
                        (smooth(0.5, -0.1, way) * 0.6 - field("even", solid, s, self.number + 9)) * 9, 0, 1
                    )
                    * 0.22
                    * strong
                )
                picture[..., :3] += (solid[..., None] - picture[..., :3]) * bright[..., None]
            picture[..., :3] *= 1 - on[..., None] * numpy.float32([0.62, 0.95, 1.0])
        self.lay(picture)

    def card(self) -> None:
        """A card, a bubble or a printed page: clean, with a soft shadow. A receipt also bends a little."""
        s = self.s
        picture = self.take()
        if "curl" in self.piece.classes:
            picture = warped(picture, 1.2, s, self.number)
        solid = picture[..., 3]
        shadow = 1 - (1 - 0.26 * blurred(moved(solid, 4 * s, 16 * s), 20 * s)) * (
            1 - 0.24 * blurred(moved(solid, 1 * s, 4 * s), 4 * s)
        )
        self.lay(dark(shadow, 1.0))
        tone = (
            1 + 0.012 * field("fine", solid, s, self.number) + 0.008 * field("mottle", solid, s, self.number)
        )
        if "curl" in self.piece.classes:
            left, top, right, low = (v * s for v in self.piece.box)
            y = (numpy.arange(self.spot[3], dtype=numpy.float32) + self.spot[1] - top) / max(1.0, low - top)
            x = (numpy.arange(self.spot[2], dtype=numpy.float32) + self.spot[0] - left) / max(
                1.0, right - left
            )
            bend = (
                0.05 * numpy.sin(y * 7.2 + 0.6)[:, None]
                - 0.13 * smooth(0.86, 1.0, y)[:, None]
                - 0.06 * smooth(0.9, 1.0, x)[None, :]
            )
            creases = sum(0.05 * numpy.exp(-(((y - at) * (low - top) / (3 * s)) ** 2)) for at in (0.34, 0.67))
            tone = tone + bend - creases[:, None]
        picture[..., :3] = numpy.clip(picture[..., :3] * tone[..., None], 0, solid[..., None])
        self.lay(picture)

    def thermal(self) -> None:
        """A cheap printer: rows that are a bit weaker, and tiny gaps."""
        picture = self.take()
        solid = picture[..., 3]
        much = 0.09 if self.piece.letters < 110 else 0.03
        weak = (
            0.93
            + much * numpy.clip(field("rows", solid, self.s, self.number), -2, 1)
            + 0.05 * field("fine", solid, self.s, 3)
        )
        self.lay(warped(picture, 0.6, self.s, self.number) * numpy.clip(weak, 0.35, 1)[..., None])

    def motion_graphics(self) -> None:
        """Lines that shine on a dark field."""
        s, piece = self.s, self.piece
        picture = self.take()
        lines = piece.kind == "shape" and piece.fill == "none"
        if (lines or "glow" in piece.classes) and "plain" not in piece.classes:
            big = 0.55 if lines else 0.4
            self.lay(blurred(picture, 26 * s) * big)
            self.lay(blurred(picture, 8 * s) * big)
        elif piece.kind == "shape" and piece.small > 40:
            solid = picture[..., 3]
            lit = numpy.clip(solid - moved(solid, 0, 2.4 * s), 0, 1)
            picture[..., :3] += (solid[..., None] - picture[..., :3]) * lit[..., None] * 0.35
            rows = numpy.linspace(1.07, 0.88, picture.shape[0], dtype=numpy.float32)[:, None, None]
            picture[..., :3] = numpy.clip(picture[..., :3] * rows, 0, solid[..., None])
        self.lay(picture)
        if lines and "plain" not in piece.classes:  # the bright core of the line
            solid = picture[..., 3]
            core = smooth(0.7, 1.0, blurred(solid, 2.2 * s))
            self.lay(numpy.dstack([core * 0.5] * 4))

    def map_zoom(self) -> None:
        """Printed on paper: a darker edge along the coast, and lighter water next to it."""
        s, piece = self.s, self.piece
        if "land" not in piece.classes:
            if piece.kind == "text" or "plain" in piece.classes:
                self.lay(self.take())
            else:
                self.cut(1.0)
            return
        picture = warped(self.take(), 0.9, s, self.number)
        solid = picture[..., 3]
        near = blurred(solid, 11 * s)
        water = numpy.clip(near * 1.6, 0, 1) * 0.42
        self.lay(numpy.dstack([water] * 4))
        self.lay(dark(blurred(moved(solid, 1.5 * s, 3 * s), 3 * s), 0.3))
        inner = solid * (1 - smooth(0.45, 1.0, near))
        tone = 1 - 0.17 * inner + 0.022 * field("fine", solid, s, 1) + 0.028 * field("mottle", solid, s, 2)
        picture[..., :3] = numpy.clip(picture[..., :3] * tone[..., None], 0, solid[..., None])
        self.lay(picture)

    # ------------------------------------------------------------ what is behind everything

    def ground(self, sheet: Sheet, color: str) -> None:
        """The empty table, page or wall."""
        solid = numpy.ones((sheet.height, sheet.width), numpy.float32)
        page = self.look in ("paper", "hand_drawn", "receipts", "slideshow", "map_zoom")
        tone = 1 + (0.018 if page else 0.01) * self.small * field("fine", solid, self.s, 5)
        dice = numpy.random.default_rng(11)
        for cells, much in (
            (3, 0.012),
            (9, 0.007),
            (30, 0.005),
        ):  # uneven, and never the same twice on one picture
            rough = dice.standard_normal((cells * 2, cells * 2)).astype(numpy.float32)
            tone = tone + much * (1 if page else 0.6) * cv2.resize(
                rough, (sheet.width, sheet.height), interpolation=cv2.INTER_CUBIC
            )
        if page:
            tone = tone + 0.009 * field("fiber", solid, self.s, 5)
        for k, part in enumerate(rgb(color)[::-1]):
            sheet.picture[..., k] = numpy.clip(part / 255 * tone, 0, 1)
        sheet.picture[..., 3] = 1

    def light(self, picture: numpy.ndarray) -> numpy.ndarray:
        """A little darker at the corners, a little lighter where the lamp is."""
        high, across = picture.shape[:2]
        y, x = numpy.mgrid[0:high, 0:across].astype(numpy.float32)
        x, y = x / across - 0.46, (y / high - 0.42) * 0.9
        far = smooth(0.18, 0.8, numpy.sqrt(x * x + y * y))
        much = {
            "motion_graphics": 0.5,
            "big_words": 0.07,
            "kinetic": 0.09,
            "receipts": 0.34,
            "hand_drawn": 0.1,
        }.get(self.look, 0.18)
        picture[..., :3] *= (1 - much * far)[..., None]
        if self.look == "map_zoom":  # folded once in every direction
            for at, across_ in ((0.5, False), (0.34, True), (0.67, True)):
                spot = (
                    numpy.arange(high if across_ else across, dtype=numpy.float32)
                    - at * (high if across_ else across)
                ) / self.s
                fold = (
                    1
                    - 0.13 * numpy.exp(-((spot / 2.6) ** 2))
                    + 0.05 * numpy.exp(-(((spot - 9) / 9) ** 2))
                    - 0.035 * numpy.exp(-(((spot + 14) / 18) ** 2))
                )
                picture[..., :3] *= fold[:, None, None] if across_ else fold[None, :, None]
        return numpy.clip(picture, 0, 1)


# ---------------------------------------------------------------- one shot


class Shot:
    """Draws the background and every layer of one shot."""

    def __init__(self, drawing: Drawing, shot: dict, width: int, height: int) -> None:
        self.drawing, self.shot, self.width, self.height = drawing, shot, width, height
        self.scale = width / drawing.wide
        if abs(self.scale - height / drawing.high) > 0.02 * self.scale:
            raise ValueError(
                f"{width}x{height} does not have the shape of the drawing, {drawing.wide}x{drawing.high}"
            )
        self.camera = Camera(drawing, self.scale)
        self.finish = Finish(self.camera, 0)
        self.whole = (0.0, 0.0, float(drawing.wide), float(drawing.high))
        self.pixel = max(1, round(8 * self.scale)) if drawing.look == "pixel_game" else 0

    def parts(self, svg: object, stand: str = "") -> list[Piece]:
        made = self.drawing.clean(read(svg))
        if stand:
            for one in made:
                one.set("transform", f"{stand} {one.get('transform', '')}".strip())
        return fewer(pieces(made), MOST["pieces"])

    def base(self) -> numpy.ndarray:
        drawing = self.drawing
        color, back = drawing.paper, self.shot.get("back") or ""
        flat = re.fullmatch(r"\s*(#[0-9a-fA-F]{6})\s*", str(back))
        # Cut paper has uneven edges. A little bigger than the picture, they are never seen at its side.
        more = 0.02 if drawing.look == "paper" else 0
        stand = f"translate({-more / 2 * drawing.wide:.2f} {-more / 2 * drawing.high:.2f}) scale({1 + more})"
        parts = [] if flat else self.parts(back, stand if more else "")
        if flat:
            color = flat.group(1)
        self.where(parts, self.whole)
        self.words = self.said(parts)
        if parts and parts[0].tag == "rect" and parts[0].fill.startswith("#") and self.fills(parts[0]):
            color = parts.pop(0).fill  # a plain first sheet is the table itself
        if self.pixel:
            return self.blocks(parts, self.whole, color)[0][..., :3]
        sheet = Sheet(self.whole, self.scale)
        self.finish.ground(sheet, color)
        for number, piece in enumerate(parts):
            if piece.box:
                self.finish.put(sheet, piece, number)
        made = self.finish.light(sheet.picture[: self.height, : self.width])
        return (
            cv2.resize(made, (self.width, self.height))[..., :3]
            if made.shape[:2] != (self.height, self.width)
            else made[..., :3]
        )

    def said(self, parts: list[Piece]) -> list[list[int]]:
        """Where words stand, so that a closer view never cuts through one."""
        return [
            [round(edge * self.scale) for edge in piece.box]
            for piece in parts
            if piece.kind == "text" and piece.box
        ]

    def fills(self, piece: Piece) -> bool:
        x1, y1, x2, y2 = piece.box or (1, 1, 0, 0)
        return x1 <= 10 and y1 <= 10 and x2 >= self.drawing.wide - 10 and y2 >= self.drawing.high - 10

    def where(self, parts: list[Piece], room: tuple) -> None:
        for piece in parts:
            self.camera.find(piece, room)

    def layer(self, one: dict, number: int) -> tuple[numpy.ndarray, int, int] | None:
        """One layer as a cut out picture, and where its top left corner is."""
        drawing = self.drawing
        x, y = numbers(
            " ".join(str(n) for n in one["at"]) if isinstance(one.get("at"), list) else one.get("at"),
            2,
            (drawing.wide / 2, drawing.high * 0.42),
        )
        size = max(0.02, min(40.0, numbers(one.get("size"), 1, (1,))[0]))
        turn = numbers(one.get("turn"), 1, (0,))[0]
        parts = self.parts(
            one.get("svg"), f"translate({short(x)} {short(y)}) rotate({short(turn)}) scale({size:.4f})"
        )
        more = 0.4
        self.where(
            parts,
            (
                -more * drawing.wide,
                -more * drawing.high,
                (1 + more) * drawing.wide,
                (1 + more) * drawing.high,
            ),
        )
        parts = [piece for piece in parts if piece.box]
        if not parts:
            return None
        parts = self.inside(parts)
        self.words = self.said(parts)
        pad = (
            0
            if self.pixel
            else Finish.PADS.get(drawing.look, 60 if any("card" in p.classes for p in parts) else 40)
        )
        box = (min(p.box[0] for p in parts) - pad, min(p.box[1] for p in parts) - pad)
        box += (max(p.box[2] for p in parts) + pad, max(p.box[3] for p in parts) + pad)
        if self.pixel:
            return self.trimmed(*self.blocks(parts, box))
        sheet = Sheet(box, self.scale)
        self.finish.seed = 1000 * (number + 1)
        for k, piece in enumerate(parts):
            self.finish.put(sheet, piece, k)
        return self.trimmed(sheet.picture, sheet.left, sheet.top)

    def inside(self, parts: list[Piece]) -> list[Piece]:
        """Words that would be cut by the edge of the picture bring their layer back in."""
        said, room = [piece.box for piece in parts if piece.kind == "text"], 26
        if not said:
            return parts
        away = []
        for low, high, most in (
            (min(b[0] for b in said), max(b[2] for b in said), self.drawing.wide),
            (min(b[1] for b in said), max(b[3] for b in said), self.drawing.high),
        ):
            fits = high - low <= most - 2 * room and high > 0 and low < most
            away.append((max(0, room - low) - max(0, high - most + room)) if fits else 0.0)
        if away == [0, 0]:
            return parts
        self.drawing.note(
            f"words were cut by the edge, so their layer moved by {short(away[0])} {short(away[1])}"
        )
        for piece in parts:
            holder = Element("g", {"transform": f"translate({away[0]:.2f} {away[1]:.2f})"})
            holder.append(piece.svg)
            piece.svg = holder
            piece.box = (
                piece.box[0] + away[0],
                piece.box[1] + away[1],
                piece.box[2] + away[0],
                piece.box[3] + away[1],
            )
        return parts

    @staticmethod
    def trimmed(picture: numpy.ndarray, left: int, top: int) -> tuple[numpy.ndarray, int, int] | None:
        seen = picture[..., 3] > 0.006
        if not seen.any():
            return None
        rows, columns = numpy.flatnonzero(seen.any(axis=1)), numpy.flatnonzero(seen.any(axis=0))
        y1, y2, x1, x2 = rows[0], rows[-1] + 1, columns[0], columns[-1] + 1
        room = 2
        made = cv2.copyMakeBorder(picture[y1:y2, x1:x2], room, room, room, room, cv2.BORDER_CONSTANT)
        return made, left + int(x1) - room, top + int(y1) - room

    def blocks(
        self, parts: list[Piece], box: tuple, color: str | None = None
    ) -> tuple[numpy.ndarray, int, int]:
        """Real pixels: drawn very small, few colors, a dark line around, then made bigger without blur."""
        cell = self.pixel
        tiny = self.scale / cell
        left, top = math.floor(box[0] * tiny) - 2, math.floor(box[1] * tiny) - 2
        if color:
            left = top = 0
        width, height = math.ceil(box[2] * tiny) + 2 - left, math.ceil(box[3] * tiny) + 2 - top
        if color:
            width, height = math.ceil(self.width / cell), math.ceil(self.height / cell)
        made = numpy.zeros((height, width, 4), numpy.float32)
        if color:
            made[..., :3], made[..., 3] = numpy.float32(rgb(color)[::-1]) / 255, 1
        rows, columns = numpy.mgrid[0:height, 0:width]
        checker = (rows + top + columns + left) % 2 == 0
        for piece in parts:
            if not piece.box:
                continue
            picture = self.camera.take(
                self.eight(piece.svg, cell), left, top, width, height, tiny, crisp=piece.kind != "text"
            )
            on = picture[..., 3] > 0.45
            colors = picture[..., :3] / numpy.maximum(picture[..., 3:], 1e-4)
            if piece.kind != "text" and 90 < piece.small < 700 and "plain" not in piece.classes:
                y1, y2 = piece.box[1] * tiny - top, piece.box[3] * tiny - top
                down = (rows - y1) / max(1, y2 - y1)
                colors = colors * numpy.where((down > 0.84) | ((down > 0.68) & checker), 0.8, 1.0)[..., None]
            if not color and piece.kind != "text" and "plain" not in piece.classes and piece.small > 60:
                around = (
                    cv2.dilate(on.astype(numpy.uint8), numpy.uint8([[0, 1, 0], [1, 1, 1], [0, 1, 0]])) > 0
                )
                made[around & ~on] = (*(numpy.float32(rgb(self.drawing.ink)[::-1]) / 255), 1)
            made[on, :3], made[on, 3] = numpy.round(colors[on] * 15) / 15, 1
        big = numpy.repeat(numpy.repeat(made, cell, axis=0), cell, axis=1)
        if color:
            return big[: self.height, : self.width], 0, 0
        return big, left * cell, top * cell

    def eight(self, svg: Element, cell: int) -> Element:
        """Pixel letters only look right at whole sizes."""
        made = copy.deepcopy(svg)
        for one in made.iter("text"):
            unit = 16 * cell / self.scale / 2
            size = max(unit, round(float(one.get("font-size", 60)) / unit) * unit)
            one.set("font-size", short(size))
        return made


def moves_of(shot: dict, names: set[str], swaps: set[str], drawing: Drawing) -> list[dict]:
    """The lines about moving, plus "wallet then wallet-open from 0.5"."""
    found, wrong = [], []
    for line in list(shot.get("moves") or [])[: language.MOST["moves"]]:
        change = re.fullmatch(
            r"\s*([\w#-]+)\s+then\s+([\w#-]+)(?:\s+(?:from|at)\s+([\d.]+))?.*", str(line).lower()
        )
        if change:
            start = min(0.98, max(0.02, numbers(change.group(3), 1, (0.5,))[0]))
            found.append(
                {
                    "id": change.group(1),
                    "do": "then",
                    "side": "left",
                    "numbers": [],
                    "from": start,
                    "to": min(1.0, start + 0.1),
                    "words": change.group(2),
                }
            )
        else:
            found += language.readable([line], language.move, 1, "moves", wrong)
    for words in wrong:
        drawing.note(words)
    kept = []
    for one in found:
        if one["id"] != "camera" and one["id"] not in names:
            drawing.note(f"nothing is called {one['id']}, so it can't move")
        elif one["do"] == "then" and one["words"] not in swaps:
            drawing.note(f"there is no other drawing called {one['words']}")
        else:
            kept.append(one)
    return kept


def named_well(name: object, seen: set[str]) -> str:
    clean = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").lower().strip()).strip("-")[:28]
    clean = clean if re.match(r"[a-z]", clean) else f"part-{clean}".strip("-")
    base, number = clean, 2
    while clean in seen:
        clean, number = f"{base}#{number}", number + 1
    seen.add(clean)
    return clean


def write(target: Path, picture: numpy.ndarray) -> None:
    """Straight colors, the way every program expects a PNG."""
    if picture.shape[2] == 4:
        picture = picture.copy()
        picture[..., :3] /= numpy.maximum(picture[..., 3:], 1e-4)
    if not cv2.imwrite(
        str(target),
        numpy.clip(picture * 255 + 0.5, 0, 255).astype(numpy.uint8),
        [cv2.IMWRITE_PNG_COMPRESSION, 3],
    ):
        raise OSError(f"{target.name} could not be written")


def layers(
    scene: dict, out: Path, width: int = 405, height: int = 720, only: list[int] | None = None
) -> list[str]:
    """Writes a folder for every shot, and gives back what could not be read."""
    drawing = Drawing(scene)
    shots = [
        shot for shot in list(scene.get("shots") or [])[: language.MOST["shots"]] if isinstance(shot, dict)
    ]
    for place, shot in enumerate(shots):
        number = counted(shot.get("number"), place + 1)
        if only and number not in only:
            continue
        drawing.where, drawing.count, drawing.groups = f"shot {number}", 0, 0
        folder = Path(out) / f"shot-{number}"
        folder.mkdir(parents=True, exist_ok=True)
        draw = Shot(drawing, shot, width, height)
        try:
            base = draw.base()
        except Unclear as problem:
            drawing.note(f"back: {problem}")
            draw = Shot(drawing, dict(shot, back=drawing.paper), width, height)
            base = draw.base()
        write(folder / "base.png", base)
        found = [{"file": "base.png", "kind": "base", "deep": round(1 + drawing.parallax * 0.8, 3)}]
        found[0]["words"] = draw.words
        asked = [one for one in list(shot.get("layers") or [])[: MOST["layers"]] if isinstance(one, dict)]
        seen: set[str] = set()
        names = [named_well(one.get("name"), seen) for one in asked]
        swaps = {
            re.sub(r"[^a-z0-9_-]+", "-", str(one.get("name", "")).lower()): one
            for one in shot.get("swaps") or []
            if isinstance(one, dict)
        }
        moves = moves_of(shot, set(names), set(swaps), drawing)
        for k, (name, one) in enumerate(zip(names, asked)):
            made = attempt(draw, one, k, name, drawing)
            if made is None:
                continue
            picture, left, top = made
            file = f"{k + 1:02d}-{name.replace('#', '-')}"
            write(folder / f"{file}.png", picture)
            high, across = picture.shape[:2]
            room = 0 if draw.pixel else round(Finish.PADS.get(drawing.look, 0) * draw.scale * 0.7)
            about = {"file": f"{file}.png", "id": name, "x": left, "y": top, "words": draw.words}
            about["foot"] = [left + across / 2, top + high - min(room, high // 4)]
            about["middle"] = [left + across / 2, top + high / 2]
            about |= {
                "meter": width / 3,
                "deep": round(1 - drawing.parallax * k / max(1, len(names) - 1 or 1), 3),
            }
            about |= {"right": [1, 0, 0], "up": [0, 0, 1], "shadow": None, "poses": []}
            for change in moves:
                if change["id"] == name and change["do"] == "then":
                    other = attempt(
                        draw,
                        {k: one.get(k) for k in ("at", "size", "turn")} | swaps[change["words"]],
                        k,
                        change["words"],
                        drawing,
                    )
                    if other:
                        about["words"] += draw.words
                        file = f"{k + 1:02d}-{name.replace('#', '-')}-then-{len(about['poses']) + 1}.png"
                        write(folder / file, other[0])
                        about["poses"].append(
                            {"file": file, "x": other[1], "y": other[2], "from": change["from"]}
                        )
            about["poses"].sort(key=lambda pose: pose["from"])
            found.append(about)
        moves = [
            one
            for one in moves
            if one["id"] == "camera" or any(layer.get("id") == one["id"] for layer in found)
        ]
        ready = {
            "number": number,
            "width": width,
            "height": height,
            "far": 1.0,
            "layers": found,
            "moves": moves,
        }
        (folder / "shot.json").write_text(json.dumps(ready, indent=1) + "\n", "utf-8")
    return drawing.notes


def attempt(
    draw: Shot, one: dict, number: int, name: str, drawing: Drawing
) -> tuple[numpy.ndarray, int, int] | None:
    try:
        made = draw.layer(one, number)
    except Unclear as problem:
        drawing.note(f"{name}: {problem}")
        return None
    if made is None:
        drawing.note(f"{name}: there is nothing to see")
    return made


def main() -> None:
    words = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words.add_argument("scene", type=Path)
    words.add_argument("command", choices=("layers", "still"))
    words.add_argument("rest", nargs="+", help="layers: a folder. still: the number of the shot and a PNG")
    words.add_argument("--size", default="")
    words.add_argument("--shots", default="")
    asked = words.parse_args()
    scene = json.loads(asked.scene.read_text("utf-8"))
    size = (
        [int(n) for n in asked.size.lower().split("x")]
        if asked.size
        else ([720, 405] if scene.get("wide") else [405, 720])
    )
    if asked.command == "layers":
        chosen = [int(n) for n in asked.shots.split(",") if n.strip()] or None
        notes = layers(scene, Path(asked.rest[0]), size[0], size[1], chosen)
    else:
        try:
            import moving
        except ImportError:
            from shared.build_kit import moving
        number, target = int(asked.rest[0]), Path(asked.rest[1])
        with tempfile.TemporaryDirectory() as folder:
            notes = layers(scene, Path(folder), size[0], size[1], [number])
            shot = moving.Shot(Path(folder) / f"shot-{number}")
            cv2.imwrite(str(target), shot.frame(moving.best(shot.moves), 2.5))
    for line in notes:
        print("NOTE", line)


if __name__ == "__main__":
    main()
