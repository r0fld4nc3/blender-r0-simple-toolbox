import os
import re
from pathlib import Path

import bpy

# os.path is only used here, for the two things pathlib can't do safely:
# - normalize_path: collapse '..' without touching the disk. Path.resolve() follows links and
#   can turn mapped Windows drives into network (UNC) paths.
# - split_extension: Blender '//' relative paths. On Windows pathlib reads '//Export/x.fbx'
#   as a network path and loses the file name.


def to_relative_path(absolute_path: str, start: str | None = None) -> str:
    """
    Convert an absolute path to Blender-support relative path '//'.
    Relative to `start` when given, otherwise to the open .blend file's folder.
    Falls back to absolute path if path cannot be made relative.
    """

    if start is None and not bpy.data.filepath:
        return absolute_path

    try:
        return bpy.path.relpath(absolute_path, start=start)
    except ValueError:
        # Can raise ValueError if drives are different on Windows.
        return absolute_path


def to_absolute_path(path: str) -> str:
    """
    Resolve Blender '//' relative path to full absolute path.
    """

    if path.startswith("//"):
        resolved = bpy.path.abspath(path)
    else:
        resolved = path

    return normalize_path(str(Path(resolved).expanduser()))


def normalize_path(path: str) -> str:
    """Collapse '..' and unify separators, without touching the disk."""
    return os.path.normpath(path)


def split_extension(path: str) -> tuple[str, str]:
    """('//Export/x', '.fbx'). Safe for Blender '//' relative paths, unlike Path.suffix on Windows."""
    return os.path.splitext(path)


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    return name.strip(". ")
