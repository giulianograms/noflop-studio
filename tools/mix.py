#!/usr/bin/env python3
"""Puts the sound on the picture: the voice, sound effects made right here, and music under the voice if there is any.

    mix.py captioned.mp4 --voice take.mp3 --effects effects.json --out final.mp4
    mix.py frames/ --fps 24 --voice take.mp3 --out final.mp4       a folder of numbered pictures works too
    mix.py --list                                                  every sound effect there is
    mix.py --try thud --out thud.wav                               one of them, to listen to

effects.json is a list like [{"at": 1.2, "sound": "thud", "loud": 0.8}]. "at" is the moment you see it happen. All
effects are computed from numbers on your computer, so nobody else has any rights in them. Give music only if you may
use it in a published video.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Stop  # noqa: E402

if "--list" not in sys.argv:
    common.own_python()
try:
    import numpy as np
except ImportError:
    np = None

RATE = 48000
LOUD = "loudnorm=I=-14:TP=-1.5:LRA=11"


# ------------------------------------------------------------ sounds out of numbers


def time(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def fade(length, start=0.002, fall=5.0):
    """Quickly there, then dying away."""
    t = np.arange(length) / RATE
    whole = max(length / RATE, 1e-6)
    return (
        np.minimum(1, t / max(start, 1e-5)) * np.exp(-fall * t / whole) * np.minimum(1, (whole - t) / 0.004)
    )


def tone(first, last, seconds, fall=5.0, start=0.002):
    """A clean note that glides from one pitch to another."""
    t = time(seconds)
    pitch = first * (last / first) ** (t / seconds)
    return np.sin(2 * np.pi * np.cumsum(pitch) / RATE) * fade(len(t), start, fall)


def bells(first, seconds, parts, start=0.001):
    """Several notes that ring together, like metal or glass. Each one is (pitch, loudness, how fast it dies)."""
    t = time(seconds)
    made = sum(a * np.sin(2 * np.pi * first * p * t) * np.exp(-d * t) for p, a, d in parts)
    return made * np.minimum(1, t / start) * np.minimum(1, (seconds - t) / 0.01)


def air(seconds, low, high, fall=5.0, start=0.002, seed=1):
    """Noise between two pitches."""
    length = int(seconds * RATE)
    noise = np.random.default_rng(seed).normal(size=length)
    return between(noise, low, high) * fade(length, start, fall)


def between(sound, low, high):
    """Keeps only the part between two pitches, with soft edges."""
    pitch = np.fft.rfftfreq(len(sound), 1 / RATE)
    keep = 1 / (1 + (np.maximum(pitch, 1) / high) ** 6)
    if low:
        keep *= 1 / (1 + (low / np.maximum(pitch, 1)) ** 6)
    return np.fft.irfft(np.fft.rfft(sound) * keep, len(sound))


def even(sound):
    return sound / (np.abs(sound).max() + 1e-9)


def together(*parts):
    """Lays sounds over each other. Each part is (when, sound, loudness)."""
    length = max(int(at * RATE) + len(sound) for at, sound, _ in parts)
    made = np.zeros(length)
    for at, sound, loud in parts:
        start = int(at * RATE)
        made[start : start + len(sound)] += even(sound) * loud
    return made


def rush(seconds, first, last, peak=0.6, seed=2):
    """Air that rushes past: noise in a band that moves up or down."""
    length, size, hop = int(seconds * RATE), 2048, 512
    noise = np.random.default_rng(seed).normal(size=length + size)
    made, window = np.zeros(length + size), np.hanning(size)
    pitch = np.fft.rfftfreq(size, 1 / RATE)
    for start in range(0, length, hop):
        where = start / length
        middle = first * (last / first) ** where
        loud = (where / peak if where < peak else (1 - where) / (1 - peak)) ** 1.6
        band = np.exp(-((np.log2(np.maximum(pitch, 1) / middle)) ** 2) / 0.7)
        piece = np.fft.irfft(np.fft.rfft(noise[start : start + size] * window) * band, size)
        made[start : start + size] += piece * window * loud
    return made[:length]


def again(times, make):
    return together(*[(at, make(n), 1 - 0.08 * (n % 3)) for n, at in enumerate(times)])


def buzz(pitch, seconds, seed=3):
    t = time(seconds)
    shake = 1 + 0.01 * np.sin(2 * np.pi * 7 * t)
    return between(np.sign(np.sin(2 * np.pi * pitch * np.cumsum(shake) / RATE)), 60, 1800) * fade(
        len(t), 0.01, 1.2
    )


GLASS = ((1, 1, 16), (1.52, 0.7, 20), (2.31, 0.5, 28), (3.07, 0.3, 36))
BELL = ((1, 1, 4), (2.0, 0.5, 6), (2.76, 0.35, 8), (5.4, 0.2, 13))
SOUNDS = {
    "whoosh": ("something flies past or the camera rushes", lambda: rush(0.42, 350, 3200)),
    "swish": ("a hand, a page or a small thing moves fast", lambda: rush(0.2, 1200, 5200, 0.5)),
    "drop": ("something falls", lambda: tone(1100, 180, 0.5, 1.6, 0.02)),
    "rise": ("tension before something happens", lambda: rush(1.1, 180, 2600, 0.94)),
    "thud": (
        "something heavy lands",
        lambda: together((0, tone(120, 45, 0.28), 1), (0, air(0.03, 80, 1800, 6), 0.45)),
    ),
    "boom": (
        "something huge lands or breaks",
        lambda: together(
            (0, tone(85, 30, 0.9, 3.5), 1), (0, air(0.6, 40, 500, 4), 0.6), (0, air(0.05, 200, 5000, 6), 0.4)
        ),
    ),
    "pop": ("something appears", lambda: tone(380, 980, 0.07, 3)),
    "tick": (
        "a counter moves on or a small part clicks",
        lambda: together((0, tone(2600, 1800, 0.02), 1), (0, air(0.01, 3000, 9000), 0.5)),
    ),
    "click": (
        "a button or a switch",
        lambda: together((0, air(0.012, 900, 7000, 6), 1), (0.045, air(0.012, 700, 5000, 6, seed=4), 0.7)),
    ),
    "knock": (
        "wood on wood",
        lambda: together((0, air(0.06, 250, 900, 7), 1), (0, tone(210, 130, 0.08), 0.8)),
    ),
    "ding": ("the right idea, a sale, a finished job", lambda: bells(1568, 1.0, BELL)),
    "coin": (
        "money",
        lambda: together((0, bells(2100, 0.3, GLASS), 0.8), (0.07, bells(2800, 0.7, GLASS), 1)),
    ),
    "glass": ("glass or thin metal is touched", lambda: bells(3100, 0.35, GLASS)),
    "crash": (
        "something breaks to pieces",
        lambda: together(
            (0, air(0.45, 300, 7000, 5), 1),
            (0, tone(140, 50, 0.25), 0.8),
            *[(0.05 + 0.055 * n, bells(2300 + 410 * (n * 3 % 5), 0.25, GLASS), 0.35) for n in range(6)],
        ),
    ),
    "splash": (
        "water",
        lambda: together(
            (0, air(0.5, 500, 6000, 4, 0.01), 0.8),
            *[(0.04 + 0.05 * n, tone(420 + 130 * (n * 5 % 4), 900, 0.05, 3), 0.3) for n in range(7)],
        ),
    ),
    "drip": (
        "one drop",
        lambda: together((0, tone(620, 1500, 0.06, 3), 1), (0.09, tone(700, 1700, 0.05, 3), 0.35)),
    ),
    "paper": (
        "paper, cards or money move",
        lambda: again((0, 0.05, 0.09, 0.15), lambda n: air(0.06, 1500, 9000, 5, 0.006, n)),
    ),
    "rip": (
        "paper or cloth tears",
        lambda: again(
            [0.32 * (n / 14) ** 0.8 for n in range(14)], lambda n: air(0.03, 1200, 8000, 6, seed=n)
        ),
    ),
    "cloth": ("clothes, a flag or a curtain", lambda: air(0.25, 200, 2400, 4, 0.04)),
    "steps": (
        "somebody walks",
        lambda: again(
            (0, 0.34, 0.68),
            lambda n: together((0, tone(150, 80, 0.06), 1), (0, air(0.04, 300, 2500, 6, seed=n), 0.6)),
        ),
    ),
    "creak": (
        "wood or rope under load",
        lambda: again(
            [0.05 * n + 0.004 * n * n for n in range(8)], lambda n: tone(260 + 14 * n, 210 + 14 * n, 0.045, 4)
        ),
    ),
    "snap": (
        "a stick, a rope or fingers",
        lambda: together((0, air(0.02, 1200, 10000, 7), 1), (0, tone(900, 300, 0.03), 0.6)),
    ),
    "boing": (
        "something springs back",
        lambda: (
            np.sin(
                2 * np.pi * 210 * time(0.5) + 5 * np.sin(2 * np.pi * 16 * time(0.5)) * np.exp(-5 * time(0.5))
            )
            * fade(len(time(0.5)), 0.003, 4)
        ),
    ),
    "zap": (
        "electricity",
        lambda: again(
            [0.03 * n for n in range(6)],
            lambda n: air(0.025, 1800, 11000, 3, seed=n) + 0.4 * buzz(120, 0.025),
        ),
    ),
    "wrong": ("it fails", lambda: together((0, buzz(155, 0.2), 1), (0.24, buzz(116, 0.38), 1))),
    "alarm": ("danger", lambda: again((0, 0.18, 0.36, 0.54), lambda n: buzz(880 if n % 2 else 660, 0.16))),
    "engine": (
        "a motor starts and pulls",
        lambda: (
            between(np.sign(np.sin(2 * np.pi * np.cumsum(55 + 70 * time(0.9) / 0.9) / RATE)), 40, 700)
            * np.minimum(1, time(0.9) / 0.08)
            * np.minimum(1, (0.9 - time(0.9)) / 0.2)
        ),
    ),
    "keys": (
        "typing",
        lambda: again(
            (0, 0.09, 0.16, 0.27, 0.34),
            lambda n: together((0, air(0.014, 900, 6000, 6, seed=n), 1), (0, tone(240, 130, 0.04), 0.5)),
        ),
    ),
    "camera": (
        "a photo is taken",
        lambda: together((0, air(0.02, 1200, 9000, 6), 1), (0.06, air(0.03, 800, 7000, 6, seed=5), 0.8)),
    ),
    "poof": ("something is suddenly gone", lambda: air(0.3, 300, 4000, 4, 0.01)),
}


# ------------------------------------------------------------ the mix


def sound_of(path):
    """Any sound file, as one track of numbers."""
    if not Path(path).is_file():
        raise Stop(f"There is no file {path}")
    raw, _ = common.must(
        ["-i", path, "-vn", "-ac", "1", "-ar", RATE, "-f", "f32le", "pipe:1"], f"{path} has no sound."
    )
    found = np.frombuffer(raw, dtype="<f4")
    if not len(found):
        raise Stop(f"{path} has no sound.")
    return found.astype(np.float64)


def loudness(sound):
    """How loud it is where there is something to hear."""
    size = RATE // 20
    if len(sound) < size:
        return float(np.sqrt(np.mean(sound**2)) + 1e-9)
    parts = np.sqrt(np.mean(sound[: len(sound) // size * size].reshape(-1, size) ** 2, axis=1))
    heard = parts[parts > max(parts.max() * 0.1, 1e-6)]
    return float(np.sqrt(np.mean(heard**2))) if len(heard) else 1e-9


def speaking(voice, length):
    """1 while somebody speaks and 0 in the pauses, with a soft way between the two."""
    size = RATE // 50
    padded = np.zeros((length + size - 1) // size * size)
    padded[: min(len(voice), length)] = voice[:length]
    parts = np.sqrt(np.mean(padded.reshape(-1, size) ** 2, axis=1))
    talks = parts > loudness(voice) * 0.12
    level, now = np.zeros(len(talks)), 0.0
    for n, on in enumerate(talks):
        # Quickly down when a word begins, slowly up again, so the music doesn't pump.
        now += (float(on) - now) * (0.35 if on else 0.03)
        level[n] = now
    return np.interp(np.arange(length), np.arange(len(level)) * size, level)


def place(track, sound, at):
    start = int(round(at * RATE))
    if start < 0:
        sound, start = sound[-start:], 0
    room = max(0, len(track) - start)
    track[start : start + min(room, len(sound))] += sound[:room]


def voice_track(voice, plan, length):
    """The recording. Where the pictures wait between two sentences, the plan says which part goes where."""
    parts = [(s["take"][0], s["take"][1], s["start"]) for s in (plan or {}).get("shots", []) if s.get("take")]
    track = np.zeros(length)
    if not parts:
        place(track, voice, 0)
        # Silence after the last word may be cut off, words never.
        return track, (np.nonzero(np.abs(voice) > 0.02 * np.abs(voice).max())[0][-1] + 1) / RATE
    end = 0.0
    for first, last, start in parts:
        piece = voice[int(first * RATE) : int(last * RATE)].copy()
        soft = min(len(piece) // 2, RATE // 200)
        if soft:
            piece[:soft] *= np.linspace(0, 1, soft)
            piece[-soft:] *= np.linspace(1, 0, soft)
        place(track, piece, start)
        end = max(end, start + len(piece) / RATE)
    return track, end


def effects_track(items, level, length):
    track = np.zeros(length)
    if not isinstance(items, list):
        raise Stop("effects.json has to be a list.")
    for one in items:
        name = one.get("sound")
        if name not in SOUNDS:
            raise Stop(f"There is no sound {name}. These are there: {', '.join(SOUNDS)}")
        loud = min(1.5, max(0.0, float(one.get("loud", 0.7))))
        at = float(one["at"])
        if at < 0 or at * RATE >= length:
            raise Stop(f"{name} at {at:g} seconds is outside the video.")
        made = even(SOUNDS[name][1]())
        # As loud as the voice at 1. Short clicks need more than their average says.
        made *= loud * min(level / loudness(made), 0.9)
        place(track, made, at)
    return track


def music_track(music, voice, level, length):
    bed = np.resize(music, length) * (level / loudness(music))
    talk = speaking(voice, length)
    # Far below the voice while somebody speaks, a little closer in the pauses.
    bed *= 10 ** ((-20 * talk - 12 * (1 - talk)) / 20)
    ends = min(length // 2, RATE)
    bed[-ends:] *= np.linspace(1, 0, ends)
    return bed


def write(path, sound):
    top = np.abs(sound).max()
    sound = sound / top * 0.89 if top > 0.89 else sound
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((sound * 32767).astype("<i2").tobytes())


def leveled(path):
    """Measures first, so the second pass only turns the whole mix up or down."""
    _, said = common.must(
        ["-i", path, "-af", LOUD + ":print_format=json", "-f", "null", "-"], "The mix can't be read."
    )
    found = dict(re.findall(r'"(\w+)"\s*:\s*"(-?[\d.]+|-?inf)"', said))
    if "inf" in found.get("input_i", "inf"):
        return "anull"
    return (
        f"{LOUD}:linear=true:measured_I={found['input_i']}:measured_TP={found['input_tp']}"
        f":measured_LRA={found['input_lra']}:measured_thresh={found['input_thresh']}:offset={found['target_offset']}"
    )


def mix(form):
    if not form.picture or not form.out:
        raise Stop("Say which picture and where to save: mix.py picture.mp4 --voice take.mp3 --out final.mp4")
    if Path(form.picture).resolve() == Path(form.out).resolve():
        raise Stop("Give the finished video another name.")
    opened, facts = common.pictures(form.picture, form.fps)
    seconds = facts["seconds"]
    length = int(round(seconds * RATE))
    if not length:
        raise Stop(f"{form.picture} has no length.")
    plan = common.read(form.plan) if form.plan else None
    voice = sound_of(form.voice) if form.voice else np.zeros(1)
    level = loudness(voice) if form.voice else 0.1
    spoken, end = voice_track(voice, plan, length) if form.voice else (np.zeros(length), 0.0)
    if end > seconds + 0.05:
        raise Stop(
            f"The voice ends at {end:.2f} seconds, but the picture is only {seconds:.2f} seconds long. Make the "
            "picture longer. Never cut off the voice."
        )
    whole = spoken
    if form.effects:
        whole = whole + effects_track(common.read(form.effects), level, length)
    if form.music:
        whole = whole + music_track(sound_of(form.music), spoken, level, length)
    if not np.abs(whole).max():
        raise Stop("There is nothing to hear. Give a voice, effects or music. A silent video needs no mix.")
    with tempfile.TemporaryDirectory() as folder:
        track = Path(folder, "mix.wav")
        write(track, whole)
        ready = facts["video"] == "h264" and facts["pixels"] == "yuv420p" and Path(form.picture).is_file()
        video = ["-c:v", "copy"] if ready else ["-vf", common.TO_TV, *common.h264(17), *common.COLORS]
        common.must(
            ["-y", *opened, "-i", track, "-map", "0:v:0", "-map", "1:a:0", *video, "-af", leveled(track)]
            + ["-ar", RATE, "-ac", "2", "-c:a", "aac", "-b:a", "192k", "-t", f"{seconds:.3f}"]
            + ["-movflags", "+faststart", form.out],
            "The finished video could not be written.",
        )
    print(f"{form.out} is ready, {seconds:.2f} seconds with sound. Now run check.py on it.")


def main():
    ask = argparse.ArgumentParser(description="Puts the sound on the picture.")
    ask.add_argument("picture", nargs="?", help="the video, or a folder of numbered pictures")
    ask.add_argument("--voice")
    ask.add_argument("--effects", help="effects.json")
    ask.add_argument("--music", help="only music you may use in a published video")
    ask.add_argument("--plan", help="plan.json, if the pictures wait between sentences")
    ask.add_argument("--fps", type=float, default=24, help="only for a folder of pictures")
    ask.add_argument("--out")
    ask.add_argument("--list", action="store_true", help="show every sound effect")
    ask.add_argument("--try", dest="sound", help="save one sound effect on its own")
    form = ask.parse_args()
    if form.list:
        for name, (when, _) in SOUNDS.items():
            print(f"{name:8} {when}")
    elif form.sound:
        if form.sound not in SOUNDS or not form.out:
            raise Stop("Choose a sound from --list and give --out sound.wav")
        write(form.out, even(SOUNDS[form.sound][1]()) * 0.7)
        print(form.out)
    else:
        mix(form)


if __name__ == "__main__":
    common.whole(main)
