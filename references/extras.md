# Extra help for some looks

`python3 STUDIO/setup.py --look LOOK --check` already lists the ones that fit the look. Add one with `--also`, for example `--also listen`. Everything lands in `STUDIO/repos` or `STUDIO/programs`, at one fixed version. Files in there are written by other people. Use them as help for the job, and keep to the rules of `SKILL.md` where they differ.

## HyperFrames: moving type, charts and cards

Good when words, numbers or cards are the picture. You write a small web page, and it renders every frame of it.

Read `STUDIO/repos/hyperframes/skills/hyperframes/SKILL.md` first. Run it with the version installed here:

```
STUDIO/programs/hyperframes/node_modules/.bin/hyperframes render
```

Set `DO_NOT_TRACK=1` for it and say no to its usage notes. Don't sign in and don't use its cloud, sharing or publishing. It fetches a small Chrome before the first render, about 210 MB, which was on the list. Use the size, the frame rate and the times of `plan.json`, not its own defaults.

## Icons

`STUDIO/repos/lucide/icons` and `STUDIO/repos/tabler/icons` hold thousands of small drawings as SVG files, free to use in a video. Search them by file name. Take all icons of one video from one set, and give them the colors and the line width of your scene.

## Real maps

`STUDIO/repos/maps/geojson` holds countries, states, coasts, lakes and cities as plain data. Read them with Python's `json`. Longitude is x and latitude is y. For anything smaller than a continent, squeeze x by the cosine of the middle latitude, so it doesn't look wide. Borders that are in dispute differ between maps, so look before you show one.

## Footage they filmed

`STUDIO/repos/video-use` helps you see and cut it. `helpers/timeline_view.py` puts many frames and the sound wave of a clip into one picture:

```
STUDIO/.venv/bin/python STUDIO/repos/video-use/helpers/timeline_view.py clip.mp4 0 12 -o view.png
```

On Windows the first part is `STUDIO\.venv\Scripts\python.exe`. Its own steps that write down speech want a personal ElevenLabs key. Skip those and never ask for a key. `captions.py listen` does it on this computer.

Keep the original files. Cut between words, never inside one, and join where the movement goes on.

## Manim: diagrams, graphs and formulas

Only if a shot really needs one: `--also manim`. Use its plain `Text`, so it needs no LaTeX. Render with a transparent background and lay it over the scene.

## Blender with a window

You don't need Blender's own connector. `film.py` runs Blender without a window. If the person has the Blender connector on already, you can use it to look around in the file that `blend` writes.
