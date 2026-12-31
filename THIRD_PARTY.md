# What other people made

NoFlop studio works with these programs, repos and packages. None of them is copied into this repo. Only the fonts and the outlines of the countries are in here, see further down. `setup.py` fetches them from the address below, at the version we tested, and only the ones your look needs. We looked at every address, version and license on December 30, 2026.

A video you make with them is yours. Their licenses are about the programs, not about what you make with them.

## Installed when a look needs it

### FFmpeg

- Version: 9.1
- License: GPL-3.0-or-later
- Address: https://github.com/FFmpeg/FFmpeg
- Home: https://ffmpeg.org
- For: Puts the pictures, the voice, the captions and the sound together into one MP4.
- Looks: all

### Pillow, numpy and OpenCV

- Version: 13.0.0, 2.6.0 and 5.1.0
- License: MIT-CMU, BSD-3-Clause and Apache-2.0
- Address: https://github.com/python-pillow/Pillow
- Home: https://python-pillow.github.io
- For: Move the built shots, draw the captions, make the sound effects and look at the finished frames. They stay in this folder.
- Looks: all

### Blender

- Version: 5.2.6 LTS
- License: GPL-2.0-or-later
- Address: https://projects.blender.org/blender/blender
- Home: https://www.blender.org
- For: Builds the 3D world of your video, moves the camera and renders every frame. What you make with it is yours.
- Looks: cinema, cartoon, stop_motion, documentary, speed_ramp, split_report, spotlight, situation_room, case_file, walkthrough, to_camera, match_cut, old_tape, flash_cuts, time_lapse, none

### resvg

- Version: 0.6.0
- License: MIT, resvg itself Apache-2.0 OR MIT
- Address: https://github.com/baseplate-admin/resvg-py
- Home: https://github.com/linebender/resvg
- For: Turns the drawn layers of a flat look into sharp pictures. It stays in this folder.
- Looks: paper, hand_drawn, big_words, kinetic, slideshow, motion_graphics, story_cards, flat_cartoon, receipts, map_zoom, pixel_game

### Lucide icons

- Version: 1.97.0, commit `2be8263e72a5ec3b8ca07b4b64ed5385a5a545b5`
- License: ISC, some icons MIT
- Address: https://github.com/lucide-icons/lucide
- Home: https://lucide.dev
- For: About 2,000 clean icons in one line style, for flat pictures.
- Looks: paper, hand_drawn, big_words, kinetic, slideshow, motion_graphics, story_cards, flat_cartoon, receipts, map_zoom, pixel_game

### Tabler icons

- Version: 3.64.0, commit `e5a9efbccc476fb83f452c45afd5e40da2a77fdc`
- License: MIT
- Address: https://github.com/tabler/tabler-icons
- Home: https://tabler.io/icons
- For: More than 5,000 icons, also filled ones, when the first set has nothing that fits.
- Looks: paper, hand_drawn, big_words, kinetic, slideshow, motion_graphics, story_cards, flat_cartoon, receipts, map_zoom, pixel_game

### Natural Earth

- Version: 5.1.2, commit `f1890d9f152c896d250a77557a5751a93d494776`
- License: Public domain
- Address: https://github.com/nvkelso/natural-earth-vector
- Home: https://www.naturalearthdata.com
- For: Real borders, coasts, lakes and cities as plain data, so a map is right and nobody has to pay for it.
- Looks: map_zoom

### Node.js

- Version: 26.15.1 LTS
- License: MIT
- Address: https://github.com/nodejs/node
- Home: https://nodejs.org
- For: Runs HyperFrames.
- Looks: kinetic, motion_graphics, big_words, story_cards, slideshow

### HyperFrames

- Version: 0.10.82, commit `dd73df8fbbd6dd3ae88fb303990a4b8bfff84dfc`
- License: Apache-2.0
- Address: https://github.com/heygen-com/hyperframes
- Home: https://hyperframes.heygen.com
- For: Moving type, charts and cards from a web page, with its own skills. Its first render fetches a small Chrome, about 210 MB.
- Looks: kinetic, motion_graphics, big_words, story_cards, slideshow

