# NoFlop studio

Make a real video on your own computer, together with Claude, ChatGPT or another assistant that can use your computer.

You plan the video on [NoFlop](https://noflop.ai). This is what your assistant uses to build it: the instructions, the tools for scenes, captions and sound, and a small setup program that gets the free programs it needs. When the video is done, it goes back to NoFlop. Our model compares it with the storyboard and says what to fix.

## Start

You don't have to do anything by hand. Connect NoFlop at [noflop.ai/mcp](https://noflop.ai/mcp), make a storyboard and say "Build my video". Your assistant shows you one list of what it wants to install, with the size of everything, and asks you once.

By hand it goes like this. Copy this folder to the place where your assistant looks for skills:

- Claude: `~/.claude/skills/noflop-studio`
- Codex and the ChatGPT app: `~/.agents/skills/noflop-studio`

Then, in that folder:

```
python3 setup.py --look cartoon --check
python3 setup.py --look cartoon --install
```

The first line only tells you what is missing. The second one installs it. `python3 setup.py --help` shows everything else.

## What it installs

Only what your look needs, and only from the official place of each project. Programs like Blender and FFmpeg come through Homebrew, winget or apt, or as a file from the project's own page with a checksum. Everything else stays in this folder. It doesn't use sudo unless you allow it. The full list with versions and licenses is in [THIRD_PARTY.md](THIRD_PARTY.md).

To take it all away again, run `python3 setup.py --remove` and delete this folder.

## You need

- A Mac, a Windows PC or Linux, with a few GB of free space
- Python 3.9 or newer
- git, for some looks

## What is in here

- `SKILL.md` and `references/`: how to make the video, step by step
- `tools/`: the film, the captions, the sound and the final check
- `scene.py`, `flat.py` and `moving.py`: build a scene in 3D or as a drawing and move it
- `case.py`, `figure.py` and `case_library.json`: the dark look with life-size glowing figures
- `gestures.py` and `alive.py`: how these figures breathe, type, wave, walk and go from one pose to the next
- `language.py`, `library.json` and `flat_library.json`: the plain words a scene is written in, and ready things to use in it
- `setup.py` and `repos.json`: what gets installed and from where

Your storyboard, your voice and your video are never in here. They stay between your computer and your NoFlop project.

## License

Our own files are free to use under the [MIT license](LICENSE). The fonts in `fonts/` have their own free licenses, in `fonts/licenses/`. The programs that setup.py installs belong to their projects.
