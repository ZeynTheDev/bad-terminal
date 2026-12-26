"""Cross-platform background audio for Bad Terminal.

Pygame is the primary playback backend.
Native and command-line players are fallback options.

    stop, backend = audio.start("badapple.mp3")
    ...
    problem = stop()
"""

import ctypes
import itertools
import os
import platform
import shutil
import subprocess
import sys
import tempfile

AUDIO_EXTS = (
    ".mp3",
    ".wav",
    ".ogg",
    ".flac",
    ".m4a",
    ".aac",
)

_MCI_COUNTER = itertools.count(1)


class AudioError(Exception):
    """No available backend could play the requested file."""


def _read_stderr(log_file):
    """Read captured stderr from an external player."""
    try:
        log_file.flush()
        log_file.seek(0)
        return log_file.read().decode(
            "utf-8",
            errors="replace"
        ).strip()

    except OSError:
        return ""


def _process_failure(name, code, log_file):
    """Build a useful error message for a failed player process."""
    detail = _read_stderr(log_file)

    message = f"{name} exited with code {code}."

    if detail:
        message += f" Details: {detail}"

    return message


def _spawn(cmd):
    """Launch a command-line player and detect immediate startup failures."""
    log_file = tempfile.TemporaryFile()

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=log_file,
        )

    except OSError:
        log_file.close()
        raise

    # Allow the player to initialize. An immediate non-zero exit
    # indicates that this backend could not start successfully.
    try:
        proc.wait(timeout=0.2)

    except subprocess.TimeoutExpired:
        pass

    else:
        code = proc.returncode

        if code not in (0, None):
            message = _process_failure(
                os.path.basename(cmd[0]),
                code,
                log_file,
            )
            log_file.close()
            raise AudioError(message)

        # A short audio file may have completed successfully already.
        log_file.close()
        return lambda: None

    stopped = False

    def stop():
        nonlocal stopped

        if stopped:
            return None

        stopped = True

        try:
            code = proc.poll()

            if code is None:
                # Playback termination is intentional when the video ends.
                try:
                    proc.terminate()
                except OSError:
                    pass

                try:
                    proc.wait(timeout=1)

                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

                return None

            if code != 0:
                return _process_failure(
                    os.path.basename(cmd[0]),
                    code,
                    log_file,
                )

            return None

        finally:
            log_file.close()

    return stop


def _cli(binary, args, exts=None):
    """Create a backend using an external command-line player."""

    def start(path):
        exe = shutil.which(binary)

        if not exe:
            raise AudioError(f"{binary} not found")

        ext = os.path.splitext(path)[1].lower()

        if exts and ext not in exts:
            raise AudioError(
                f"{binary} cannot play {ext} files"
            )

        return _spawn([exe, *args, path])

    return start


def _mci(path):
    """Windows built-in media playback using MCI."""
    if os.name != "nt":
        raise AudioError("MCI is only available on Windows.")

    if '"' in path:
        raise AudioError(
            "The file path must not contain a double quote."
        )

    try:
        winmm = ctypes.windll.winmm

    except (AttributeError, OSError) as exc:
        raise AudioError(
            f"Cannot access Windows multimedia API: {exc}"
        ) from exc

    # Use a unique alias to avoid conflicts between playback sessions.
    alias = f"badapple_{os.getpid()}_{next(_MCI_COUNTER)}"

    def send(command):
        buffer = ctypes.create_unicode_buffer(256)

        error_code = winmm.mciSendStringW(
            command,
            buffer,
            len(buffer),
            None,
        )

        if error_code:
            winmm.mciGetErrorStringW(
                error_code,
                buffer,
                len(buffer),
            )

            return buffer.value or f"MCI error {error_code}"

        return None

    problem = send(f'open "{path}" alias {alias}')

    if problem:
        raise AudioError(
            f"MCI could not open the file: {problem}"
        )

    problem = send(f"play {alias}")

    if problem:
        send(f"close {alias}")

        raise AudioError(
            f"MCI could not start playback: {problem}"
        )

    def stop():
        errors = []

        for command in (
            f"stop {alias}",
            f"close {alias}",
        ):
            problem = send(command)

            if problem:
                errors.append(problem)

        if errors:
            return "MCI cleanup failed: " + "; ".join(errors)

        return None

    return stop


