"""The microphone that is chosen in the sound settings of the Mac."""

from __future__ import annotations

import contextlib
import ctypes
import queue
import threading
from typing import Any

from jarvis_desktop.voice.hearing import BYTES, RATE
from jarvis_desktop.voice.microphone import MicrophoneError

NOT_ALLOWED = (
    "macOS does not let JARVIS use the microphone. Allow it in System Settings, under "
    "Privacy & Security, Microphone."
)
STOPPED = "The microphone stopped. Is it still connected?"
NONE_FOUND = "No microphone was found. Connect one, then try again."
_BUFFERS = 12
_ALLOWED, _NOT_ASKED = 3, 0


class _Format(ctypes.Structure):
    _fields_ = (
        ("rate", ctypes.c_double),
        *(
            (name, ctypes.c_uint32)
            for name in (
                *("kind", "flags", "bytes_a_packet", "frames_a_packet"),
                *("bytes_a_frame", "channels", "bits", "reserved"),
            )
        ),
    )


class _Buffer(ctypes.Structure):
    _fields_ = (
        ("room", ctypes.c_uint32),
        ("data", ctypes.c_void_p),
        ("size", ctypes.c_uint32),
        ("user", ctypes.c_void_p),
        ("packets_room", ctypes.c_uint32),
        ("packets", ctypes.c_void_p),
        ("packets_size", ctypes.c_uint32),
    )


_Heard = ctypes.CFUNCTYPE(
    None,
    *(ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_Buffer)),
    *(ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p),
)


def _camera() -> Any:  # pragma: no cover - Mac only
    """The part of macOS that also knows who may use the microphone."""
    import objc

    place = "/System/Library/Frameworks/AVFoundation.framework"
    objc.loadBundle("AVFoundation", {}, bundle_path=place)
    nothing, itself, yes_or_no = {"type": b"v"}, {"type": b"^v"}, {"type": b"Z"}
    answer = {"callable": {"retval": nothing, "arguments": {0: itself, 1: yes_or_no}}}
    objc.registerMetaDataForSelector(
        b"AVCaptureDevice",
        b"requestAccessForMediaType:completionHandler:",
        {"arguments": {3: answer}},
    )
    return objc.lookUpClass("AVCaptureDevice")


def allowed() -> bool:  # pragma: no cover - Mac only
    """Asks the person once, and waits for the answer."""
    device = _camera()
    now = int(device.authorizationStatusForMediaType_("soun"))
    if now != _NOT_ASKED:
        return now == _ALLOWED
    said = threading.Event()
    device.requestAccessForMediaType_completionHandler_("soun", lambda _ok: said.set())
    said.wait(60)
    return int(device.authorizationStatusForMediaType_("soun")) == _ALLOWED


def _library() -> Any:  # pragma: no cover - Mac only
    sound = ctypes.CDLL("/System/Library/Frameworks/AudioToolbox.framework/AudioToolbox")
    pointer, number = ctypes.c_void_p, ctypes.c_uint32
    sound.AudioQueueNewInput.argtypes = (
        *(ctypes.POINTER(_Format), _Heard, pointer, pointer, pointer, number),
        ctypes.POINTER(pointer),
    )
    sound.AudioQueueAllocateBuffer.argtypes = (
        *(pointer, number),
        ctypes.POINTER(ctypes.POINTER(_Buffer)),
    )
    sound.AudioQueueEnqueueBuffer.argtypes = (
        *(pointer, ctypes.POINTER(_Buffer), number),
        pointer,
    )
    sound.AudioQueueStart.argtypes = (pointer, pointer)
    sound.AudioQueueStop.argtypes = sound.AudioQueueDispose.argtypes = (pointer, ctypes.c_ubyte)
    return sound


class MacMicrophone:  # pragma: no cover - Mac only
    """On between ``with`` and its end. ``read`` gives one frame after the other."""

    def __enter__(self) -> MacMicrophone:
        if not allowed():
            raise MicrophoneError(NOT_ALLOWED)
        self._sound = _library()
        self._frames: queue.Queue[bytes] = queue.Queue(maxsize=200)
        self._on = True
        self._heard = _Heard(self._take)
        whole_packed = 4 | 8
        shape = _Format(RATE, int.from_bytes(b"lpcm"), whole_packed, 2, 1, 2, 1, 16, 0)
        self._queue = ctypes.c_void_p()
        if self._sound.AudioQueueNewInput(
            *(ctypes.byref(shape), self._heard, None, None, None, 0, ctypes.byref(self._queue))
        ):
            raise MicrophoneError(NONE_FOUND, None)
        for _ in range(_BUFFERS):
            buffer = ctypes.POINTER(_Buffer)()
            self._sound.AudioQueueAllocateBuffer(self._queue, BYTES, ctypes.byref(buffer))
            self._sound.AudioQueueEnqueueBuffer(self._queue, buffer, 0, None)
        if self._sound.AudioQueueStart(self._queue, None):
            self._sound.AudioQueueDispose(self._queue, 1)
            raise MicrophoneError(NONE_FOUND, None)
        return self

    def _take(self, _user: Any, sound: Any, buffer: Any, *_rest: Any) -> None:
        """Called by macOS in a thread of its own."""
        piece = buffer.contents
        if piece.size:
            with contextlib.suppress(queue.Full):  # nobody reads: that sound is lost
                self._frames.put_nowait(ctypes.string_at(piece.data, piece.size))
        if self._on:
            self._sound.AudioQueueEnqueueBuffer(sound, buffer, 0, None)

    def read(self) -> bytes:
        try:
            return self._frames.get(timeout=2)
        except queue.Empty:
            raise MicrophoneError(STOPPED, None) from None

    def __exit__(self, *_error: object) -> None:
        self._on = False
        self._sound.AudioQueueStop(self._queue, 1)
        self._sound.AudioQueueDispose(self._queue, 1)
