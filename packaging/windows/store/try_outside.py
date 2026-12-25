"""Run inside the installed package (see build.yml): do programs that JARVIS starts see the
person's real AppData folder, and not the package's own copy of it?"""

import os
import sys
from pathlib import Path

from jarvis_desktop.tools import package

if not package.is_packaged():
    raise SystemExit("this does not run inside the package")
marker = Path(os.environ["LOCALAPPDATA"]) / f"{sys.argv[1]}.txt"
code = "import sys; open(sys.argv[1], 'w').write('outside')"
package.start([sys.executable, "-c", code, str(marker)])