def _pygame(path):
    """Primary Python-based audio backend."""
    os.environ.setdefault(
        "PYGAME_HIDE_SUPPORT_PROMPT",
        "1"
    )

    try:
        import pygame

    except ImportError as exc:
        raise AudioError(
            "pygame is not installed. "
            "Run: python -m pip install -r requirements.txt"
        ) from exc

    mixer = pygame.mixer

    try:
        if mixer.get_init() is None:
            mixer.init()

        mixer.music.load(path)
        mixer.music.play()

    except (pygame.error, OSError, AttributeError) as exc:
        try:
            mixer.quit()
        except (pygame.error, AttributeError):
            pass

        raise AudioError(
            f"pygame could not start playback: {exc}"
        ) from exc

    stopped = False

    def stop():
        nonlocal stopped

        if stopped:
            return None

        stopped = True
        errors = []

        for operation in (
            mixer.music.stop,
            mixer.music.unload,
        ):
            try:
                operation()

            except (pygame.error, AttributeError) as exc:
                errors.append(str(exc))

        try:
            if mixer.get_init() is not None:
                mixer.quit()

        except pygame.error as exc:
            errors.append(str(exc))

        if errors:
            return "pygame cleanup failed: " + "; ".join(errors)

        return None

    return stop


BACKENDS = {
    "pygame": _pygame,
    "mci": _mci,
    "afplay": _cli("afplay", []),
    "ffplay": _cli(
        "ffplay",
        ["-nodisp", "-autoexit", "-loglevel", "quiet"]
    ),
    "mpv": _cli(
        "mpv",
        ["--no-video", "--no-terminal"]
    ),
    "vlc": _cli(
        "cvlc",
        ["--play-and-exit", "--quiet"]
    ),
    "mpg123": _cli(
        "mpg123",
        ["-q"],
        {".mp3"}
    ),
    "paplay": _cli(
        "paplay",
        [],
        {".wav", ".ogg", ".flac"}
    ),
    "aplay": _cli(
        "aplay",
        ["-q"],
        {".wav"}
    ),
}


def _order():
    """Return platform-specific playback priority."""
    if sys.platform == "win32":
        return [
            "pygame",
            "mci",
            "ffplay",
            "mpv",
            "vlc",
        ]

    if sys.platform == "darwin":
        return [
            "pygame",
            "afplay",
            "ffplay",
            "mpv",
            "vlc",
        ]

    return [
        "pygame",
        "ffplay",
        "mpv",
        "vlc",
        "mpg123",
        "paplay",
        "aplay",
    ]


def _advice():
    """Provide platform-specific recovery suggestions."""
    message = (
        "Install project dependencies with "
        "`python -m pip install -r requirements.txt` "
        "and ensure an audio output device is available."
    )

    system = sys.platform

    if system == "win32":
        message += (
            " Optional alternatives include FFmpeg/ffplay, "
            "MPV, and VLC."
        )

    elif system == "darwin":
        message += (
            " macOS also provides afplay as a native alternative."
        )

    else:
        message += (
            " Optional alternatives include FFmpeg/ffplay, "
            "MPV, VLC, and mpg123."
        )

        if "microsoft" in platform.uname().release.lower():
            message += (
                " WSL additionally needs working Linux audio, "
                "usually through WSLg."
            )

    return message


def start(path):
    """Start playback and return (stop_function, backend_name)."""
    path = os.path.abspath(path)

    if not os.path.isfile(path):
        raise AudioError(
            f"Audio file not found: {path}"
        )

    reasons = []

    for name in _order():
        try:
            stop = BACKENDS[name](path)

            return stop, name

        except (AudioError, OSError) as exc:
            reasons.append(f"{name}: {exc}")

    raise AudioError(
        "No audio backend worked. "
        + _advice()
        + " Tried: "
        + "; ".join(reasons)
    )
