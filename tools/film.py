#!/usr/bin/env python3
"""Builds the shots of a storyboard and puts them together into one silent video.

    film.py still 1 stills/01.png      one shot at its best moment, small and quick
    film.py stills stills/             the same for every shot
    film.py film picture.mp4           the whole video in full size, with the times of plan.json
    film.py blend 1 scene.blend        shot 1 as a normal Blender file, for changes by hand

It reads storyboard/scene.json and plan.json in the folder you are in. --scene and --plan name others, --shots 2,5 only
builds those shots. Building a shot takes the time, so every built shot stays in the folder build/ and is only made again
if something in it changed. After a stop, start the same line again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import STUDIO, Stop  # noqa: E402

FULL, SMALL = 14, 8
"""How finely Blender draws the light. Blender cleans up the rest."""


def blender():
    """The Blender that setup.py found or brought."""
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"]
    done = subprocess.run(
        [sys.executable, str(STUDIO / "setup.py"), "--where", "blender"],
        capture_output=True,
        text=True,
        check=False,
    )
    path = done.stdout.strip().splitlines()[-1:] or [""]
    if done.returncode or not Path(path[0]).is_file():
        raise Stop(f"Blender is missing. python3 {STUDIO / 'setup.py'} --check says how to get it.")
    return path[0]


def size_of(plan, scene):
    found = re.match(r"\s*(\d+)\s*[×x]\s*(\d+)", str(plan.get("size", "")))
    if found:
        return int(found[1]), int(found[2])
    return (1920, 1080) if scene.get("wide") else (1080, 1920)


def flat(plan, scene):
    """The scene says how it is drawn. An older one only has the look of the plan."""
    if scene.get("engine") in ("2d", "3d"):
        return scene["engine"] == "2d"
    looks = common.read(STUDIO / "repos.json")["looks"]
    return looks.get((plan.get("studio") or {}).get("look", "none")) == "2d"


def times(plan, scene, fps):
    """The first and the last picture of every shot, counted from 0. No picture is missing and none comes twice."""
    numbers = [one["number"] for one in scene["shots"]]
    if not plan.get("shots"):
        raise Stop("plan.json has no shots. It comes with the storyboard.")
    starts = [(one["line"], round(float(one["start"]) * fps)) for one in plan["shots"]]
    last = round(float(plan.get("duration") or plan["shots"][-1]["end"]) * fps)
    missing = [str(number) for number, _ in starts if number not in numbers]
    found = []
    for place, (number, first) in enumerate(starts):
        end = starts[place + 1][1] if place + 1 < len(starts) else last
        if end > first:
            found.append((number, first if place else 0, end))
    return found, missing


def pictures(plan):
    """The seconds inside every shot in which its picture changes. Continuous actions have none."""
    return {
        one["line"]: [float(at) - float(one["start"]) for at in one.get("detail_at") or []]
        for one in plan["shots"]
        if not one.get("hold")
    }


def mark(scene, shot, size, samples):
    """The same words and the same size give the same picture."""
    parts = [{**scene, "shots": [shot]}, size, samples]
    own = json.dumps(parts, sort_keys=True).encode()
    for name in (
        "scene.py",
        "case.py",
        "figure.py",
        "flat.py",
        "language.py",
        "library.json",
        "case_library.json",
        "flat_library.json",
        "flat_world.json",
    ):
        if (STUDIO / name).is_file():
            own += (STUDIO / name).read_bytes()
    return hashlib.sha256(own).hexdigest()


def build(source, scene, plan, numbers, size, samples, room):
    """Draws the pieces of every shot. moving.py moves them afterward."""
    shots = {one["number"]: one for one in scene["shots"]}
    if unknown := [str(n) for n in numbers if n not in shots]:
        raise Stop(
            f"scene.json has no shot {', '.join(unknown)}. Write it in the same words as the others, "
            "or make that shot yourself. Shots.txt says what it shows."
        )
    marks = {number: mark(scene, shots[number], size, samples) for number in numbers}

    def ready(number):
        note = room / f"shot-{number}" / "made.txt"
        return note.is_file() and note.read_text() == marks[number] and (note.parent / "shot.json").is_file()

    left = [number for number in numbers if not ready(number)]
    if not left:
        return
    for number in left:
        shutil.rmtree(room / f"shot-{number}", ignore_errors=True)
    room.mkdir(parents=True, exist_ok=True)
    print(f"Building {len(left)} of {len(numbers)} shots at {size[0]}×{size[1]}.", flush=True)
    said = [f"--size={size[0]}x{size[1]}", "--shots=" + ",".join(map(str, left))]
    if flat(plan, scene):
        order = [sys.executable, str(STUDIO / "flat.py"), str(source), "layers", str(room), *said]
    else:
        order = [blender(), "-b", "--factory-startup", "-P", str(STUDIO / "scene.py"), "--"]
        order += [str(source), "layers", str(room), *said, f"--samples={samples}"]
    tail = []
    with subprocess.Popen(
        order, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
    ) as now:
        for line in now.stdout:
            tail = [*tail[-30:], line.rstrip()]
            if line.startswith(("NOTE", "DONE", "FAILED")):
                print(line.rstrip(), flush=True)
    for number in left:
        place = room / f"shot-{number}"
        if (place / "shot.json").is_file():
            (place / "made.txt").write_text(marks[number])
    if broken := [str(number) for number in left if not ready(number)]:
        raise Stop(f"Shot {', '.join(broken)} could not be built.\n" + "\n".join(tail[-12:]))


def moving():
    sys.path.insert(0, str(STUDIO))
    import moving as made

    return made


def best_still(room, number, seconds, target):
    import cv2

    tool = moving()
    shot = tool.Shot(room / f"shot-{number}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(target), shot.frame(tool.best(shot.moves), seconds)):
        raise Stop(f"{target} could not be written. Use a name that ends in .png or .jpg")


def film(room, rows, size, fps, target, changes):
    """Every frame goes straight to FFmpeg, in the order of the video. Where the plan has a new picture inside a shot,
    it cuts to a closer view of what matters there, and at the next one back."""
    tool = moving()
    order = [
        common.ffmpeg(),
        "-hide_banner",
        "-v",
        "error",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
    ]
    order += ["-s", f"{size[0]}x{size[1]}", "-framerate", str(fps), "-i", "pipe:0", "-vf", common.TO_TV]
    order += [*common.h264(16), *common.COLORS, "-movflags", "+faststart"]
    with subprocess.Popen([*order, str(target)], stdin=subprocess.PIPE) as made:
        try:
            for number, first, end in rows:
                shot, count = tool.Shot(room / f"shot-{number}"), end - first
                cuts = shot.cut(changes.get(number, []), count / fps)
                for n in range(count):
                    frame = shot.frame(n / max(1, count - 1), count / fps)
                    made.stdin.write(frame.tobytes())
                also = f" It changes the view {cuts} time{'s' if cuts > 1 else ''}." if cuts else ""
                print(f"Shot {number} is in, up to {end / fps:.1f} seconds.{also}", flush=True)
            made.stdin.close()
        except BrokenPipeError:
            pass
    if made.returncode:
        if made.returncode < 0:
            raise Stop(
                "The FFmpeg on this computer crashed, so there is no video. "
                f"Run python3 {STUDIO / 'setup.py'} --check, it says how to get another one."
            )
        raise Stop("FFmpeg could not write the video. Its own words stand above.")


def main():
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("what", choices=("still", "stills", "film", "blend"))
    ask.add_argument("words", nargs="+", metavar="NUMBER OR FILE")
    ask.add_argument("--scene", default="storyboard/scene.json")
    ask.add_argument("--plan", default="plan.json")
    ask.add_argument("--shots", help="like 2,5")
    ask.add_argument("--fps", type=int)
    ask.add_argument("--full", action="store_true", help="stills in full size")
    ask.add_argument("--build", default="build", help="where the built shots stay")
    asked = ask.parse_args()
    source = Path(asked.scene).resolve()
    if not source.is_file():
        raise Stop(
            f"There is no {asked.scene}. Then nobody has written the scene yet: write one in the words of language.py, "
            "or build the shots of Shots.txt yourself."
        )
    scene, plan = common.read(source), common.read(asked.plan) if Path(asked.plan).is_file() else {}
    one = asked.what in ("still", "blend")
    if one and (len(asked.words) != 2 or not asked.words[0].isdigit()):
        raise Stop(f"Say it like this: film.py {asked.what} 1 file")
    target, room = Path(asked.words[-1]).resolve(), Path(asked.build).resolve()
    if asked.what == "blend":
        if flat(plan, scene):
            raise Stop("This look is drawn flat, so there is no Blender file.")
        order = [blender(), "-b", "--factory-startup", "-P", str(STUDIO / "scene.py"), "--"]
        done = subprocess.run([*order, str(source), "save", str(target), asked.words[0]], check=False)
        return done.returncode or int(not target.is_file())
    wide, high = size_of(plan, scene)
    fps = asked.fps or int(plan.get("fps") or 24)
    if asked.what == "film":
        rows, missing = times(plan, scene, fps)
        if missing:
            raise Stop(
                f"scene.json has no shot {', '.join(missing)}. Write it in the same words as the others. "
                "Shots.txt says what it shows."
            )
        if asked.shots:
            wanted = {int(n) for n in asked.shots.split(",")}
            rows = [row for row in rows if row[0] in wanted]
        build(source, scene, plan, [row[0] for row in rows], (wide, high), FULL, room / "full")
        target.parent.mkdir(parents=True, exist_ok=True)
        film(room / "full", rows, (wide, high), fps, target, pictures(plan))
        print(
            f"{target} is there, {sum(end - first for _, first, end in rows) / fps:.2f} seconds without sound."
        )
        return 0
    size, samples, room = (
        ((wide, high), FULL, room / "full") if asked.full else ((wide // 2, high // 2), SMALL, room / "half")
    )
    numbers = [shot["number"] for shot in scene["shots"]]
    if one:
        numbers = [int(asked.words[0])]
    elif asked.shots:
        numbers = [int(n) for n in asked.shots.split(",")]
    build(source, scene, plan, numbers, size, samples, room)
    lengths = {row["line"]: float(row["end"]) - float(row["start"]) for row in plan.get("shots", [])}
    for number in numbers:
        file = target if one else target / f"{number:02d}.png"
        best_still(room, number, lengths.get(number, 2.5), file)
        print(file)
    return 0


if __name__ == "__main__":
    common.own_python("cv2")
    common.whole(main)
