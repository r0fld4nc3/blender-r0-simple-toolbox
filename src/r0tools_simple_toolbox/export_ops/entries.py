import logging
from pathlib import Path

import bpy

from .. import utils as u

log = logging.getLogger(__name__)


def get_export_sets() -> list:
    addon_export_sets_props = u.get_addon_export_props()

    return addon_export_sets_props.export_sets


def get_export_sets_count() -> int:
    return len(get_export_sets())


def get_active_export_set_index() -> int:
    addon_export_set_props = u.get_addon_export_props()
    active_index = addon_export_set_props.active_index

    return active_index


def get_export_set_at_index(index: int):
    export_sets = get_export_sets()

    if 0 <= index < get_export_sets_count():
        return export_sets[index]

    return None


def remove_export_set_at_index(index: int):
    export_sets = get_export_sets()

    if index < get_export_sets_count():
        export_sets.remove(index)


def set_active_export_set_index(index: int):
    addon_export_sets_props = u.get_addon_export_props()

    if index < get_export_sets_count():
        addon_export_sets_props.active_index = index


def move_export_set(index: int, direction: str) -> int | None:
    """Move and export set one setup 'UP' or 'DOWN'. Returns its new index, or None."""
    count = get_export_sets_count()
    target = index - 1 if direction == "UP" else index + 1

    if not (0 <= index < count and 0 <= target < count):
        return None

    get_export_sets().move(index, target)
    return target


def duplicate_export_set_at_index(index: int) -> int | None:
    """Duplicate an export set and place the copy right below it. Returns the copy's index, or None."""
    export_sets = get_export_sets()

    if get_export_set_at_index(index) is None:
        return None

    new_set = export_sets.add()

    # add() can reallocate the collection. Fetch the source again after
    source = export_sets[index]

    # export_path_absolute is calculated from export_path, so it does not need copying
    u.copy_property_group(source, new_set, skip={"export_path_absolute"})
    new_set.name = f"{source.name} Copy" if source.name else "New Copy"

    new_index = index + 1
    export_sets.move(len(export_sets) - 1, new_index)

    return new_index


def get_export_set_name_at_index(index: int) -> str:
    export_set = get_export_set_at_index(index)

    if not export_set:
        return ""

    return export_set.name


def set_export_set_name(export_set, new_name) -> bool:
    try:
        export_set.name = new_name
    except Exception as e:
        log.warning(f"[ERROR] Unable to rename object set: {e}")
        return False

    return True


def set_export_set_name_at_index(index, new_name) -> bool:
    export_set = get_export_set_at_index(index)

    if export_set:
        export_set.name = new_name
        return True

    return False


def export_folder_missing(export_item) -> bool:
    """
    True when the entry has a path but its folder does not exist, example,
    after a rename
    """
    absolute_export_path = export_item.export_path_absolute
    return bool(absolute_export_path) and not Path(absolute_export_path).parent.is_dir()


def relink_export_folder(old_dir: str, new_dir: str) -> int:
    """
    Point every export entry, in every scene, that exports into old_dir (or a subfolder of it)
    at the same place inside new_dir. File names and subfolders are kept.

    Returns how many changed.
    """
    old_root = Path(old_dir)
    new_root = Path(new_dir)
    relinked = 0

    for scene in bpy.data.scenes:
        addon_export_props_scene = u.get_addon_export_props(scene)

        for export_entry in addon_export_props_scene.export_sets:
            absolute = export_entry.export_path_absolute
            if not absolute:
                continue

            try:
                rest = Path(absolute).relative_to(old_root)
            except ValueError as e:
                continue  # exports somewhere else

            # Setter stores it relative to the .blend where possible
            export_entry.export_path_absolute = str(new_root / rest)
            relinked += 1

    return relinked


def remap_export_paths_for_save(new_blend_path: str):
    """
    Called before every save. Keeps each export path pointing at the same folder from where
    the .blend is being written. Relative paths are always remapped (Save As into another folder).
    Absolute paths are made relative only when thea addon preference is on.
    """
    if not new_blend_path:
        return

    make_relative = u.get_addon_prefs().export_paths_relative_on_save
    old_blend_path = bpy.data.filepath  # Still the "old" file during pre-save
    same_file = bool(old_blend_path) and Path(old_blend_path) == Path(new_blend_path)
    new_dir = str(Path(new_blend_path).parent)

    for scene in bpy.data.scenes:
        for export_entry in u.get_addon_export_props(scene).export_sets:
            stored: str = export_entry.get("export_path", "")
            if not stored:
                continue

            is_relative = stored.startswith("//")
            if is_relative and same_file:
                continue
            if not is_relative and not make_relative:
                continue

            # Relative paths resolve against the old location at this point
            absolute = u.to_absolute_path(stored)

            # Different drive on Windows: stays absolute
            export_entry["export_path"] = u.to_relative_path(absolute, start=new_dir)


@bpy.app.handlers.persistent
def migrate_export_paths_on_load():
    """
    On file load, convert any legacy absolute export_path values
    to Blender relative paths '//'
    """

    log.info("Convert existing legacy export paths.")

    if not bpy.data.filepath:
        return

    addon_export_props = u.get_addon_export_props()
    if not addon_export_props:
        return

    export_sets = u.get_export_sets()
    for export_entry in export_sets:
        raw: str = export_entry.get("export_path", "")
        if raw and not raw.startswith("//"):
            # dictionary-style access to bypass getter/setter and write directly to storage.
            export_entry["export_path"] = u.to_relative_path(raw)
