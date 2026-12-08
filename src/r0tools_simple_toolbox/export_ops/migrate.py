"""
One-time data migrations for Quick Export.

v0.7 (multi-format): FBX settings now mirror Blender's own FBX exporter.
- The six object type checkboxes become Blender's 'object_types' multi-select.
- 'colors_type' items are in Blender's order (sRGB and Linear swapped places).
- Entry properties were renamed: use_custom_fbx_settings -> use_override_settings, fbx_preset -> linked_preset_fbx, fbx_override_seeded and override_seeded_<key> -> override_populated_<key>.

Values are read and written through raw ID properties, so update callbacks never run.
"""

import logging

import bpy

from .. import utils as u
from . import formats

log = logging.getLogger(__name__)

SCHEMA_KEY = "r0_schema"
SCHEMA_VERSION = 2

# Old checkbox -> (FBX object type, old default)
_OLD_OBJECT_TYPE_FLAGS = {
    "export_empty": ("EMPTY", False),
    "export_camera": ("CAMERA", False),
    "export_light": ("LIGHT", False),
    "export_armature": ("ARMATURE", True),
    "export_mesh": ("MESH", True),
    "export_other": ("OTHER", True),
}

# Old colors_type enum values -> Blender's values (old: NONE, LINEAR, SRGB. Blender: NONE, SRGB, LINEAR)
_COLORS_TYPE_REMAP = {1: 2, 2: 1}

# Old properties that are no longer stored settings
_OLD_FBX_ONLY_KEYS = {"use_selection", "use_active_collection", "collection", "batch_mode", "use_batch_own_dir"}

_ENTRY_RENAMES = {
    "fbx_override_seeded": "override_populated_fbx",  # First, so turning Override on does not repopulate
    "fbx_preset": "linked_preset_fbx",
    "use_custom_fbx_settings": "use_override_settings",
    **{f"override_seeded_{fmt.key}": f"override_populated_{fmt.key}" for fmt in formats.FORMATS},
}

_OLD_ENTRY_KEYS = {"is_global_settings_fbx_expanded"}


def migrate_fbx_settings(group) -> bool:
    """Bring one FBX settings group to the current schema. Returns True if anything changed."""
    if group is None or group.get(SCHEMA_KEY, 0) >= SCHEMA_VERSION:
        return False

    stored = set(group.keys()) - {SCHEMA_KEY}

    if stored:
        if "colors_type" in stored:
            old = group["colors_type"]
            group["colors_type"] = _COLORS_TYPE_REMAP.get(old, old)

        # Only a group that was used before gets the old object types, untouched ones keep Blender's defaults
        object_types = {
            fbx_type for flag, (fbx_type, default) in _OLD_OBJECT_TYPE_FLAGS.items() if bool(group.get(flag, default))
        }
        group.object_types = object_types

        for key in set(_OLD_OBJECT_TYPE_FLAGS) | _OLD_FBX_ONLY_KEYS:
            if key in group:
                del group[key]

    group[SCHEMA_KEY] = SCHEMA_VERSION
    return bool(stored)


def migrate_entry(item) -> bool:
    changed = False

    for old, new in _ENTRY_RENAMES.items():
        if old in item:
            item[new] = item[old]
            del item[old]
            changed = True

    for key in _OLD_ENTRY_KEYS:
        if key in item:
            del item[key]

    if migrate_fbx_settings(getattr(item, "export_settings_fbx", None)):
        changed = True

    return changed


def migrate_scenes() -> int:
    """Migrate every export entry in every scene of the open file. Returns how many entries changed."""
    count = 0

    for scene in bpy.data.scenes:
        export_props = u.get_addon_export_props(scene)

        if "show_edit_global_fbx_export_settings" in export_props:
            del export_props["show_edit_global_fbx_export_settings"]

        for item in export_props.export_sets:
            if migrate_entry(item):
                count += 1

    if count:
        log.info(f"Quick Export: migrated {count} export entries to the multi-format layout")

    return count


def migrate_global_settings():
    prefs = u.get_addon_prefs()
    if migrate_fbx_settings(getattr(prefs, "export_settings_global_fbx", None)):
        log.info("Quick Export: migrated the Global FBX settings to the multi-format layout")


def migrate_all():
    """Safe to call at any time. Skips silently where data is not accessible yet."""
    try:
        migrate_global_settings()
    except Exception as e:
        log.warning(f"Quick Export: Global settings migration skipped: {e}")

    try:
        migrate_scenes()
    except Exception as e:
        log.warning(f"Quick Export: scene migration skipped: {e}")
