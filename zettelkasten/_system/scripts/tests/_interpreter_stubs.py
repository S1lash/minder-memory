"""A `PATH` whose only Python is called `python`, or that holds none at all."""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import List

_TOOLS: List[Path] = []


def tools_without_python() -> Path:
    """The system's commands, linked into one folder, with every Python left out."""
    if not _TOOLS:
        folder = Path(tempfile.mkdtemp(prefix="tools-"))
        atexit.register(shutil.rmtree, str(folder), ignore_errors=True)
        for source in (Path("/usr/bin"), Path("/bin"), Path("/usr/sbin"), Path("/sbin")):
            for tool in source.iterdir() if source.is_dir() else ():
                target = folder / tool.name
                if not tool.name.startswith(("py", "idle")) and not target.is_symlink():
                    target.symlink_to(tool)
        _TOOLS.append(folder)
    return _TOOLS[0]


def python_only_path(tmp: Path) -> str:
    """`python3` is a launcher that fails, `python` works — a common Windows machine."""
    folder = tmp / "python-only"
    folder.mkdir(exist_ok=True)
    for name, text in (("python3", "#!/bin/sh\nexit 9\n"),
                       ("python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')):
        stub = folder / name
        stub.write_text(text, encoding="utf-8")
        stub.chmod(0o755)
    return os.pathsep.join([str(folder), str(tools_without_python())])
