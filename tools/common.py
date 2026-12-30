"""What the tools share: finding FFmpeg, reading a video's size and length, and the words with their times."""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

STUDIO = Path(__file__).resolve().parent.parent
FONT = STUDIO / "fonts" / "BarlowCondensed-Bold.ttf"
# H.264 without these tags looks paler or darker in some players.
COLORS = "-pix_fmt yuv420p -color_primaries bt709 -color_trc bt709 -colorspace bt709".split()
TO_TV = (
    "scale=out_color_matrix=bt709:out_range=tv,setparams=color_primaries=bt709:color_trc=bt709,"
    "setsar=1,format=yuv420p"
)


# On some Linux computers with an ARM chip the newest shortcuts of x264 crash. The older ones look the same.
STEADY = (
    ["-x264-params", "asm=neon"]
    if sys.platform == "linux" and platform.machine().lower() in ("arm64", "aarch64")
    else []
)


class Stop(Exception):
    """Something is wrong with a file, in words that say what to do."""


def own_python(*more):
    """Pillow, numpy and OpenCV live in the skill's own folder, in versions that we tried. So that Python goes first, and
    the one that started this only if the folder has none."""
    python = STUDIO / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.is_file() and not os.environ.get("NOFLOP_STUDIO_PYTHON"):
        done = subprocess.run(
            [str(python), *sys.argv], env={**os.environ, "NOFLOP_STUDIO_PYTHON": "1"}, check=False
        )
        sys.exit(done.returncode)
    if not all(importlib.util.find_spec(name) for name in ("numpy", "PIL", *more)):
        sys.exit(
            f"Pillow, numpy or OpenCV is missing. Run this once: python3 {STUDIO / 'setup.py'} --install"
        )


def ffmpeg():
    """The FFmpeg of this computer, or the small one in the skill's folder."""
    for path in (os.environ.get("NOFLOP_FFMPEG"), shutil.which("ffmpeg")):
        if path and Path(path).is_file():
            return path
    for path in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if Path(path).is_file():
            return path
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise Stop(
            f"FFmpeg is missing. Run python3 {STUDIO / 'setup.py'} --check, it says how to get it."
        ) from None


def h264(quality):
    """How every tool here writes a video."""
    return ["-c:v", "libx264", "-crf", str(quality), "-preset", "medium", *STEADY]


def run(arguments, **more):
    done = subprocess.run(
        [ffmpeg(), "-hide_banner", "-nostdin", *map(str, arguments)], capture_output=True, check=False, **more
    )
    return done.returncode, done.stdout, done.stderr.decode("utf-8", "replace")


def must(arguments, what):
    code, out, said = run(arguments)
    if code:
        raise Stop(f"{what} FFmpeg says: {said.strip()[-600:]}")
    return out, said


def about(path):
    """Size, frames per second, length and sound of a file."""
    if not Path(path).is_file():
        raise Stop(f"There is no file {path}")
    said = run(["-i", path])[2]
    found = {"seconds": 0.0, "width": 0, "height": 0, "fps": 0.0, "video": "", "pixels": "", "sound": ""}
    if m := re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", said):
        found["seconds"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for line in said.splitlines():
        if "Video:" in line and not found["video"] and "attached pic" not in line:
            found["video"] = re.search(r"Video: (\w+)", line)[1]
            if m := re.search(r"\b(\d{2,5})x(\d{2,5})\b", line):
                found["width"], found["height"] = int(m[1]), int(m[2])
            if m := re.search(r"([\d.]+) fps", line) or re.search(r"([\d.]+) tbr", line):
                found["fps"] = float(m[1])
            if m := re.search(r"\b(yuvj?\d{3}p\w*|gbrp\w*|rgb\w+)\b", line):
                found["pixels"] = m[1]
        elif "Audio:" in line and not found["sound"]:
            found["sound"] = re.search(r"Audio: (\w+)", line)[1]
    return found


def pictures(path, fps):
    """What FFmpeg has to open: a video, or a folder with numbered pictures. With its size and length."""
    path = Path(path)
    if not path.is_dir():
        facts = about(path)
        if not facts["video"]:
            raise Stop(f"There is no picture in {path}")
        return ["-i", str(path)], facts
    names = sorted(p.name for p in path.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    numbered = [m for m in (re.fullmatch(r"(\D*)(\d+)(\.\w+)", name) for name in names) if m]
    if not numbered:
        raise Stop(f"There are no numbered pictures in {path}")
    first = numbered[0]
    same = [m for m in numbered if (m[1], len(m[2]), m[3]) == (first[1], len(first[2]), first[3])]
    start, end = int(same[0][2]), int(same[-1][2])
    if end - start + 1 != len(same):
        there = {int(m[2]) for m in same}
        gap = next(n for n in range(start, end) if n not in there)
        raise Stop(f"Picture {gap} is missing in {path}. Render it first.")
    pattern = f"{first[1]}%0{len(first[2])}d{first[3]}"
    facts = about(path / names[0])
    facts.update(seconds=len(same) / fps, fps=fps, sound="")
    opened = ["-framerate", str(fps), "-start_number", str(start), "-i", str(path / pattern)]
    return opened, facts


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError:
        raise Stop(f"There is no file {path}") from None
    except ValueError:
        raise Stop(f"{path} is not readable as JSON.") from None


def seconds(stamp):
    h, m, s = stamp.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def words_of(path):
    """Every word with its times. Captions without word times get them shared out by the length of the words."""
    if str(path).lower().endswith(".srt"):
        found = []
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except OSError:
            raise Stop(f"There is no file {path}") from None
        for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
            m = re.search(r"([\d:]+[,.]\d+)\s*-->\s*([\d:]+[,.]\d+)[^\n]*\n(.+)", block, re.DOTALL)
            if not m:
                continue
            start, end, say = seconds(m[1]), seconds(m[2]), re.sub(r"<[^>]+>", "", m[3]).split()
            total = sum(len(w) + 1 for w in say) or 1
            for w in say:
                length = (end - start) * (len(w) + 1) / total
                found.append({"word": w, "at": round(start, 3), "until": round(start + length, 3)})
                start += length
        return found
    data = read(path)
    data = data.get("words", data) if isinstance(data, dict) else data
    found = []
    for one in data:
        text = str(one.get("word", one.get("text", ""))).strip()
        at, until = one.get("at", one.get("start")), one.get("until", one.get("end"))
        if text and at is not None and until is not None:
            found.append({"word": text, "at": float(at), "until": float(until)})
    if not found:
        raise Stop(f"{path} holds no words with times.")
    return found


def shot_times(plan):
    """Every moment the shot list wants a new picture, with what it should show."""
    found = {}
    for shot in plan.get("shots", []):
        found.setdefault(round(float(shot["start"]), 3), shot.get("show") or "")
        for cue in shot.get("cues") or []:
            found.setdefault(round(float(cue["at"]), 3), cue.get("cue") or shot.get("show") or "")
    return sorted(found.items())


def whole(main):
    """Runs a tool. A problem comes out as one plain sentence."""
    try:
        sys.exit(main())
    except Stop as problem:
        sys.exit(str(problem))
