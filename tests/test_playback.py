import io
import os
import unittest
from unittest.mock import patch

import numpy as np

import main


class PlaybackTimingTests(unittest.TestCase):

    def test_frame_index_before_start(self):
        self.assertIsNone(
            main.frame_index_at(-0.5, 15)
        )

    def test_frame_index_at_start(self):
        self.assertEqual(
            main.frame_index_at(0, 15),
            0
        )

    def test_frame_index_after_start(self):
        self.assertEqual(
            main.frame_index_at(0.5, 15),
            7
        )

    def test_negative_offset_can_skip_initial_frames(self):
        self.assertEqual(
            main.frame_index_at(0.5, 15),
            7
        )


class TerminalGeometryTests(unittest.TestCase):

    def test_small_terminal_dimensions(self):
        terminal_sizes = [
            (1, 1),
            (2, 2),
            (10, 5),
            (80, 24),
        ]

        for width, height in terminal_sizes:
            with self.subTest(
                terminal_width=width,
                terminal_height=height
            ):
                cols, rows = main.fit(
                    width,
                    height,
                    aspect=16 / 9,
                    cell_ratio=2.0
                )

                self.assertGreaterEqual(cols, 1)
                self.assertGreaterEqual(rows, 1)

                self.assertLessEqual(
                    cols,
                    max(1, width - 1)
                )

                self.assertLessEqual(
                    rows,
                    max(1, height - 1)
                )


class RenderingTests(unittest.TestCase):

    def setUp(self):
        self.frame = np.array(
            [
                [0, 255],
                [255, 0],
            ],
            dtype=np.uint8
        )

    def test_ascii_rendering(self):
        result = main.render(
            self.frame,
            2,
            2,
            "ascii",
            False,
            10,
            5
        )

        self.assertIsInstance(result, str)
        self.assertTrue(result)

    def test_block_rendering(self):
        result = main.render(
            self.frame,
            2,
            1,
            "block",
            False,
            10,
            5
        )

        self.assertIsInstance(result, str)
        self.assertTrue(
            any(character in result for character in "▄▀█")
        )


class TerminalLifecycleTests(unittest.TestCase):

    def test_reject_non_interactive_output(self):
        stream = io.StringIO()

        with self.assertRaisesRegex(
            ValueError,
            "interactive terminal"
        ):
            main.require_interactive_terminal(stream)

    def test_accept_interactive_output(self):

        class FakeTerminal:
            def isatty(self):
                return True

        main.require_interactive_terminal(FakeTerminal())

    def test_terminal_restored_when_audio_cleanup_fails(self):
        output = io.StringIO()

        def broken_stop():
            raise RuntimeError("simulated audio cleanup failure")

        clock = iter([
            10.0,  # Playback start
            10.0,  # First frame
            10.1,  # End playback
        ])

        frames = np.zeros(
            (1, 2, 2),
            dtype=np.uint8
        )

        with patch.object(main.sys, "stdout", output):
            with patch(
                "main.audio.start",
                return_value=(broken_stop, "test")
            ):
                with patch(
                    "main.shutil.get_terminal_size",
                    return_value=os.terminal_size((20, 10))
                ):
                    with patch(
                        "main.time.perf_counter",
                        side_effect=lambda: next(clock)
                    ):
                        main.play(
                            frames,
                            15.0,
                            "ascii",
                            False,
                            2.0,
                            "fake.mp3",
                            0.0
                        )

        terminal_output = output.getvalue()

        self.assertIn(
            "\x1b[?1049h",
            terminal_output
        )

        self.assertIn(
            "\x1b[?25h\x1b[?1049l",
            terminal_output
        )


if __name__ == "__main__":
    unittest.main()