### video-use

- Version: 0.1.0, October 8, 2026, commit `43cfc566833548093455c9d4a46bd69913b7e552`
- License: MIT
- Address: https://github.com/browser-use/video-use
- Home: https://github.com/browser-use/video-use
- For: Shows and cuts footage you filmed yourself. We leave out its part that wants an ElevenLabs key.
- Looks: to_camera

### faster-whisper

- Version: 1.2.1
- License: MIT
- Address: https://github.com/SYSTRAN/faster-whisper
- Home: https://github.com/SYSTRAN/faster-whisper
- For: Finds the time of every word in a recording of your own voice. The sound stays on your computer. It fetches its listening model once, about 145 MB.
- Looks: only when asked for with --also listen

### Manim Community

- Version: 0.22.1
- License: MIT
- Address: https://github.com/ManimCommunity/manim
- Home: https://www.manim.community
- For: Moving diagrams, graphs and formulas. Only if a shot really needs one.
- Looks: only when asked for with --also manim

## In this repo

### Fonts

- Barlow Condensed Bold: SIL Open Font License 1.1, https://github.com/jpt/barlow, full text in `fonts/licenses/OFL_BarlowCondensed.txt`
- Anton: SIL Open Font License 1.1, https://github.com/googlefonts/AntonFont, full text in `fonts/licenses/OFL_Anton.txt`
- Caveat Bold: SIL Open Font License 1.1, https://github.com/googlefonts/caveat, full text in `fonts/licenses/OFL_Caveat.txt`
- DM Mono Medium: SIL Open Font License 1.1, https://github.com/googlefonts/dm-mono, full text in `fonts/licenses/OFL_DMMono.txt`
- Inter Regular: SIL Open Font License 1.1, https://github.com/rsms/inter, full text in `fonts/licenses/OFL_Inter.txt`
- Space Grotesk Bold: SIL Open Font License 1.1, https://github.com/floriankarsten/space-grotesk, full text in `fonts/licenses/OFL_SpaceGrotesk.txt`
- KenPixel by Kenney: CC0 1.0, https://www.kenney.nl, see `fonts/licenses/kenpixel.txt`

### Outlines of countries and states

- File: `flat_world.json`
- License: Public domain
- Address: https://github.com/nvkelso/natural-earth-vector

The small drawings in `flat_library.json` the things in `library.json` and `case_library.json`, and the figures that `figure.py` builds are our own.

## Notes

- Pillow is MIT-CMU, numpy (https://github.com/numpy/numpy) is BSD-3-Clause and OpenCV (https://github.com/opencv/opencv-python) is Apache-2.0. The ready OpenCV package brings parts of FFmpeg under LGPL-2.1.
- On an older Mac or an older Python, setup.py takes the newest version of these packages that still runs there.
- resvg comes as resvg_py (MIT, https://github.com/baseplate-admin/resvg-py), which holds resvg itself (https://github.com/linebender/resvg).
- imageio-ffmpeg (BSD-2-Clause, https://github.com/imageio/imageio-ffmpeg) brings a ready FFmpeg when there is no Homebrew, winget or apt.
- faster-whisper fetches its listening model, Systran/faster-whisper-base (MIT), from https://huggingface.co/Systran/faster-whisper-base the first time you use it.
- HyperFrames animates with GSAP, which has its own free standard license: https://gsap.com/standard-license/
- FFmpeg and Blender are GPL programs. You run them as they are. Nothing of them is in this repo.

## Left out on purpose

- Remotion: Companies above a small size need a paid license.
- Blender MCP: Not needed. Blender runs from the command line here. If the Blender connector is on already, it can help you look at a scene.
- geopandas: Large, and the map data can be read as plain JSON.
- Playwright: HyperFrames brings its own browser.
- rembg: The model it starts with is not free for a video that earns money.
