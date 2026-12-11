# mosaic-reel

Turn a folder of photos into a short reel. One half of the frame is the photo, the other half is the same photo as a
hexagon kaleidoscope. The photo changes every few frames while a line of text types itself out, letter by letter,
then deletes itself so the clip loops.

![vertical reel frames](examples/vertical.jpg)

## Setup

You need Python 3.9 or newer. Then, once:

```
pip install numpy opencv-python-headless Pillow imageio-ffmpeg
```

Optional, if your photos are iPhone `.heic` files: `pip install pillow-heif`

## Use

Put your photos in a folder and run:

```
python mosaic_reel.py my_photos/
```

That makes `mosaic_reel.mp4` (1080x1920, ready for Reels / TikTok / Shorts).

Your own text, and a photo that lands exactly when the last letter is typed (a selfie works well):

```
python mosaic_reel.py my_photos/ -t "your first line\nyour second line" --hero me.jpg -o reel.mp4
```

Other shapes:

```
python mosaic_reel.py my_photos/ -f square -t "every place\nstays with me"
python mosaic_reel.py my_photos/ -f wide   -t "made of\neverything"
```

| square (1080x1080) | wide (1920x1080) |
| --- | --- |
| ![square](examples/square.jpg) | ![wide](examples/wide.jpg) |

## Options

| option | what it does | default |
| --- | --- | --- |
| `-o`, `--out` | output file | `mosaic_reel.mp4` |
| `-t`, `--text` | text to type, `\n` for a new line, `""` for none | `am I a mosaic of\nall i have loved?` |
| `-f`, `--format` | `vertical`, `square` or `wide` | `vertical` |
| `--hero` | photo that appears as the last letter is typed | none |
| `--cut` | frames each photo stays on screen (higher = slower) | `3` |
| `--fps` | frames per second | `24` |
| `--hex-size` | hexagon size in pixels | auto |
| `--font`, `--font-size` | your own `.ttf`/`.otf` font and size | system bold font, auto-fit |
| `--audio` | add a song or sound (cut to the video length) | none |
| `--focus-y` | which part of the photo to keep when cropping, 0 = top, 1 = bottom | `0.45` |
| `--grain` | film grain, `0` = off | `3.5` |
| `--seed` | change it to get a different shuffle and kaleidoscope | `904` |
| `--seconds` | length when there is no text | `6` |
| `--preview` | quick half-size render to check the timing | off |

Run `python mosaic_reel.py --help` to see them all.

## Tips

- 15 to 40 photos looks best. With fewer, they repeat.
- A reel takes about a minute to render. Use `--preview` while you experiment.
- Don't like the result? Change `--seed` and run it again.
- On Windows, quote the text with double quotes as above. The `\n` is typed as two characters, not a real new line.

The example pictures above were made from free [Pexels](https://www.pexels.com) footage.
