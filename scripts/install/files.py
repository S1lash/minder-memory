"""Every write of the installer, each of them whole or absent.

A stop between two calls — a kill, a full disk — leaves either the old entry or the new
one, or a leftover under a name only this module gives out, which `sweep` removes on the
next run. Such a name cannot be guessed and is created, never opened, so nothing that waits
at it is written through or lost.

Between reading an entry and replacing it somebody else may write it. A caller that builds
the new content from the old passes what it read (`was`, from `snapshot`), and a difference
raises `Changed` instead of losing the other's text. Nothing here decides anything.
"""

import errno
import hashlib
import os
import re
import secrets
import shutil
import stat
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Mapping, Optional, Union

from lib.manifest import is_build_artifact

NEW, OLD = ".minder-new", ".minder-old"
_LEFTOVER = re.compile(r"\.(?P<name>.+?)(?:\.[0-9a-f]{16})?\.minder-(?:new|old)", re.DOTALL)

# A file's bytes, or a folder's files by relative POSIX path.
Content = Union[bytes, Mapping[str, bytes]]


class LinksRefused(Exception):
    """This system does not let us create symbolic links."""


class Changed(OSError):
    """The entry is not what was read any more: replacing it would lose somebody's text."""


ANY = object()      # `was` of a caller for whom it does not matter what stands there


def _plain(name: str) -> str:
    return name.lstrip(".")


def _beside(path: Path, suffix: str) -> Path:
    return path.parent / f".{_plain(path.name)}.{secrets.token_hex(8)}{suffix}"


def is_real_dir(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _rm(path: Path) -> None:
    if is_real_dir(path):
        shutil.rmtree(str(path))
    elif os.path.lexists(path):
        os.unlink(path)


def read(path: Path) -> Content:
    """What stands at `path`; a link inside a folder reads as its target's name."""
    if not path.is_dir():
        return path.read_bytes()
    out: Dict[str, bytes] = {}
    for base, dirs, names in os.walk(path):
        dirs.sort()
        linked = [d for d in dirs if (Path(base) / d).is_symlink()]
        for name in sorted(names) + linked:
            item = Path(base) / name
            rel = item.relative_to(path).as_posix()
            if not is_build_artifact(rel):
                out[rel] = b"link:" + os.fsencode(os.readlink(item)) if item.is_symlink() \
                    else item.read_bytes()
    return out


def digest(content: Content) -> str:
    if isinstance(content, bytes):
        return hashlib.sha256(content).hexdigest()
    whole = hashlib.sha256()
    for rel in sorted(content):
        whole.update(f"{rel}\0{hashlib.sha256(content[rel]).hexdigest()}\n".encode("utf-8"))
    return whole.hexdigest()


def _drop(new: Path) -> None:
    """Take back a new entry that did not get its place; the reason it did not is what counts."""
    try:
        _rm(new)
    except OSError:
        pass


def snapshot(path: Path) -> Optional[Content]:
    """What stands at `path` itself, a link as the name it holds; None where nothing does."""
    if path.is_symlink():
        return b"link:" + os.fsencode(os.readlink(path))
    return read(path) if path.exists() else None


def _unchanged(path: Path, was: Any) -> None:
    if was is not ANY and snapshot(path) != was:
        raise Changed("changed while this ran, run it again")


def _write_new(path: Path, data: bytes, mode: int = 0o666) -> None:
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, mode)) as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _swap_in(new: Path, path: Path, aside: Optional[Path], was: Any) -> None:
    """`new` takes the place of `path`, which goes to `aside` if one is given.

    A folder cannot be replaced in one step, so it is two.
    """
    _unchanged(path, was)
    if aside is not None:
        move(path, aside)
        os.replace(new, path)
    elif is_real_dir(path) or (os.path.lexists(path) and (is_real_dir(new) or
                                                        os.name == "nt" and path.is_dir())):
        old = _beside(path, OLD)
        os.replace(path, old)
        os.replace(new, path)
        _rm(old)
    else:
        os.replace(new, path)


def write(path: Path, data: bytes, was: Any = ANY) -> None:
    """Write through a link, beside the real file, keeping its mode. `was` is the real file's."""
    real = Path(os.path.realpath(path))
    real.parent.mkdir(parents=True, exist_ok=True)
    new = _beside(real, NEW)
    mode = stat.S_IMODE(real.stat().st_mode) if real.exists() else None
    try:
        _write_new(new, data, 0o666 if mode is None else mode | stat.S_IWUSR)
        if mode is not None:
            os.chmod(new, mode)
        _unchanged(real, was)
        os.replace(new, real)
    except BaseException:
        _drop(new)
        raise


def copy(path: Path, content: Content, aside: Optional[Path] = None, was: Any = ANY) -> None:
    new = _beside(path, NEW)
    try:
        if isinstance(content, bytes):
            _write_new(new, content)
        else:
            os.mkdir(new)
            for rel, data in content.items():
                item = new / rel
                item.parent.mkdir(parents=True, exist_ok=True)
                _write_new(item, data)
        _swap_in(new, path, aside, was)
    except BaseException:
        _drop(new)
        raise


def link(path: Path, target: Path, aside: Optional[Path] = None, was: Any = ANY) -> None:
    new = _beside(path, NEW)
    try:
        os.symlink(str(target), str(new), target_is_directory=target.is_dir())
    except NotImplementedError as exc:
        raise LinksRefused(str(exc)) from exc
    except OSError as exc:
        if exc.errno in (errno.EPERM, errno.ENOTSUP, errno.ENOSYS) \
                or getattr(exc, "winerror", None) == 1314:
            raise LinksRefused(str(exc)) from exc
        raise
    try:
        _swap_in(new, path, aside, was)
    except BaseException:
        _drop(new)
        raise


def move(path: Path, to: Path) -> None:
    """Move the user's own entry; across file systems the original goes only after a full copy."""
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(path, to)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        new = _beside(to, NEW)
        try:
            if is_real_dir(path):
                shutil.copytree(str(path), str(new), symlinks=True)
            else:
                if not path.is_symlink():
                    _write_new(new, b"", 0o600)     # ours before `copy2` opens it
                shutil.copy2(str(path), str(new), follow_symlinks=False)
            os.replace(new, to)
        except BaseException:
            _drop(new)
            raise
        _rm(path)


def remove(path: Path, was: Any = ANY) -> None:
    if not os.path.lexists(path):
        return
    _unchanged(path, was)
    if is_real_dir(path):
        old = _beside(path, OLD)
        os.replace(path, old)
        path = old
    _rm(path)


def leftovers(folder: Path, is_ours: Callable[[str], bool]) -> Iterator[Path]:
    """What a stopped write left in `folder` under a temporary name of an entry that `is_ours`,
    a question about the entry's name without its leading dot. Any other file is the user's."""
    if folder.is_dir():
        for item in sorted(folder.iterdir()):
            found = _LEFTOVER.fullmatch(item.name)
            if found and is_ours(found["name"]):
                yield item


def sweep(path: Path) -> None:
    """Remove a leftover, which may be another process's to remove at the same moment."""
    try:
        _rm(path)
    except FileNotFoundError:
        pass
