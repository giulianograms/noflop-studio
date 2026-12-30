#!/usr/bin/env python3
"""Captions that follow the voice, drawn into the picture.

    captions.py lines words.json lines.json --plan plan.json   puts the words into short lines and guesses a key word
    captions.py look lines.json 3.2 look.png --over picture.mp4   one frame to look at, at 3.2 seconds
    captions.py draw picture.mp4 lines.json captioned.mp4      draws them into the whole video
    captions.py listen voice.mp3 words.json                    finds the times in a recording of your own voice
    captions.py srt lines.json captions.srt                    the same lines as a normal caption file

words.json and captions.srt come with the storyboard. lines.json is yours to change: "key" is the place of the word in
the colored box, counted from 0, or null for none.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Stop  # noqa: E402

SMALL = set(
    "a an the of to in on at by for from with and or but so as is are was were be it its he she we they you i my "
    "your his her our their this that these those than then if not no just very into over about".split()
)
MOST, WIDEST = 3, 20


def bare(word):
    return re.sub(r"^\W+|\W+$", "", word.replace("’", "'")).lower()


def group(words, cuts):
    """A few words at a time. A line never ends on a small word and never runs over a new picture."""
    lines, start = [], 0
    while start < len(words):
        end = start + 1
        while end < len(words) and end - start < MOST:
            before, after = words[end - 1], words[end]
            if before["word"][-1] in ".!?,;:…" or after["at"] - before["until"] > 0.35:
                break
            if any(before["at"] + 0.15 < cut <= after["at"] + 0.02 for cut in cuts):
                break
            if len(" ".join(w["word"] for w in words[start : end + 1])) > WIDEST:
                break
            end += 1
        tail = words[end - 1]
        closed = end == len(words) or tail["word"][-1] in ".!?,;:…"
        while end - start > 1 and not closed and bare(words[end - 1]["word"]) in SMALL:
            end -= 1
        lines.append(words[start:end])
        start = end
    return lines


def key_of(line):
    """A guess: a number, or else the longest word that means something."""
    for place, word in enumerate(line):
        if re.search(r"\d", word):
            return place
    long = [(len(bare(w)), -i) for i, w in enumerate(line) if bare(w) not in SMALL and len(bare(w)) > 2]
    return -max(long)[1] if long else None


def lines_from(words, cuts=()):
    found = []
    groups = group(words, cuts)
    for number, one in enumerate(groups):
        at, end = one[0]["at"], one[-1]["until"]
        until = end + 0.4
        if number + 1 < len(groups):
            until = min(until, groups[number + 1][0]["at"])
        # Words that were said don't stay on over the next picture.
        until = min([until, *(cut for cut in cuts if end - 0.02 < cut < until)])
        until = max(until, at + 0.2)
        if number + 1 < len(groups):  # never two at once, however short the first one is
            until = min(until, groups[number + 1][0]["at"])
        said = [w["word"] for w in one]
        found.append({"at": round(at, 3), "until": round(until, 3), "words": said, "key": key_of(said)})
    return found


class Style:
    """One clean look: big narrow capitals, white with a dark edge, the key word in a colored box."""

    def __init__(self, width, height, color, place, font):
        from PIL import ImageColor, ImageFont

        self.width, self.height = width, height
        tall = height > width
        self.size = round(width * 0.112) if tall else round(height * 0.085)
        # Buttons and titles of the apps lie at the right and at the bottom, so the words keep away from them.
        self.widest = round(width * 0.72)
        middle = {"low": 0.70 if tall else 0.86, "middle": 0.5, "top": 0.2 if tall else 0.13}[place]
        self.strip = round(self.size * 2.0) // 2 * 2
        self.top = round(height * middle - self.strip / 2) // 2 * 2
        try:
            self.box = ImageColor.getrgb(color)[:3]
        except ValueError:
            raise Stop(f"{color} is no color. Use one like #F2C230.") from None
        light = 0.299 * self.box[0] + 0.587 * self.box[1] + 0.114 * self.box[2]
        self.on_box = (18, 17, 14) if light > 140 else (255, 255, 255)
        self.path = str(font)
        self.fonts = {}
        self.make = ImageFont

    def font(self, size):
        if size not in self.fonts:
            try:
                self.fonts[size] = self.make.truetype(self.path, size)
            except OSError:
                raise Stop(f"The font {self.path} can't be opened.") from None
        return self.fonts[size]

    def draw(self, line, grow=1.0):
        """The strip with one line on it, transparent everywhere else."""
        from PIL import Image, ImageDraw

        # People read captions without full stops and commas. A question mark or an exclamation mark says something.
        words = [str(word).upper().rstrip(".,;:…") or str(word) for word in line["words"]]
        if not words:
            return Image.new("RGBA", (self.width, self.strip))
        # A letter the font doesn't have comes out as an empty box, the same one every time.
        missing = bytes(self.font(self.size).getmask("\uffff"))
        for letter in set("".join(words)):
            if not letter.isspace() and bytes(self.font(self.size).getmask(letter)) == missing:
                raise Stop(f"This font has no {letter}. Pass a font of your language with --font.")
        key = line.get("key")
        key = key if isinstance(key, int) and 0 <= key < len(words) else None
        size = self.size
        while True:
            font, pad = self.font(size), round(size * 0.16)
            widths = [font.getlength(word) + (2 * pad if n == key else 0) for n, word in enumerate(words)]
            total = sum(widths) + size * 0.24 * (len(words) - 1)
            if total <= self.widest or size < 20:
                break
            size = max(19, int(size * self.widest / total))
        picture = Image.new("RGBA", (self.width, self.strip))
        pen, x, y = ImageDraw.Draw(picture), (self.width - total) / 2, self.strip / 2
        edge = max(2, round(size * 0.055))
        for number, word in enumerate(words):
            if number == key:
                box = (x, y - size * 0.56, x + widths[number], y + size * 0.56)
                pen.rounded_rectangle(box, radius=size * 0.12, fill=(*self.box, 255))
                pen.text((x + pad, y), word, font=font, fill=(*self.on_box, 255), anchor="lm")
            else:
                pen.text(
                    (x, y),
                    word,
                    font=font,
                    fill=(255, 255, 255, 255),
                    anchor="lm",
                    stroke_width=edge,
                    stroke_fill=(16, 15, 13, 235),
                )
            x += widths[number] + size * 0.24
        if grow != 1.0:
            small = picture.resize((round(self.width * grow), round(self.strip * grow)), Image.BICUBIC)
            picture = Image.new("RGBA", (self.width, self.strip))
            spot = ((self.width - small.width) // 2, (self.strip - small.height) // 2)
            if grow > 1:
                left, top = -spot[0], -spot[1]
                picture = small.crop((left, top, left + self.width, top + self.strip))
            else:
                picture.paste(small, spot)
        return picture


def read_lines(path):
    data = common.read(path)
    if not isinstance(data, list) or not all(isinstance(one, dict) and "words" in one for one in data):
        raise Stop(f"{path} is no list of caption lines. Make one with: captions.py lines words.json {path}")
    return sorted(data, key=lambda one: one["at"])


def shown(lines, now):
    for number, one in enumerate(lines):
        if one["at"] <= now < one["until"]:
            return number
    return None


POP = (0.9, 1.03)


def draw(form):
    lines = read_lines(form.lines)
    opened, facts = common.pictures(form.picture, form.fps)
    fps = facts["fps"] or form.fps
    style = Style(facts["width"], facts["height"], form.color, form.place, form.font)
    empty = bytes(style.width * style.strip * 4)
    ready = {}
    command = [common.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *opened]
    command += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{style.width}x{style.strip}"]
    command += ["-r", f"{fps:g}", "-i", "pipe:0", "-filter_complex"]
    command += [f"[0:v]setsar=1[a];[a][1:v]overlay=0:{style.top}:eof_action=pass,{common.TO_TV}[v]"]
    command += ["-map", "[v]", "-map", "0:a?", "-c:a", "copy", *common.h264(17)]
    command += [*common.COLORS, "-movflags", "+faststart", str(form.out)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as work:
        try:
            for frame in range(round(facts["seconds"] * fps)):
                now = (frame + 0.5) / fps
                number = shown(lines, now)
                if number is None:
                    work.stdin.write(empty)
                    continue
                # It pops in for two frames. The first line of the video is simply there.
                age = int((now - lines[number]["at"]) * fps)
                grow = POP[age] if number and age < len(POP) else 1.0
                if (number, grow) not in ready:
                    ready = {k: v for k, v in ready.items() if k[0] == number}
                    ready[number, grow] = style.draw(lines[number], grow).tobytes()
                work.stdin.write(ready[number, grow])
            work.stdin.close()
        except BrokenPipeError:
            pass
        said = work.stderr.read().decode("utf-8", "replace")
    if work.returncode:
        raise Stop(f"The captions could not be drawn. FFmpeg says: {said.strip()[-600:]}")
    print(f"{form.out} has {len(lines)} caption lines now.")


def look(form):
    """One frame. With --over it lies on the real picture, so you see what it hides."""
    from PIL import Image

    lines = read_lines(form.lines)
    number = shown(lines, form.at)
    if form.over:
        over = Path(form.over)
        if over.suffix.lower() in (".png", ".jpg", ".jpeg"):
            back = Image.open(over).convert("RGBA")
        else:
            opened, facts = common.pictures(over, form.fps)
            size = facts["width"], facts["height"]
            raw, _ = common.must(
                ["-ss", form.at, *opened, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"]
                if over.is_file()
                else [
                    *opened,
                    "-ss",
                    form.at,
                    "-frames:v",
                    "1",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgba",
                    "pipe:1",
                ],
                "This frame could not be read.",
            )
            if len(raw) < size[0] * size[1] * 4:
                raise Stop(f"The video has no picture at {form.at:g} seconds.")
            back = Image.frombytes("RGBA", size, raw[: size[0] * size[1] * 4])
    else:
        back = Image.new("RGBA", (1080, 1920), (90, 88, 82, 255))
    style = Style(back.width, back.height, form.color, form.place, form.font)
    if number is not None:
        back.alpha_composite(style.draw(lines[number]), (0, style.top))
    back.convert("RGB").save(form.out)
    said = " ".join(lines[number]["words"]) if number is not None else "no words"
    print(f"{form.out} shows {form.at:g} seconds with: {said}")


def listen(form):
    """On this computer only. Nothing is sent anywhere."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        setup = common.STUDIO / "setup.py"
        raise Stop(
            f"This needs one more program. Ask first, then: python3 {setup} --install --also listen"
        ) from None
    model = WhisperModel(form.model, device="cpu", compute_type="int8")
    parts, _ = model.transcribe(
        str(form.voice), language=form.language, word_timestamps=True, vad_filter=True
    )
    words = [
        {"word": w.word.strip(), "at": round(float(w.start), 3), "until": round(float(w.end), 3)}
        for part in parts
        for w in part.words or []
    ]
    if not words:
        raise Stop("There are no words in this recording.")
    Path(form.out).write_text(json.dumps({"words": words}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(
        f"{form.out} has {len(words)} words. Compare them with the script: names and numbers go wrong most often."
    )


def lines(form):
    words = common.words_of(form.words)
    cuts = [at for at, _ in common.shot_times(common.read(form.plan))] if form.plan else []
    found = lines_from(words, cuts)
    text = ",\n".join(" " + json.dumps(one, ensure_ascii=False) for one in found)
    Path(form.out).write_text(f"[\n{text}\n]\n", encoding="utf-8")
    print(f"{form.out} has {len(found)} lines. Read them once and set the key word of each line yourself.")


def srt(form):
    def stamp(at):
        rest, millis = divmod(round(at * 1000), 1000)
        return f"{rest // 3600:02}:{rest // 60 % 60:02}:{rest % 60:02},{millis:03}"

    found = [
        f"{n}\n{stamp(one['at'])} --> {stamp(one['until'])}\n{' '.join(one['words'])}\n"
        for n, one in enumerate(read_lines(form.lines), 1)
    ]
    Path(form.out).write_text("\n".join(found), encoding="utf-8")
    print(f"{form.out} has {len(found)} captions.")


def main():
    ask = argparse.ArgumentParser(description="Captions that follow the voice.")
    todo = ask.add_subparsers(dest="todo", required=True)

    def looks(part):
        part.add_argument(
            "--color", default="#F2C230", help="the box of the key word, best a color of your scene"
        )
        part.add_argument("--place", choices=("low", "middle", "top"), default="low")
        part.add_argument("--font", default=common.FONT)
        part.add_argument("--fps", type=float, default=24, help="only for a folder of pictures")

    one = todo.add_parser("lines")
    one.add_argument("words")
    one.add_argument("out")
    one.add_argument("--plan", help="plan.json, so no line runs over a new picture")
    one = todo.add_parser("draw")
    one.add_argument("picture")
    one.add_argument("lines")
    one.add_argument("out")
    looks(one)
    one = todo.add_parser("look")
    one.add_argument("lines")
    one.add_argument("at", type=float)
    one.add_argument("out")
    one.add_argument("--over", help="the video, the folder of pictures or one picture")
    looks(one)
    one = todo.add_parser("listen")
    one.add_argument("voice")
    one.add_argument("out")
    one.add_argument("--language", help="like en or es, if you know it")
    one.add_argument("--model", default="base")
    one = todo.add_parser("srt")
    one.add_argument("lines")
    one.add_argument("out")
    form = ask.parse_args()
    if form.todo in ("draw", "look", "listen"):
        common.own_python()
    if form.todo == "draw" and Path(form.picture).resolve() == Path(form.out).resolve():
        raise Stop("Give the new video another name, so the clean one stays.")
    {"lines": lines, "draw": draw, "look": look, "listen": listen, "srt": srt}[form.todo](form)


if __name__ == "__main__":
    common.whole(main)
