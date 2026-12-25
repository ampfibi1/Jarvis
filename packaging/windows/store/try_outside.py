"""Run inside the installed package (see try_msix.ps1): do programs that JARVIS starts see
the person's real AppData folder, and not the package's own copy of it?"""

import os
import sys
import traceback
from pathlib import Path

name, notes = sys.argv[1:]
with open(Path(notes) / f"{name}.log", "w", encoding="utf8") as log:  # nobody sees a window here
    try:
        from jarvis_desktop.tools import package

        log.write(f"inside the package: {package.family_name()}\n")
        if not package.is_packaged():
            raise SystemExit("this does not run inside the package")
        marker = Path(os.environ["LOCALAPPDATA"]) / f"{name}.txt"
        code = "import sys; open(sys.argv[1], 'w').write('outside')"
        pid = package.start([sys.executable, "-c", code, str(marker)])
        log.write(f"started {pid}\n")
    except BaseException:
        traceback.print_exc(file=log)
