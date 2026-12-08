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
