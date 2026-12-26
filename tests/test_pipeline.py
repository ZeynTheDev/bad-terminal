import argparse
import tempfile
import unittest
from pathlib import Path

import os
import main

from unittest.mock import patch

import numpy as np
from PIL import Image

from convert import (
    convert_frames,
    natural_sort_key,
    positive_int,
    save_frames,
)

from main import (
    finite_float,
    positive_finite_float,
    load_frames,
)


class ConverterTests(unittest.TestCase):

    def test_natural_sorting(self):
        filenames = [
            "frame10.png",
            "frame2.png",
            "frame1.png",
            "frame11.png",
        ]

        result = sorted(filenames, key=natural_sort_key)

        self.assertEqual(
            result,
            [
                "frame1.png",
                "frame2.png",
                "frame10.png",
                "frame11.png",
            ]
        )

    def test_positive_width_validation(self):
        self.assertEqual(positive_int("64"), 64)

        for value in ("0", "-1", "invalid", "1.5"):
            with self.subTest(value=value):
                with self.assertRaises(argparse.ArgumentTypeError):
                    positive_int(value)

    def test_empty_frame_list(self):
        with self.assertRaisesRegex(ValueError, "No input frames"):
            convert_frames([], 64)

    def test_invalid_width(self):
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            convert_frames(["unused.png"], 0)

    def test_unreadable_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.png"
            path.write_text("not a valid image")

            with self.assertRaisesRegex(ValueError, "Cannot read"):
                convert_frames([str(path)], 64)

    def test_inconsistent_frame_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "frame1.png"
            second = Path(tmp) / "frame2.png"

            Image.new("RGB", (16, 16)).save(first)
            Image.new("RGB", (16, 12)).save(second)

            with self.assertRaisesRegex(
                ValueError,
                "Inconsistent frame dimensions"
            ):
                convert_frames(
                    [str(first), str(second)],
                    8
                )

    def test_conversion_and_output_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "frame1.png"
            output = Path(tmp) / "frames.custom"

            Image.new("RGB", (16, 16), color="white").save(source)

            frames = convert_frames([str(source)], 8)
            save_frames(str(output), frames)

            self.assertTrue(output.is_file())
            self.assertFalse(
                Path(str(output) + ".npz").exists()
            )

            with np.load(str(output)) as archive:
                saved = archive["frames"]

            self.assertEqual(saved.shape, (1, 8, 8))
            self.assertEqual(saved.dtype, np.uint8)


class ArgumentValidationTests(unittest.TestCase):

    def test_positive_finite_float(self):
        self.assertEqual(
            positive_finite_float("15"),
            15.0
        )

        self.assertEqual(
            positive_finite_float("1.5"),
            1.5
        )

    def test_reject_invalid_positive_floats(self):
        for value in ("0", "-1", "nan", "inf", "-inf"):
            with self.subTest(value=value):
                with self.assertRaises(argparse.ArgumentTypeError):
                    positive_finite_float(value)

    def test_finite_offset_accepts_negative_values(self):
        self.assertEqual(
            finite_float("-0.5"),
            -0.5
        )

    def test_finite_offset_rejects_non_finite_values(self):
        for value in ("nan", "inf", "-inf"):
            with self.subTest(value=value):
                with self.assertRaises(argparse.ArgumentTypeError):
                    finite_float(value)

class AudioDiscoveryTests(unittest.TestCase):

    def test_find_audio_uses_script_directory(self):
        expected = os.path.join(main.HERE, "badapple.mp3")

        def is_expected_file(path):
            return path == expected

        with patch(
            "main.os.getcwd",
            return_value="/tmp/another-directory"
        ):
            with patch(
                "main.os.path.isfile",
                side_effect=is_expected_file
            ):
                self.assertEqual(main.find_audio(), expected)

class FrameArchiveTests(unittest.TestCase):

    def save_archive(self, path, **arrays):
        with open(path, "wb") as output:
            np.savez_compressed(output, **arrays)

    def test_load_valid_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames.npz"

            expected = np.zeros((10, 8, 8), dtype=np.uint8)
            self.save_archive(path, frames=expected)

            actual = load_frames(str(path))

            self.assertEqual(actual.shape, expected.shape)
            self.assertEqual(actual.dtype, np.uint8)

    def test_missing_frames_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.npz"

            self.save_archive(
                path,
                other=np.zeros((10, 8, 8), dtype=np.uint8)
            )

            with self.assertRaisesRegex(
                ValueError,
                "does not contain a 'frames' array"
            ):
                load_frames(str(path))

    def test_malformed_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.npz"
            path.write_text("this is not an NPZ archive")

            with self.assertRaisesRegex(
                ValueError,
                "Cannot read frame archive"
            ):
                load_frames(str(path))

    def test_reject_empty_archive_array(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.npz"

            self.save_archive(
                path,
                frames=np.zeros((0, 8, 8), dtype=np.uint8)
            )

            with self.assertRaisesRegex(
                ValueError,
                "empty dimension"
            ):
                load_frames(str(path))

    def test_reject_wrong_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrong_shape.npz"

            self.save_archive(
                path,
                frames=np.zeros((8, 8), dtype=np.uint8)
            )

            with self.assertRaisesRegex(
                ValueError,
                "expected 3 dimensions"
            ):
                load_frames(str(path))

    def test_reject_wrong_dtype(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrong_dtype.npz"

            self.save_archive(
                path,
                frames=np.zeros((10, 8, 8), dtype=np.int16)
            )

            with self.assertRaisesRegex(
                ValueError,
                "expected uint8"
            ):
                load_frames(str(path))

    def test_reject_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.npz"

            with self.assertRaisesRegex(
                ValueError,
                "not found"
            ):
                load_frames(str(path))


if __name__ == "__main__":
    unittest.main()
