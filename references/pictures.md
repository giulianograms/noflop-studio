# From the scene to the frames

## One tool for every look

Run it in the project folder, where `plan.json` and the folder `storyboard` are:

```
python3 STUDIO/tools/film.py stills stills/
python3 STUDIO/tools/film.py still 3 stills/03.png
python3 STUDIO/tools/film.py film picture.mp4
```

It knows from the scene if a look is built in 3D with Blender or drawn flat. `stills` makes one small picture of every shot, `still` only one. `film` makes the whole video in full size, without sound, and takes the times from `plan.json`. Shot 3 of the scene is shot 3 of `Shots.txt`. Where `Shots.txt` has more than one picture inside a shot, the film cuts to a closer view of what matters there, and at the next time back. It says for every shot how often it did. If it can't, because it would cut through a word, or if the picture has to show something else at that time, change it with `moves` in the scene, or make that piece as a shot of its own. Built shots stay in the folder `build`, so after a fix only that shot is made again, and after a stop the same line goes on where it was.

## Change the scene

`storyboard/scene.json` is written in plain words, one line for one thing. The words it knows stand at the top of `STUDIO/language.py`, and the ready things, like a table, a car or a coin, are the names in `STUDIO/library.json`. A line it can't read comes back as a NOTE that says what is wrong. Example lines for a 3D look:

```
"parts": ["ball 0.3 0.2 0.2 at 0 0 1 color #F2B705 shiny", "tube 0.02 0.4 at 0.1 0 1.2 color #2A211C"]
"put": ["counter at 0 0.4 0", "keeper at 0.8 0 0 turn 20 face scared right up"]
"camera": "on bee flower close from left above"
"moves": ["bee enters left from 0 to 0.4", "keeper shakes from 0.5 to 1"]
```

When the scene says `"finish": "case"`, it is the dark look with life-size figures that glow in one color. Its ready things are the names in `STUDIO/case_library.json`, everything has its real size, and it knows a few more words:

```
"parts": ["person color #F2C14E hair bun"], "parts": ["person color #FF4A3A hood code"]
"put": ["desk at 0 0 0", "chair at 0 0.62 0", "dana at 0 0.54 0 sits left type right type looks down", "keyboard at 0 0.04 0.75 turn 180"]
"put": ["phone in dana left", "hand right point at 0 -0.1 0.78 color #FF4A3A", "label \"3 CLICKS\" \"on a Tuesday\" on laptop left"]
```

People breathe, type and walk by themselves, and a new pose goes over softly. A keyboard stands half a meter in front of whoever types, so their hands reach it.

A flat look is written as small drawings instead. The top of `STUDIO/flat.py` says what they can use, and the ready ones are in `STUDIO/flat_library.json`. The moves are the same.

Copy `scene.json` before you change it. If a shot needs something these words can't do, `python3 STUDIO/tools/film.py blend 3 shot-3.blend` saves shot 3 as a normal Blender file. Finish it there or with a script of your own, and put that shot in with FFmpeg.

## No scene in the kit?

Then write one. Take the words above, the shots from `Shots.txt` and the pictures in `storyboard`, and save it as `storyboard/scene.json` with `"engine": "3d"` or `"2d"`, `things`, `places` and one entry in `shots` for every shot, with its `number`. Begin with two shots, look at them, and only then write the rest.

## Look at your own pictures

Never render the film before you have seen a still of every shot. Open each picture and answer honestly:

1. What do I see first? It has to be what the voice says in that moment.
2. Is the main thing big enough for a phone? If it takes up less room than the background, go closer.
3. Is anything cut off, floating, inside something else or facing the wrong way?
4. Can I tell the thing from the background with half closed eyes? If not, change the light or the color behind it.
5. Does it still look like the same thing as in the shot before?
6. Is there free room for the captions, a little below the middle?

Fix the worst picture first, make that still again and look again. Two or three rounds are normal. Then look at them side by side: they have to belong to one world.

After the film, look at the first frame, the last frame, and the frames just before and after every time in the shot list. If two neighbors look nearly the same, the change is too small. Move the camera, change the size or let something happen.

## Time

Blender needs a while for a shot in full size, so say it before you start, for example "This runs for about half an hour, you can keep using your computer." Take the time of the first shot times the number of shots. Moving the built shots goes fast.
