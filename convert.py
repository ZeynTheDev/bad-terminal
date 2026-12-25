
#!/usr/bin/env python3
"""Turn a folder of video frames into ONE compact file (frames.npz).

Usage:
    python convert.py
    python convert.py --src img --width 240
"""

import argparse
import glob
import os
import re

import numpy as np
from PIL import Image

BOX = getattr(Image, "Resampling", Image).BOX


def natural_sort_key(path):
    """Generate a natural sorting key from a filename."""
    parts = re.split(r"(\d+)", os.path.basename(path))

    return tuple(
        (1, int(part)) if part.isdigit() else (0, part.casefold())
        for part in parts
    )


def positive_int(value):
    """Argparse type: accept positive integers only."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(
            "must be a positive integer"
        )

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "must be greater than zero"
        )

    return number


def convert_frames(files, width):
    """Convert consistently sized source images into grayscale frames."""
    if width <= 0:
        raise ValueError("Frame width must be greater than zero.")

    if not files:
        raise ValueError("No input frames were provided.")

    try:
        with Image.open(files[0]) as first:
            first.load()
            source_size = first.size

    except (OSError, ValueError) as exc:
        raise ValueError(
            f"Cannot read first frame '{files[0]}': {exc}"
        ) from exc

    source_width, source_height = source_size

    output_width = min(width, source_width)
    output_height = max(
        1,
        round(output_width * source_height / source_width)
    )

    frames = np.empty(
        (len(files), output_height, output_width),
        dtype=np.uint8
    )

    for index, path in enumerate(files):
        try:
            with Image.open(path) as image:
                image.load()

                if image.size != source_size:
                    raise ValueError(
                        f"Inconsistent frame dimensions in '{path}': "
                        f"expected {source_size}, got {image.size}."
                    )

                grayscale = image.convert("L").resize(
                    (output_width, output_height),
                    BOX
                )

                frames[index] = np.asarray(
                    grayscale,
                    dtype=np.uint8
                )

        except OSError as exc:
            raise ValueError(
                f"Cannot read frame '{path}': {exc}"
            ) from exc

        if (index + 1) % 200 == 0 or index + 1 == len(files):
            print(
                f"\r{index + 1}/{len(files)} frames",
                end="",
                flush=True
            )

    print()
    return frames


def save_frames(output_path, frames):
    """Save the frame archive at exactly the requested path."""
    with open(output_path, "wb") as output_file:
        np.savez_compressed(output_file, frames=frames)


def build_parser():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument(
        "--src",
        default="img",
        help="folder with PNG frames (default: img)"
    )

    parser.add_argument(
        "--pattern",
        default="*.png",
        help="glob pattern (default: *.png)"
    )

    parser.add_argument(
        "--width",
        type=positive_int,
        default=192,
        help="master width in pixels (default: 192)"
    )

    parser.add_argument(
        "--out",
        default="frames.npz",
        help="output archive path (default: frames.npz)"
    )

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    files = sorted(
        glob.glob(os.path.join(args.src, args.pattern)),
        key=natural_sort_key
    )

    if not files:
        parser.error(
            f"No frames found: {os.path.join(args.src, args.pattern)}"
        )

    try:
        frames = convert_frames(files, args.width)

    except ValueError as exc:
        parser.error(str(exc))

    try:
        save_frames(args.out, frames)

    except OSError as exc:
        parser.error(
            f"Cannot write output archive '{args.out}': {exc}"
        )

    size_mb = os.path.getsize(args.out) / 1e6

    print(
        f"Saved {args.out}: "
        f"{len(files)} frames of "
        f"{frames.shape[2]}x{frames.shape[1]} "
        f"({size_mb:.1f} MB)"
    )


if __name__ == "__main__":
    main()
