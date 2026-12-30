# Sound

```
python3 STUDIO/tools/mix.py captioned.mp4 --voice take.mp3 --effects effects.json --plan plan.json --out final.mp4
```

The voice comes first. Everything else is quieter and gets out of its way. The tool brings the whole mix to a normal loudness at the end, so don't turn things up to make them loud.

## Effects

Put a sound on what you see happen: something lands, breaks, opens, rushes past, pays. The sound comes with the picture, not before it and not after it.

`effects.json`:

```
[
 {"at": 0.0, "sound": "crash"},
 {"at": 2.4, "sound": "coin", "loud": 0.5}
]
```

`python3 STUDIO/tools/mix.py --list` shows every sound and when to use it. All of them are computed on this computer, so nobody else has rights in them. `at` is in seconds of the video. `loud` goes from 0 to 1, and 0.7 is normal.

- One sound for each thing that happens. Two at once is mud.
- Not on every cut. If the same whoosh comes five times, leave out four.
- A quiet moment before the biggest one makes it bigger.
- Listen with the voice. If you have to think about a word, the effect is too loud.

You can't hear? Then say openly that nobody has listened yet, and ask the person to play it once with the sound on.

## Music

Only if the person gives you music they may use in a published video, such as from a library they pay for, and only with `--music file.mp3`. The tool lowers it whenever somebody speaks. Don't search for music and don't download any. A Short without music is fine.

## A video without a voice

Effects alone are fine. Leave out `--voice`. If it should have no sound at all, skip this step.
