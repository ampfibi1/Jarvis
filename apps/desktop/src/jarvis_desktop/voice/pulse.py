"""The microphone that is chosen in the sound settings of Linux.

Through the library of PulseAudio, which every desktop has; PipeWire answers it too.
"""

from __future__ import annotations

import ctypes
from typing import Any

from jarvis_desktop.voice.hearing import BYTES, RATE
from jarvis_desktop.voice.microphone import MicrophoneError

_RECORD, _S16LE = 2, 3
_ACCESS, _NOT_THERE = 1, 5
STOPPED = "The microphone stopped. Is it still connected?"
NONE_FOUND = "No microphone was found. Connect one, then try again."


class _Format(ctypes.Structure):
    _fields_ = (("format", ctypes.c_int), ("rate", ctypes.c_uint32), ("channels", ctypes.c_uint8))


class _Buffer(ctypes.Structure):
    _fields_ = tuple(
        (name, ctypes.c_uint32) for name in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")
    )


def _library() -> Any:
    try:
        pulse = ctypes.CDLL("libpulse-simple.so.0")
    except OSError as e:
        raise MicrophoneError(
            "This PC has no sound system that JARVIS knows. Install PulseAudio or PipeWire.", None
        ) from e
    text, pointer = ctypes.c_char_p, ctypes.c_void_p
    pulse.pa_simple_new.restype = pointer
    pulse.pa_simple_new.argtypes = (
        *(text, text, ctypes.c_int, text, text),
        *(ctypes.POINTER(_Format), pointer, ctypes.POINTER(_Buffer), ctypes.POINTER(ctypes.c_int)),
    )
    pulse.pa_simple_read.argtypes = (pointer, pointer, ctypes.c_size_t, pointer)
    pulse.pa_simple_free.argtypes = (pointer,)
    pulse.pa_simple_free.restype = None
    return pulse


class PulseMicrophone:
    """On between ``with`` and its end. ``read`` gives one frame after the other."""

    def __enter__(self) -> PulseMicrophone:
        self._pulse = _library()
        as_it_comes = 0xFFFFFFFF
        sound = _Format(_S16LE, RATE, 1)
        buffer = _Buffer(BYTES * 30, as_it_comes, as_it_comes, as_it_comes, BYTES)
        problem = ctypes.c_int(0)
        self._stream = self._pulse.pa_simple_new(
            *(None, b"JARVIS", _RECORD, None, b"Listening"),
            *(ctypes.byref(sound), None, ctypes.byref(buffer), ctypes.byref(problem)),
        )
        if not self._stream:
            if problem.value == _ACCESS:
                raise MicrophoneError("This PC does not let JARVIS use the microphone.", None)
            raise MicrophoneError(NONE_FOUND, None)
        return self

    def read(self) -> bytes:
        frame = ctypes.create_string_buffer(BYTES)
        if self._pulse.pa_simple_read(self._stream, frame, BYTES, None) < 0:
            raise MicrophoneError(STOPPED, None)
        return frame.raw

    def __exit__(self, *_error: object) -> None:
        self._pulse.pa_simple_free(self._stream)
        self._stream = None
