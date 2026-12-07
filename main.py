"""ASTRAL AGE entrypoint (stdlib only).

Copies the pre-rendered still sheet (keyframes.jpg) to
$MAKEFUN_OUTPUT_DIR/entry.png (default /output) and prints the path.
The video itself is made ahead of time by generate_video.py; this
program only hands the sheet in.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(os.path.join(HERE, "keyframes.jpg"), out)
    print(out)


if __name__ == "__main__":
    main()
