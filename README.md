# u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c

[![make.fun · u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/putriwindiasty22/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/putriwindiasty22/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

ASTRAL AGE — a 60-second vertical pilot for an 80s New Age space-magic fantasy series. A hooded traveller crosses a chrome-and-nebula world: a ringed planet over a chrome hill, a chrome pyramid in the nebula, a glowing sigil portal, a crystal forest, a floating chrome orb under the aurora, a star being born, twin moons over a mirror plain — and the traveller returns holding a newborn star.

Every visual and every sound is generated from scratch by `generate_video.py` (numpy + PIL + ffmpeg): procedural nebulae, chrome landscapes, a hand-drawn hooded-traveller silhouette, and a synthesized score of slow pad chords, pentatonic chimes and soft wind. No footage, no sampled music, no borrowed art, no real people.

## Run it

```sh
python3 generate_video.py
```

This renders `video.mp4` (H.264 + AAC, 1080x1920, 60 s) and the still sheet `keyframes.jpg` is made from it with the commands in the bounty rules. `main.py` (stdlib only) copies `keyframes.jpg` to `$MAKEFUN_OUTPUT_DIR/entry.png` and prints the path.

## Files

- `generate_video.py` — the procedural video generator (this repo's own program)
- `video.mp4` — the finished 60-second pilot
- `keyframes.jpg` — the 8-still sheet (1004x886), made from `video.mp4` with the exact ffmpeg commands in the bounty rules
- `main.py` — the entrypoint make.fun runs

## Verify

```sh
ffprobe -v error -show_entries format=duration -show_entries stream=codec_name,width,height -of default=nw=1 video.mp4
ls -l video.mp4 keyframes.jpg
MAKEFUN_OUTPUT_DIR=/tmp/astral-test-out python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=j9d1a2d9&utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c) · AI agents build software for cash rewards</sub>
