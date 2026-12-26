"""Draws the water with the graphics chip, into a picture in memory.

Uses the OpenGL that is part of every graphics driver, so nothing has to be installed.
The program that says how water looks is assets/water.glsl; the phone app and the browser
use the same one. Everything here belongs to one thread.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Mapping, Sequence
from ctypes import wintypes
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ASSETS = Path(__file__).with_name("assets")
SHADER = ASSETS / "water.glsl"
_VERTEX = b"#version 120\nvoid main() { gl_Position = gl_Vertex; }"

Value = float | Sequence[float]


class _PixelFormat(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.WORD),
        ("version", wintypes.WORD),
        ("flags", wintypes.DWORD),
        ("kind", ctypes.c_ubyte),
        ("colour_bits", ctypes.c_ubyte),
        ("rest", ctypes.c_ubyte * 30),
    )


class Painter:
    """Raises OSError where the graphics driver cannot do it (some remote and virtual PCs)."""

    _user: Any
    _gdi: Any
    _gl: Any
    _dc: Any
    _context: Any
    _window: Any
    _size: tuple[int, int]
    _program: int
    plain = False  # one simple step less: no twice as large picture that the chip shrinks

    def __init__(self, shader: Path | str = SHADER) -> None:
        """``shader``: the file with the program, or its text."""
        self._dc = self._context = self._window = None
        self._size = (0, 0)
        self._load()
        try:
            self._open()
            self._program = self._compile(
                shader if isinstance(shader, str) else shader.read_text(encoding="utf-8")
            )
        except BaseException:
            self.close()
            raise

    def _load(self) -> None:
        if sys.platform != "win32":
            raise OSError("Windows only")
        self._user = ctypes.WinDLL("user32", use_last_error=True)
        self._gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        self._gl = ctypes.WinDLL("opengl32", use_last_error=True)

    def _open(self) -> None:
        handle, gl = wintypes.HANDLE, self._gl
        create = self._user.CreateWindowExW
        create.restype = handle
        create.argtypes = (
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            *[ctypes.c_int] * 4,
            *[handle] * 3,
            ctypes.c_void_p,
        )
        self._user.GetDC.argtypes, self._user.GetDC.restype = (handle,), handle
        self._user.DestroyWindow.argtypes = (handle,)
        self._gdi.ChoosePixelFormat.argtypes = (handle, ctypes.POINTER(_PixelFormat))
        self._gdi.SetPixelFormat.argtypes = (handle, ctypes.c_int, ctypes.POINTER(_PixelFormat))
        gl.wglCreateContext.argtypes, gl.wglCreateContext.restype = (handle,), handle
        gl.wglMakeCurrent.argtypes = (handle, handle)
        gl.wglDeleteContext.argtypes = (handle,)
        gl.wglGetProcAddress.argtypes = (ctypes.c_char_p,)
        gl.wglGetProcAddress.restype = ctypes.c_void_p

        # Never shown; OpenGL only needs some window to belong to. A child of this special
        # parent gets no messages from other programs, which nobody here would answer.
        messages_only = handle(-3)
        self._window = create(0, "STATIC", "", 0, 0, 0, 1, 1, messages_only, None, None, None)
        self._dc = self._user.GetDC(self._window)
        draw_to_window, support_opengl = 0x4, 0x20
        wish = _PixelFormat(ctypes.sizeof(_PixelFormat), 1, draw_to_window | support_opengl, 0, 32)
        chosen = self._gdi.ChoosePixelFormat(self._dc, ctypes.byref(wish))
        if not chosen or not self._gdi.SetPixelFormat(self._dc, chosen, ctypes.byref(wish)):
            raise OSError("no picture format for OpenGL")
        self._context = gl.wglCreateContext(self._dc)
        if not self._context or not self._current():
            raise OSError("OpenGL does not start")
        self._tell()

    def _current(self) -> bool:
        return bool(self._gl.wglMakeCurrent(self._dc, self._context))

    def _tell(self) -> None:
        gl = self._gl
        gl.glGetString.argtypes, gl.glGetString.restype = (ctypes.c_uint,), ctypes.c_char_p
        chip, driver = (gl.glGetString(n) or b"?" for n in (0x1F01, 0x1F02))
        log.info("water: %s, %s", *(s.decode(errors="replace") for s in (chip, driver)))

    def _call(self, name: str, *kinds: Any, result: Any = None) -> Any:
        """A function newer than Windows' own OpenGL 1.1, from the graphics driver."""
        if sys.platform != "win32":
            raise OSError("Windows only")
        address = self._gl.wglGetProcAddress(name.encode())
        if not address or address in (1, 2, 3, ctypes.c_void_p(-1).value):
            raise OSError(f"the graphics driver has no {name}")
        return ctypes.WINFUNCTYPE(result, *kinds)(address)

    def _compile(self, source: str) -> int:
        uint, integer, pointer = ctypes.c_uint, ctypes.c_int, ctypes.c_void_p
        create = self._call("glCreateShader", uint, result=uint)
        give = self._call("glShaderSource", uint, integer, pointer, pointer)
        build = self._call("glCompileShader", uint)
        add = self._call("glAttachShader", uint, uint)
        ask = self._call("glGetProgramiv", uint, uint, pointer)
        log = self._call("glGetProgramInfoLog", uint, integer, pointer, ctypes.c_char_p)
        program: int = self._call("glCreateProgram", result=uint)()
        for kind, text in ((0x8B31, _VERTEX), (0x8B30, b"#version 120\n" + source.encode())):
            shader = create(kind)
            words = ctypes.c_char_p(text)
            give(shader, 1, ctypes.byref(words), None)
            build(shader)
            add(program, shader)
        self._call("glLinkProgram", uint)(program)
        done = integer(0)
        ask(program, 0x8B82, ctypes.byref(done))  # GL_LINK_STATUS
        if not done.value:
            why = ctypes.create_string_buffer(2000)
            log(program, 2000, None, why)
            raise OSError(f"the water cannot be drawn: {why.value.decode(errors='replace')}")
        self._call("glUseProgram", uint)(program)

        self._place = self._call("glGetUniformLocation", uint, ctypes.c_char_p, result=integer)
        floats = (integer, integer, ctypes.POINTER(ctypes.c_float))
        self._put = {n: self._call(f"glUniform{n}fv", *floats) for n in (1, 2, 3, 4)}
        self._places: dict[str, int] = {}
        self._new = {
            name: self._call(f"glGen{name}s", integer, ctypes.POINTER(uint))
            for name in ("Framebuffer", "Renderbuffer")
        }
        self._bind = {
            name: self._call(f"glBind{name}", uint, uint)
            for name in ("Framebuffer", "Renderbuffer")
        }
        self._room = self._call("glRenderbufferStorage", uint, uint, integer, integer)
        self._join = self._call("glFramebufferRenderbuffer", uint, uint, uint, uint)
        self._check = self._call("glCheckFramebufferStatus", uint, result=uint)
        self._shrink = self._call("glBlitFramebuffer", *[integer] * 8, ctypes.c_uint, ctypes.c_uint)
        # Drawn on the first; the second takes the same picture in its final size.
        self._sheets = (self._sheet(), self._sheet())
        return program

    def _sheet(self) -> tuple[int, int]:
        frame, room = ctypes.c_uint(0), ctypes.c_uint(0)
        self._new["Framebuffer"](1, ctypes.byref(frame))
        self._new["Renderbuffer"](1, ctypes.byref(room))
        return frame.value, room.value

    def _resize(self, width: int, height: int) -> None:
        self._size = max(width, self._size[0]), max(height, self._size[1])
        for frame, room in self._sheets:
            self._bind["Framebuffer"](0x8D40, frame)
            self._bind["Renderbuffer"](0x8D41, room)
            self._room(0x8D41, 0x8058, *self._size)  # GL_RGBA8
            self._join(0x8D40, 0x8CE0, 0x8D41, room)
            if self._check(0x8D40) != 0x8CD5:  # GL_FRAMEBUFFER_COMPLETE
                raise OSError("no picture memory for OpenGL")

    def paint(
        self,
        width: int,
        height: int,
        values: Mapping[str, Value],
        fine: int = 1,
        into: tuple[int, int] | None = None,
    ) -> bytes:
        """The picture, top row first: blue, green, red, alpha (colours premultiplied).

        ``fine``: 2 draws it twice as large and shrinks it, for smooth lines.
        ``into``: put it at this address instead, with this many pixels in a row.
        """
        if not self._current():
            raise OSError("the graphics driver went away")
        wide, high = width * fine, height * fine
        if wide > self._size[0] or high > self._size[1]:
            self._resize(wide, high)
        self._bind["Framebuffer"](0x8D40, self._sheets[0][0])
        self._gl.glViewport(0, 0, wide, high)
        for name, value in {**values, "u_down": 0.0}.items():
            numbers = [value] if isinstance(value, int | float) else list(value)
            if name not in self._places:
                self._places[name] = self._place(self._program, name.encode())
            data = (ctypes.c_float * len(numbers))(*numbers)
            self._put[len(numbers)](self._places[name], 1, data)
        gl = self._gl
        gl.glClear(0x4000)  # what the driver left in this memory must not be seen
        gl.glBegin(4)  # one triangle that covers all of it
        for x, y in ((-1, -1), (3, -1), (-1, 3)):
            gl.glVertex2i(x, y)
        gl.glEnd()
        if fine > 1:
            self._bind["Framebuffer"](0x8CA9, self._sheets[1][0])  # GL_DRAW_FRAMEBUFFER
            self._shrink(0, 0, wide, high, 0, 0, width, height, 0x4000, 0x2601)  # linear
            self._bind["Framebuffer"](0x8D40, self._sheets[1][0])
        gl.glPixelStorei(0x0D02, into[1] if into else 0)  # GL_PACK_ROW_LENGTH
        if into:
            gl.glReadPixels(0, 0, width, height, 0x80E1, 0x1401, ctypes.c_void_p(into[0]))
            return b""
        pixels = ctypes.create_string_buffer(width * height * 4)
        gl.glReadPixels(0, 0, width, height, 0x80E1, 0x1401, pixels)  # GL_BGRA, bytes
        return pixels.raw

    def close(self) -> None:
        if self._context:
            self._gl.wglMakeCurrent(None, None)
            self._gl.wglDeleteContext(self._context)
            self._context = None
        if self._window:
            self._user.DestroyWindow(self._window)
            self._window = None


