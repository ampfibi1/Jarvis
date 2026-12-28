"""Fetch the English listener for tests, if it is not there yet, and print where it is."""

import sys
from pathlib import Path

from jarvis_desktop.voice import listener_file

place = Path(sys.argv[1])
print(listener_file.folder(place) or listener_file.fetch(place))
