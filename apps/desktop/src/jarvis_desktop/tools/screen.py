"""Pictures of the screen, the same way on Windows and on Linux with X11 (mss + Pillow)."""

from __future__ import annotations

import io

from jarvis_desktop.tools.desktop import DesktopError, ImageFormat, Picture, Rect, Screenshot


class ScreenPictures:  # pragma: no cover - needs a real screen
    def monitors(self) -> list[Rect]:
        import mss

        with mss.MSS() as sct:
            return [
                Rect(m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"])
                for m in sct.monitors[1:]
            ]

    def picture(
        self, monitor: int = 0, max_width: int = 1600, unless: bytes = b""
    ) -> Picture | None:
        import mss
        from PIL import Image

        with mss.MSS() as sct:
            if monitor >= len(sct.monitors):
                raise DesktopError("no such monitor")
            mon = sct.monitors[monitor]
            shot = sct.grab(mon)
            raw = bytes(shot.bgra)
        if raw == unless:
            return None
        img = Image.frombytes("RGB", shot.size, raw, "raw", "BGRX")
        scale = 1.0
        if img.width > max_width:
            scale = max_width / img.width
            img = img.resize((max_width, round(img.height * scale)), Image.Resampling.LANCZOS)
        return Picture(img, mon["left"], mon["top"], monitor, scale, raw)

    def capture(
        self, monitor: int = 0, max_width: int = 1600, fmt: ImageFormat = "png"
    ) -> Screenshot:
        shot = self.picture(monitor, max_width)
        if shot is None:
            raise DesktopError("there is no picture of the screen")
        img = shot.image
        buf = io.BytesIO()
        if fmt == "jpeg":
            img.save(buf, format="JPEG", quality=70, optimize=False)
        else:
            img.save(buf, format="PNG")
        return Screenshot(
            buf.getvalue(),
            img.width,
            img.height,
            shot.origin_x,
            shot.origin_y,
            monitor,
            shot.scale,
            mime=f"image/{fmt}",
        )

    def capture_region(
        self, left: int, top: int, width: int, height: int, enlarge: int = 1
    ) -> Screenshot:
        import mss
        from PIL import Image

        with mss.MSS() as sct:
            shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if enlarge > 1:
            size = (img.width * enlarge, img.height * enlarge)
            img = img.resize(size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=75)
        scale = float(enlarge)
        return Screenshot(buf.getvalue(), img.width, img.height, left, top, 0, scale, "image/jpeg")
