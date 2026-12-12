"""Safe filesystem helpers: symlink checks, 0700 output directories, and 0600 atomic writes."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_MACOS_ROOT_SYMLINKS = frozenset({"/tmp", "/var", "/etc"})


def _is_system_root_symlink(path: Path) -> bool:
    """Allow standard macOS root symlinks (/tmp -> private/tmp, etc.) as ancestor directories."""
    if os.name == "nt":
        return False
    return str(path) in _MACOS_ROOT_SYMLINKS


def refuse_symlink(path: Path, *, kind: str = "path") -> None:
    """Raise ValueError if `path` is a symlink."""
    if path.is_symlink():
        raise ValueError(f"Refusing to access symlinked {kind}: {path}")


def ensure_safe_output_dir(path: str | Path, *, mode: int = 0o700) -> Path:
    """Create an output directory safely (refusing symlinks; 0700 on newly created POSIX dirs)."""
    target = Path(path)
    refuse_symlink(target, kind="output directory")

    if target.exists():
        if not target.is_dir():
            raise ValueError(f"Output path exists and is not a directory: {target}")
        return target

    # Walk upward to locate the deepest existing ancestor.
    to_create: list[Path] = []
    cur = target
    while not cur.exists() and not cur.is_symlink():
        to_create.append(cur)
        parent = cur.parent
        if parent == cur:
            break
        cur = parent

    if cur.is_symlink() and not _is_system_root_symlink(cur):
        raise ValueError(f"Refusing to create output directory inside symlinked path: {cur}")
    if cur.exists() and not cur.is_dir():
        raise ValueError(f"Cannot create output directory inside non-directory: {cur}")

    for directory in reversed(to_create):
        refuse_symlink(directory, kind="output directory")
        try:
            os.mkdir(directory, mode)
        except FileExistsError:
            refuse_symlink(directory, kind="output directory")
            if not directory.is_dir():
                raise ValueError(f"Output path exists and is not a directory: {directory}") from None
        else:
            if os.name != "nt":
                try:
                    os.chmod(directory, mode)
                except OSError:
                    pass

    return target


def atomic_write_text(
    path: str | Path,
    content: str,
    *,
    encoding: str = "utf-8",
    newline: str | None = None,
    file_mode: int = 0o600,
    dir_mode: int = 0o700,
) -> Path:
    """Atomically write text via a unique 0600 temp file in the same directory, refusing symlinks."""
    target = Path(path)
    refuse_symlink(target, kind="output file")
    if target.exists() and target.is_dir():
        raise ValueError(f"Refusing to overwrite directory with file: {target}")

    parent = target.parent
    if parent.is_symlink() and not _is_system_root_symlink(parent):
        raise ValueError(f"Refusing to write inside symlinked directory: {parent}")
    ensure_safe_output_dir(parent, mode=dir_mode)

    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(parent))
    tmp_path = Path(tmp_name)
    fd_owned = True
    try:
        if os.name != "nt":
            os.fchmod(fd, file_mode)
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as handle:
            fd_owned = False
            handle.write(content)
            handle.flush()
        # Re-check right before replace to minimize TOCTOU window.
        refuse_symlink(target, kind="output file")
        os.replace(tmp_path, target)
        return target
    except BaseException:
        if fd_owned:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
