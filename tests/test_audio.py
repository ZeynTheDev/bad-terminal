import os
import subprocess
import tempfile
import types
import unittest

from unittest.mock import patch

import audio


class FakeMusic:

    def __init__(self):
        self.loaded = None
        self.playing = False
        self.unloaded = False

    def load(self, path):
        self.loaded = path

    def play(self):
        self.playing = True

    def stop(self):
        self.playing = False

    def unload(self):
        self.unloaded = True


class FakeMixer:

    def __init__(self):
        self.initialized = False
        self.music = FakeMusic()

    def get_init(self):
        return (44100, -16, 2) if self.initialized else None

    def init(self):
        self.initialized = True

    def quit(self):
        self.initialized = False


class AudioBackendTests(unittest.TestCase):

    def create_fake_pygame(self, mixer):
        class FakePygameError(Exception):
            pass

        return types.SimpleNamespace(
            error=FakePygameError,
            mixer=mixer,
        )

    def test_pygame_backend_starts_and_stops(self):
        mixer = FakeMixer()
        pygame = self.create_fake_pygame(mixer)

        with tempfile.NamedTemporaryFile() as track:
            with patch.dict("sys.modules", {"pygame": pygame}):
                stop = audio._pygame(track.name)

                self.assertTrue(mixer.initialized)
                self.assertEqual(mixer.music.loaded, track.name)
                self.assertTrue(mixer.music.playing)

                self.assertIsNone(stop())

                self.assertFalse(mixer.initialized)
                self.assertTrue(mixer.music.unloaded)

                # Repeated cleanup should be harmless.
                self.assertIsNone(stop())

    def test_pygame_initialization_failure(self):
        mixer = FakeMixer()
        pygame = self.create_fake_pygame(mixer)

        def fail_init():
            raise pygame.error("No audio device")

        mixer.init = fail_init

        with tempfile.NamedTemporaryFile() as track:
            with patch.dict("sys.modules", {"pygame": pygame}):
                with self.assertRaisesRegex(
                    audio.AudioError,
                    "No audio device"
                ):
                    audio._pygame(track.name)

    def test_missing_audio_file(self):
        with self.assertRaisesRegex(
            audio.AudioError,
            "Audio file not found"
        ):
            audio.start("/this/file/does/not/exist.mp3")

    def test_pygame_is_first_backend(self):
        expected = [
            "pygame",
            "mci",
            "ffplay",
            "mpv",
            "vlc",
        ]

        with patch("audio.sys.platform", "win32"):
            self.assertEqual(audio._order(), expected)

    def test_mac_has_native_fallback(self):
        with patch("audio.sys.platform", "darwin"):
            order = audio._order()

        self.assertEqual(order[0], "pygame")
        self.assertIn("afplay", order)

    def test_linux_has_pygame_first(self):
        with patch("audio.sys.platform", "linux"):
            order = audio._order()

        self.assertEqual(order[0], "pygame")
        self.assertIn("ffplay", order)

    def test_fallback_after_backend_failure(self):
        def broken_backend(path):
            raise audio.AudioError("simulated failure")

        def working_backend(path):
            return lambda: None

        with tempfile.NamedTemporaryFile() as track:
            with patch(
                "audio._order",
                return_value=["broken", "working"]
            ):
                with patch.dict(
                    audio.BACKENDS,
                    {
                        "broken": broken_backend,
                        "working": working_backend,
                    }
                ):
                    stop, backend = audio.start(track.name)

            self.assertEqual(backend, "working")
            self.assertIsNone(stop())

    def test_all_backend_failures_are_reported(self):
        def broken_backend(path):
            raise audio.AudioError("simulated failure")

        with tempfile.NamedTemporaryFile() as track:
            with patch(
                "audio._order",
                return_value=["broken"]
            ):
                with patch.dict(
                    audio.BACKENDS,
                    {"broken": broken_backend}
                ):
                    with self.assertRaisesRegex(
                        audio.AudioError,
                        "simulated failure"
                    ):
                        audio.start(track.name)


class SubprocessBackendTests(unittest.TestCase):

    def test_immediate_process_failure_contains_stderr(self):

        class FailedProcess:

            returncode = 1

            def wait(self, timeout=None):
                return 1

            def poll(self):
                return 1

        def fake_popen(command, **kwargs):
            kwargs["stderr"].write(
                b"simulated audio device failure"
            )
            return FailedProcess()

        with patch(
            "audio.subprocess.Popen",
            side_effect=fake_popen
        ):
            with self.assertRaisesRegex(
                audio.AudioError,
                "simulated audio device failure"
            ):
                audio._spawn(["fake-player", "song.mp3"])

    def test_running_process_can_be_stopped(self):

        class RunningProcess:

            def __init__(self, command):
                self.command = command
                self.returncode = None
                self.terminated = False

            def wait(self, timeout=None):
                if self.returncode is None:
                    if timeout == 0.2:
                        raise subprocess.TimeoutExpired(
                            self.command,
                            timeout
                        )

                    self.returncode = -15

                return self.returncode

            def poll(self):
                return self.returncode

            def terminate(self):
                self.terminated = True
                self.returncode = -15

            def kill(self):
                self.returncode = -9

        process = RunningProcess(["fake-player"])

        with patch(
            "audio.subprocess.Popen",
            return_value=process
        ):
            stop = audio._spawn(["fake-player", "song.mp3"])

        self.assertIsNone(stop())
        self.assertTrue(process.terminated)

    def test_successfully_completed_process(self):

        class CompletedProcess:

            returncode = 0

            def wait(self, timeout=None):
                return 0

        with patch(
            "audio.subprocess.Popen",
            return_value=CompletedProcess()
        ):
            stop = audio._spawn(["fake-player", "short.wav"])

        self.assertIsNone(stop())


if __name__ == "__main__":
    unittest.main()
