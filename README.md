# mosaic-reel

Turn a folder of photos into a short reel. One half of the frame is the photo, the other half is the same photo as a
hexagon kaleidoscope. The photo changes every few frames while a line of text types itself out, letter by letter,
then deletes itself so the clip loops.

![the result: four frames from the reel](examples/vertical.jpg)

## How to use it

You need Python 3.9 or newer and the file `mosaic_reel.py` (download it, or clone this repo).

### 1. Install (once)

![installing](examples/1-install.png)

```
pip install numpy opencv-python-headless Pillow imageio-ffmpeg
```

ffmpeg comes with `imageio-ffmpeg`, so there is nothing else to install. Using iPhone `.heic` photos? Also run `pip install pillow-heif`.

### 2. Put your photos in a folder

![a folder of photos](examples/2-photos.png)

Any `.jpg`, `.png`, `.webp` (or `.heic`) files. 15 to 40 photos looks best.

### 3. Run it

![running it](examples/3-run.png)

```
python mosaic_reel.py my_photos -t "am I a mosaic of\nall i have loved?" --hero my_photos/me.jpg -o reel.mp4
```

- `-t` is the text. Use `\n` for a new line. Leave `-t` out to use the default line.
- `--hero` is the photo that lands right as the last letter is typed (a selfie works well). Optional.
- `-o` is the file to make. A 9 second reel takes about a minute.

Then open `reel.mp4` and post it. That's it.

## Other shapes

```
python mosaic_reel.py my_photos -f square -t "every place\nstays with me"
python mosaic_reel.py my_photos -f wide   -t "made of\neverything"
```

| square, 1080x1080 | wide, 1920x1080 |
| --- | --- |
| ![square](examples/square.jpg) | ![wide](examples/wide.jpg) |

The default `vertical` is 1080x1920, made for Reels, TikTok and Shorts.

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
| `--quality` | video quality, lower is sharper but a bigger file | `23` |
| `--seed` | change it to get a different shuffle and kaleidoscope | `904` |
| `--seconds` | length when there is no text | `6` |
| `--preview` | quick half-size render to check the timing | off |

Run `python mosaic_reel.py --help` to see them all.

## Tips

- Use `--preview` while you experiment, then run it again without it.
- Don't like the result? Change `--seed` and run it again.
- Always put the text in double quotes. The `\n` is typed as two characters, not a real new line.

The pictures above were made from free [Pexels](https://www.pexels.com) footage. The terminal screenshots show real output from running the script.
