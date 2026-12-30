# Captions

Many people watch with the sound off, so every video with words in the script gets captions, also one without a voice.

```
python3 STUDIO/tools/captions.py lines words.json lines.json --plan plan.json
python3 STUDIO/tools/captions.py look lines.json 2.0 look.png --over picture.mp4
python3 STUDIO/tools/captions.py draw picture.mp4 lines.json captioned.mp4
```

`picture.mp4` can also be the folder with the frames. No `words.json`? `captions.srt` works in its place. It has no time for every single word, so listen closely afterward. Without a recording there is only `captions-draft.srt`, with the times of the storyboard. It works the same way.

## Make them good

`lines.json` has one line for each caption. The tool only guesses, so read all of them and change what is wrong:

- A few words, seldom more than three. A line never ends on a small word like "the" or "of".
- `key` is the word in the colored box, counted from 0. Mark the word that carries the meaning: the number, the name, the thing that goes wrong. Some lines need none, then write `null`.
- The words are exactly the words of the voice. Write numbers the way people read them fastest, like $900.
- A line comes when its first word is said and is gone before the next picture.

Give the box a strong color with `--color "#F2C230"`, one that suits the scene but that no other thing in it has. Use one color for the whole video. `--place middle` or `--place top` moves the captions away from something important. Keep one place for the whole video.

The font has the letters of most European languages. For another alphabet pass a font you may use with `--font`.

## Looks that write the words themselves

Some looks draw every word as part of the picture. Then skip `draw`, so nothing stands there twice, and still use the times from `words.json`.

## Their own voice

If they recorded the voice themselves, nobody knows the time of every word yet. With a yes for one more program:

```
python3 STUDIO/setup.py --check --also listen
python3 STUDIO/tools/captions.py listen take.mp3 words.json
```

It runs on this computer and sends nothing anywhere. Compare the words with the script. Names and numbers go wrong most often.
