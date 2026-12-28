"""The file of the English listener: downloaded once, compared, unpacked.

It is not in the setup file, because only people who talk English to the PC need it.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import httpx

from jarvis_desktop import proxy

log = logging.getLogger(__name__)

NAME = "vosk-model-small-en-us-0.15"
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"
SIZE = 41_205_931
SHA256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
LARGEST = 100_000_000  # unpacked
PART = "listener-part-"


class ListenerFileError(Exception):
    pass


def folder(data_dir: Path) -> Path | None:
    """Where the listener is, if it is there. It gets this name only when it is complete."""
    where = data_dir / "listener" / NAME
    return where if where.is_dir() else None


def fetch(data_dir: Path, transport: httpx.BaseTransport | None = None) -> Path:
    """Takes as long as the internet needs. Raises ListenerFileError and leaves nothing."""
    for old in data_dir.glob(f"{PART}*"):
        shutil.rmtree(old, ignore_errors=True)
    try:
        part = Path(tempfile.mkdtemp(prefix=PART, dir=data_dir))
    except OSError as e:
        raise ListenerFileError("no place for the listener") from e
    try:
        _download(part / "file.zip", transport)
        _unpack(part / "file.zip", part / "listener")
        target = data_dir / "listener"
        if target.exists():  # not complete, or folder() had found it
            shutil.rmtree(target)
        (part / "listener").rename(target)
    except (httpx.HTTPError, OSError, zipfile.BadZipFile, NotImplementedError) as e:
        raise ListenerFileError(f"no listener: {type(e).__name__}") from e
    finally:
        shutil.rmtree(part, ignore_errors=True)
    return data_dir / "listener" / NAME


def _download(file: Path, transport: httpx.BaseTransport | None) -> None:
    digest, size = hashlib.sha256(), 0
    # No redirects: the file comes from this address or not at all.
    with (
        httpx.Client(transport=transport, timeout=30, trust_env=proxy.usable()) as web,
        web.stream("GET", URL) as answer,
    ):
        answer.raise_for_status()
        with file.open("wb") as out:
            for piece in answer.iter_bytes(1 << 18):
                size += len(piece)
                if size > SIZE:
                    break
                digest.update(piece)
                out.write(piece)
    if size != SIZE or digest.hexdigest() != SHA256:
        raise ListenerFileError("the listener does not match its checksum")


def _unpack(file: Path, into: Path) -> None:
    with zipfile.ZipFile(file) as z:
        entries = z.infolist()
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if path.parts[:1] != (NAME,) or ".." in path.parts or set(entry.filename) & set(":\\"):
                raise ListenerFileError("a strange name in the listener's file")
        if sum(e.file_size for e in entries) > LARGEST:
            raise ListenerFileError("the listener is too large")
        z.extractall(into)