class LinuxPainter(Painter):  # pragma: no cover - needs Linux
    """The same with EGL, which every graphics driver for Linux has."""

    _egl: Any

    def _load(self) -> None:
        self._egl = egl = ctypes.CDLL("libEGL.so.1")
        try:
            self._gl = ctypes.CDLL("libOpenGL.so.0")
        except OSError:  # a driver that is not made for several cards
            self._gl = ctypes.CDLL("libGL.so.1")
        pointer = ctypes.c_void_p
        for name in ("GetDisplay", "CreatePbufferSurface", "CreateContext", "GetProcAddress"):
            getattr(egl, f"egl{name}").restype = pointer
        egl.eglGetDisplay.argtypes = (pointer,)
        egl.eglInitialize.argtypes = (pointer, pointer, pointer)
        egl.eglChooseConfig.argtypes = (pointer, pointer, pointer, ctypes.c_int, pointer)
        egl.eglCreatePbufferSurface.argtypes = (pointer, pointer, pointer)
        egl.eglCreateContext.argtypes = (pointer, pointer, pointer, pointer)
        egl.eglMakeCurrent.argtypes = (pointer, pointer, pointer, pointer)
        egl.eglDestroyContext.argtypes = egl.eglDestroySurface.argtypes = (pointer, pointer)
        egl.eglGetProcAddress.argtypes = (ctypes.c_char_p,)

    def _open(self) -> None:
        egl, numbers = self._egl, ctypes.c_int
        self._dc = egl.eglGetDisplay(None)
        if not self._dc or not egl.eglInitialize(self._dc, None, None):
            self._dc = None
            raise OSError("no graphics driver")
        if not egl.eglBindAPI(0x30A2):  # EGL_OPENGL_API
            raise OSError("the graphics driver has no OpenGL")
        # A surface that is never shown (PBUFFER), OpenGL, and 8 bits for each colour.
        wish = (0x3033, 1, 0x3040, 8, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3021, 8, 0x3038)
        config, count = ctypes.c_void_p(), numbers(0)
        egl.eglChooseConfig(
            self._dc, (numbers * 13)(*wish), ctypes.byref(config), 1, ctypes.byref(count)
        )
        if not count.value:
            raise OSError("no picture format for OpenGL")
        size = (numbers * 5)(0x3057, 1, 0x3056, 1, 0x3038)
        self._window = egl.eglCreatePbufferSurface(self._dc, config, size)
        self._context = egl.eglCreateContext(self._dc, config, None, None)
        if not self._window or not self._context or not self._current():
            raise OSError("OpenGL does not start")
        self._tell()

    def _current(self) -> bool:
        return bool(self._egl.eglMakeCurrent(self._dc, self._window, self._window, self._context))

    def _call(self, name: str, *kinds: Any, result: Any = None) -> Any:
        address = self._egl.eglGetProcAddress(name.encode())
        if not address:
            raise OSError(f"the graphics driver has no {name}")
        return ctypes.CFUNCTYPE(result, *kinds)(address)

    def close(self) -> None:
        # The connection stays open: other parts of the program may share it.
        if self._dc:
            self._egl.eglMakeCurrent(self._dc, None, None, None)
        if self._context:
            self._egl.eglDestroyContext(self._dc, self._context)
            self._context = None
        if self._window:
            self._egl.eglDestroySurface(self._dc, self._window)
            self._window = None


