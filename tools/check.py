#!/usr/bin/env python3
"""Looks at the finished video like a careful friend and says in plain words what to fix.

    check.py final.mp4 --plan plan.json --lines lines.json --sheet sheet.jpg

It checks that the file is right, that there is sound, that nothing is black or stuck, that a new picture comes at
every time in the shot list, and that the captions say the words of the script. sheet.jpg shows one frame for every
picture and the last one, so look at it. It can't tell if the video is good. For that, send it to NoFlop.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

common.own_python()
import numpy as np  # noqa: E402

RATE = 12  # so many small frames in a second are enough to see a change


def clock(at):
    return f"{int(at // 60)}:{at % 60:04.1f}"


def small_frames(path, facts):
    """The whole video as small pictures."""
    tall = facts["height"] > facts["width"]
    width, height = (72, 128) if tall else (128, 72)
    raw, _ = common.must(
        [
            "-i",
            path,
            "-vf",
            f"fps={RATE},scale={width}:{height}:flags=area",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
        ]
        + ["pipe:1"],
        "The video can't be read to the end.",
    )
    size = width * height * 3
    count = len(raw) // size
    return (
        np.frombuffer(raw[: count * size], dtype=np.uint8).reshape(count, height, width, 3).astype(np.float32)
    )


def looks_like(facts, plan, kind):
    fixes = []
    size = re.match(r"(\d+)\D+(\d+)", (plan or {}).get("size", ""))
    wanted = (int(size[1]), int(size[2])) if size else (1920, 1080) if kind == "long" else (1080, 1920)
    if (facts["width"], facts["height"]) != wanted:
        fixes.append(
            f"The picture is {facts['width']}×{facts['height']}. Export it at {wanted[0]}×{wanted[1]}."
        )
    if facts["fps"] < 23.5 or facts["fps"] > 60.5:
        fixes.append(
            f"It runs at {facts['fps']:g} pictures a second. Export it at {(plan or {}).get('fps', 24)}."
        )
    if facts["video"] != "h264" or not facts["pixels"].endswith("420p"):
        fixes.append(
            "Some phones can't play this file. Export H.264 with yuv420p. mix.py does that on its own."
        )
    if plan and plan.get("duration"):
        more = facts["seconds"] - plan["duration"]
        if abs(more) > 0.25:
            fixes.append(
                f"It is {abs(more):.1f} seconds {'longer' if more > 0 else 'shorter'} than the plan. See what is "
                f"{'repeated or too slow' if more > 0 else 'missing'}."
            )
    return fixes


def sounds_like(path, facts, silent, optional):
    if silent:
        return (
            ["This video should be silent, but it has a sound track. Leave it out."] if facts["sound"] else []
        )
    if not facts["sound"]:
        return [] if optional else ["There is no sound. Put the voice on it with mix.py."]
    raw, _ = common.must(
        ["-i", path, "-vn", "-ac", "1", "-ar", 16000, "-f", "f32le", "pipe:1"], "The sound is broken."
    )
    sound = np.frombuffer(raw, dtype="<f4")
    if not len(sound) or np.abs(sound).max() < 0.01:
        return ["The sound track is empty. Put the voice on it with mix.py."]
    fixes = []
    if np.mean(np.abs(sound) > 0.997) > 0.0005:
        fixes.append("The sound is so loud that it crackles. Mix it again with mix.py.")
    parts = np.sqrt(np.mean(sound[: len(sound) // 1600 * 1600].reshape(-1, 1600) ** 2, axis=1))
    heard = parts[parts > parts.max() * 0.1]
    if len(heard) and np.sqrt(np.mean(heard**2)) < 0.03:
        fixes.append("The sound is very quiet. Mix it again with mix.py.")
    return fixes


def spans(marks):
    """Where something stays true, as (from, to) in seconds."""
    found, start = [], None
    for n, on in enumerate([*marks, False]):
        if on and start is None:
            start = n
        elif not on and start is not None:
            found.append((start / RATE, n / RATE))
            start = None
    return found


def picture_faults(frames):
    fixes = []
    for start, end in spans((frames.mean(axis=(1, 2, 3)) < 6) & (frames.max(axis=(1, 2, 3)) < 40)):
        fixes.append(f"The picture is black from {clock(start)} to {clock(end)}. Render these frames again.")
    if len(frames) > 1:
        still = np.abs(np.diff(frames, axis=0)).max(axis=(1, 2, 3)) < 2
        for start, end in spans(still):
            if end - start >= 1.5:
                fixes.append(
                    f"Nothing at all moves from {clock(start)} to {clock(end)}. Let something happen there."
                )
    return fixes


def other(one, after):
    """How much of the picture is different, from 0 to 1."""
    return float(np.mean(np.abs(after - one).max(axis=2) > 24))


def changes(frames, times):
    """At every time of the shot list there should be another picture than just before."""
    fixes = []
    for at, show in times:
        place = round(at * RATE)
        if place < 2 or place + 2 >= len(frames):
            continue
        # A cut changes a lot from one frame to the next. A camera that only drifts doesn't.
        near = frames[max(0, place - 3) : place + 4]
        cut = max(other(one, after) for one, after in zip(near, near[1:]))
        # Something that comes in may need a moment before one sees it.
        slow = max(other(frames[place - 2], one) for one in frames[place + 1 : place + 1 + RATE // 2])
        if cut < 0.3 and slow < 0.45:
            what = f" It should show: {show}" if show else ""
            fixes.append(
                f"At {clock(at)} the shot list has a new picture, but it looks nearly the same as before.{what}"
            )
    return fixes


def plain(text):
    return re.findall(r"[^\W_]+", text.lower().replace("’", "").replace("'", ""))


def caption_words(lines, plan, seconds):
    fixes = []
    said = plain(" ".join(shot.get("say", "") for shot in plan["shots"])) if plan else []
    shown = plain(" ".join(" ".join(map(str, one["words"])) for one in lines))
    if said:
        for kind, a, b, c, d in SequenceMatcher(None, said, shown, autojunk=False).get_opcodes():
            if kind == "equal":
                continue
            script, caption = " ".join(said[a:b]), " ".join(shown[c:d])
            if script.replace(" ", "") == caption.replace(" ", ""):
                continue
            if not caption:
                fixes.append(f"The captions leave out “{script}”.")
            elif not script:
                fixes.append(f"The captions say “{caption}”, but the script doesn't.")
            else:
                fixes.append(f"The captions say “{caption}”, the script says “{script}”.")
    for one, after in zip(lines, lines[1:]):
        if one["until"] > after["at"] + 0.02:
            fixes.append(
                f"Two captions are on screen at once at {clock(after['at'])}. End the first one sooner."
            )
    for one in lines:
        text = " ".join(map(str, one["words"]))
        if one["until"] - one["at"] < 0.15:
            fixes.append(f"“{text}” at {clock(one['at'])} is gone before anybody can read it.")
        if one["at"] >= seconds:
            fixes.append(f"“{text}” would come after the end of the video.")
    return fixes


def sheet(path, facts, times, target):
    """One frame of every shot in one picture, with its time."""
    from PIL import Image, ImageDraw, ImageFont

    tall = facts["height"] > facts["width"]
    width, height = (216, 384) if tall else (384, 216)
    wanted = [min(at + 0.3, max(0.0, facts["seconds"] - 0.1)) for at, _ in times] or [0.0]
    if wanted[0] > 0.31:
        wanted.insert(0, 0.0)
    wanted[0] = 0.0
    if (end := max(0.0, facts["seconds"] - 0.1)) - wanted[-1] > 0.4:
        wanted.append(end)  # the last thing people see counts a lot
    if len(wanted) > 60:
        wanted = [wanted[round(n * (len(wanted) - 1) / 59)] for n in range(60)]
    across = min(6 if tall else 4, len(wanted))
    down = -(-len(wanted) // across)
    font = ImageFont.truetype(str(common.FONT), 24)
    page = Image.new("RGB", (across * (width + 8) + 8, down * (height + 40) + 8), (24, 23, 20))
    pen = ImageDraw.Draw(page)
    for number, at in enumerate(wanted):
        raw = common.run(
            [
                "-ss",
                f"{at:.3f}",
                "-i",
                path,
                "-frames:v",
                "1",
                "-vf",
                f"scale={width}:{height}",
                "-f",
                "rawvideo",
            ]
            + ["-pix_fmt", "rgb24", "pipe:1"]
        )[1]
        x, y = 8 + number % across * (width + 8), 8 + number // across * (height + 40)
        if len(raw) >= width * height * 3:
            page.paste(Image.frombytes("RGB", (width, height), raw[: width * height * 3]), (x, y))
        pen.text((x + 4, y + height + 4), clock(at), font=font, fill=(245, 240, 225))
    page.save(target, quality=88)


def main():
    ask = argparse.ArgumentParser(description="Says in plain words what to fix before the video goes back.")
    ask.add_argument("video")
    ask.add_argument("--plan", help="plan.json of the storyboard")
    ask.add_argument("--lines", help="lines.json or captions.srt that you drew")
    ask.add_argument("--sheet", help="save one frame of every shot as one picture")
    ask.add_argument("--long", action="store_true", help="a long video, if there is no plan")
    ask.add_argument("--json", action="store_true", help="the same as data")
    form = ask.parse_args()
    facts = common.about(form.video)
    if not facts["video"]:
        raise common.Stop(f"There is no picture in {form.video}")
    plan = common.read(form.plan) if form.plan else None
    times = common.shot_times(plan) if plan else []
    kind = "long" if form.long else (plan or {}).get("kind", "short")
    frames = small_frames(form.video, facts)
    quiet = [bool((plan or {}).get(name)) for name in ("silent", "voice_optional")]
    fixes = looks_like(facts, plan, kind) + sounds_like(form.video, facts, *quiet)
    fixes += picture_faults(frames) + changes(frames, times)
    if form.lines:
        if form.lines.lower().endswith(".srt"):
            lines = [
                {"at": w["at"], "until": w["until"], "words": [w["word"]]}
                for w in common.words_of(form.lines)
            ]
        else:
            lines = common.read(form.lines)
        fixes += caption_words(lines, plan, facts["seconds"])
    if form.sheet:
        sheet(form.video, facts, times, form.sheet)
    if form.json:
        print(json.dumps({"file": facts, "fixes": fixes}, indent=1, ensure_ascii=False))
        return 1 if fixes else 0
    print(
        f"{Path(form.video).name}: {facts['width']}×{facts['height']}, {facts['fps']:g} pictures a second, "
        f"{facts['seconds']:.1f} seconds, {'with sound' if facts['sound'] else 'no sound'}."
    )
    if not facts["sound"] and quiet[1]:
        print("It has no sound. That's right only if they want this video without a voice.")
    if form.sheet:
        print(
            f"Look at {form.sheet}. Is the main thing large and clear in every picture, also the first one?"
        )
    if fixes:
        print(f"\nFix this first ({len(fixes)}):")
        print("\n".join(f"- {one}" for one in fixes))
        return 1
    print("\nThe file is fine. Watch it once with sound, then send it to NoFlop.")
    return 0


if __name__ == "__main__":
    common.whole(main)