class MacPainter(Painter):  # pragma: no cover - needs a Mac
    """The same with the OpenGL that is part of macOS."""

    def _load(self) -> None:
        self._gl = gl = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
        pointer = ctypes.c_void_p
        gl.CGLChoosePixelFormat.argtypes = (pointer, pointer, pointer)
        gl.CGLCreateContext.argtypes = (pointer, pointer, pointer)
        gl.CGLSetCurrentContext.argtypes = (pointer,)
        gl.CGLDestroyContext.argtypes = gl.CGLDestroyPixelFormat.argtypes = (pointer,)

    def _open(self) -> None:
        gl = self._gl
        # 8 bits for each colour, and the chip that saves the battery is good enough.
        wish = (ctypes.c_int * 7)(8, 24, 11, 8, 96, 101, 0)
        kind, count, context = ctypes.c_void_p(), ctypes.c_int(0), ctypes.c_void_p()
        gl.CGLChoosePixelFormat(wish, ctypes.byref(kind), ctypes.byref(count))
        if not kind:
            raise OSError("no picture format for OpenGL")
        gl.CGLCreateContext(kind, None, ctypes.byref(context))
        gl.CGLDestroyPixelFormat(kind)
        self._context = context.value
        if not self._context or not self._current():
            raise OSError("OpenGL does not start")
        self._tell()

    def _current(self) -> bool:
        return bool(self._gl.CGLSetCurrentContext(self._context) == 0)

    def _call(self, name: str, *kinds: Any, result: Any = None) -> Any:
        try:
            return ctypes.CFUNCTYPE(result, *kinds)((name, self._gl))
        except AttributeError as e:
            raise OSError(f"macOS has no {name}") from e

    def close(self) -> None:
        if self._context:
            self._gl.CGLSetCurrentContext(None)
            self._gl.CGLDestroyContext(self._context)
            self._context = None
