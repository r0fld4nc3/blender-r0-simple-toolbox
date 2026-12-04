import ast
import logging
from pathlib import Path

import bpy
from bl_operators.presets import AddPresetBase
from bpy.props import EnumProperty, StringProperty

from .. import utils as u
from .export_ops import (
    get_active_export_set_index,
    get_export_set_at_index,
    get_export_sets,
)

log = logging.getLogger(__name__)

FBX_PRESETS_SUBDIR = "operator/export_scene.fbx"

# Quick Export controls these itself. Never read from preset
PRESET_IGNORED_KEYS = {
    "filepath",
    "check_existing",
    "filter_glob",
    "use_selection",
    "use_active_collection",
    "collection",
    "batch_mode",
    "use_batch_own_dir",
}

# FBX object_types enum flag -> our boolean property
OBJECT_TYPE_FLAGS = {
    "EMPTY": "export_empty",
    "CAMERA": "export_camera",
    "LIGHT": "export_light",
    "ARMATURE": "export_armature",
    "MESH": "export_mesh",
    "OTHER": "export_other",
}

TARGET_ITEMS = [
    ("GLOBAL", "Global", "Global Quick Export FBX settings"),
    ("ACTIVE_SET", "Active Export Set", "Override settings of the active Export Set"),
]


# -------------------------------------------------------------------
#   Reading and writing preset files
# -------------------------------------------------------------------


def find_fbx_preset(name: str) -> str | None:
    """Full path of an FBX export preset by file name (no extension), or None."""
    return bpy.utils.preset_find(name, FBX_PRESETS_SUBDIR)


def preset_display_name(name_or_path: str) -> str:
    return bpy.path.display_name(Path(name_or_path).stem, title_case=False)


def list_fbx_presets() -> list[tuple[str, str]]:
    """(display name, file path) for every FBX preset, user presets first, no duplicates."""
    presets, seen = [], set()

    for directory in bpy.utils.preset_paths(FBX_PRESETS_SUBDIR):
        for path in sorted(Path(directory).glob("*.py"), key=lambda p: p.stem.lower()):
            if path.stem in seen:
                continue

            seen.add(path.stem)
            presets.append((preset_display_name(path.stem), str(path)))

    return presets


def is_user_fbx_preset(filepath: str) -> bool:
    """True only for presets in the user's own folder. Bundled presets are never deletable."""
    user_dir = bpy.utils.user_resource("SCRIPTS", path=f"presets/{FBX_PRESETS_SUBDIR}")
    try:
        return Path(filepath).resolve().is_relative_to(Path(user_dir).resolve())
    except (OSError, ValueError):
        return False


def _fbx_operator_props() -> set[str]:
    """Property names the FBX exporter has in this Blender version."""
    return set(bpy.ops.export_scene.fbx.get_rna_type().properties.keys()) - {"rna_type"}


def read_fbx_preset(filepath: str) -> dict:
    """
    Read 'op.<prop> = <value>' lines from an operator preset without executing it.
    Unknown or non-literal lines are skipped.
    """
    values = {}

    try:
        tree = ast.parse(Path(filepath).read_text(encoding="utf-8"), filename=filepath)
    except (OSError, SyntaxError) as e:
        log.error(f"Could not read FBX preset '{filepath}': {e}")
        return values

    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue

        target = node.targets[0]
        is_op_attr = (
            isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "op"
        )
        if not is_op_attr:
            continue

        try:
            values[target.attr] = ast.literal_eval(node.value)
        except ValueError:
            log.warning(f"Skipping non-literal preset value: op.{target.attr}")

    return values


def fbx_kwargs_from_preset(filepath: str) -> dict:
    """Preset values ready to pass to bpy.ops.export_scene.fbx"""
    valid = _fbx_operator_props() - PRESET_IGNORED_KEYS
    return {k: v for k, v in read_fbx_preset(filepath).items() if k in valid}


def apply_fbx_values_to_settings(values: dict, settings) -> int:
    """Copy FBX operator values into an r0SimpleToolbox_PG_FBXExportSettings. Returns how many were applied."""
    applied = 0

    for key, value in values.items():
        if key in PRESET_IGNORED_KEYS:
            continue

        if key == "object_types":
            for type_name, flag in OBJECT_TYPE_FLAGS.items():
                setattr(settings, flag, type_name in value)
            applied += 1
            continue

        if not hasattr(settings, key):
            continue

        try:
            setattr(settings, key, value)
            applied += 1
        except (TypeError, ValueError) as e:
            log.warning(f"FBX value op.{key} = {value!r} not applied: {e}")

    return applied


def apply_fbx_preset_to_settings(filepath: str, settings) -> int:
    """Copy preset values into an r0SimpleToolbox_PG_FBXExportSettings. Returns how many were applied."""
    return apply_fbx_values_to_settings(read_fbx_preset(filepath), settings)


def blender_fbx_defaults() -> dict:
    """Default values of Blender's own FBX exporter, read from the running Application."""
    values = {}

    for prop in bpy.ops.export_scene.fbx.get_rna_type().properties:
        key = prop.identifier
        if key == "rna_type" or key in PRESET_IGNORED_KEYS:
            continue

        if prop.type == "ENUM" and prop.is_enum_flag:
            values[key] = set(prop.default_flag)
        else:
            values[key] = prop.default

    return values


def settings_to_fbx_values(settings) -> dict:
    """Our settings as FBX operator values, for writing a preset."""
    values = {}

    for key in sorted(_fbx_operator_props() - PRESET_IGNORED_KEYS):
        if key == "object_types":
            values[key] = settings.get_object_types_set()
        elif hasattr(settings, key):
            values[key] = getattr(settings, key)

    return values


def write_fbx_presets(filepath: str, values: dict):
    """Write a preset in the same format as Blender's FBX exporter."""
    lines = ["import bpy", "op = bpy.context.active_operator", ""]
    lines += [f"op.{key} = {value!r}" for key, value in values.items()]
    Path(filepath).write_text("\n".join(lines) + "\n", encoding="utf-8")


def get_target_settings(target: str):
    if target == "GLOBAL":
        return u.get_addon_prefs().export_settings_global_fbx

    export_item = get_export_set_at_index(get_active_export_set_index())
    return export_item.export_settings_fbx if export_item else None


# -------------------------------------------------------------------
#   Operators
# -------------------------------------------------------------------


class SimpleToolbox_OT_FBXPresetPick(bpy.types.Operator):
    """Use this FBX export preset"""

    bl_idname = "r0tools.fbx_preset_pick"
    bl_label = "Use FBX Preset"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    # Filled in by Menu.draw_preset for every entry
    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})  # type: ignore

    target: EnumProperty(items=TARGET_ITEMS, options={"SKIP_SAVE"})  # type: ignore

    mode: EnumProperty(
        items=[
            ("COPY", "Copy", "Copy the preset values into the settings"),
            ("LINK", "Link", "Read the preset file on every export"),
        ],
        options={"SKIP_SAVE"},
    )  # type: ignore

    def execute(self, context):
        name = Path(self.filepath).stem
        display = preset_display_name(name)

        if self.mode == "LINK":
            export_item = get_export_set_at_index(get_active_export_set_index())
            if export_item is None:
                return {"CANCELLED"}

            export_item.fbx_preset = name
            self.report({"INFO"}, f"Linked FBX preset: '{display}'")
            return {"FINISHED"}

        settings = get_target_settings(self.target)
        if settings is None:
            self.report({"WARNING"}, "No export settings to load the preset into")
            return {"CANCELLED"}

        if self.target == "ACTIVE_SET":
            get_export_set_at_index(get_active_export_set_index()).use_custom_fbx_settings = True

        count = apply_fbx_preset_to_settings(self.filepath, settings)

        self.report({"INFO"}, f"Loaded FBX preset '{display}' ({count} settings)")
        return {"FINISHED"}


class SimpleToolbox_OT_FBXPresetUnlink(bpy.types.Operator):
    """Stop using the linked FBX preset for this Export Set"""

    bl_idname = "r0tools.fbx_preset_unlink"
    bl_label = "Unlink FBX Preset"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    def execute(self, context):
        export_item = get_export_set_at_index(get_active_export_set_index())
        if export_item:
            export_item.fbx_preset = ""
        return {"FINISHED"}


class SimpleToolbox_OT_FBXPresetAdd(AddPresetBase, bpy.types.Operator):
    """Save these settings as a Blender FBX export preset, or remove one."""

    bl_idname = "r0tools.fbx_preset_add"
    bl_label = "Add FBX Preset"
    preset_menu = "R0TOOLS_MT_fbx_presets_global"
    preset_subdir = FBX_PRESETS_SUBDIR
    preset_values = []  # Unused: add() below writes the file

    target: EnumProperty(items=TARGET_ITEMS, options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def add(self, context, filepath):
        # AddPresetBase calls this with the final path after validating the name.
        # Removal (the '-' button) is fully handled by AddPresetBase
        settings = get_target_settings(self.target)
        if settings is not None:
            write_fbx_presets(filepath, settings_to_fbx_values(settings))


class SimpleToolbox_OT_FBXResetToBlenderDefaults(bpy.types.Operator):
    """Reset settings to the defaults of Blender's own FBX exporter."""

    bl_idname = "r0tools.fbx_settings_reset_blender_defaults"
    bl_label = "Reset to Blender Defaults"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    target: EnumProperty(items=TARGET_ITEMS, options={"SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        settings = get_target_settings(self.target)
        if settings is None:
            return {"CANCELLED"}

        count = apply_fbx_values_to_settings(blender_fbx_defaults(), settings)
        self.report({"INFO"}, f"Reset {count} settings to Blender's FBX defaults.")

        return {"FINISHED"}


class SimpleToolbox_OT_FBXPresetRemove(bpy.types.Operator):
    """Delete this FBX export preset from disk"""

    bl_idname = "r0tools.fbx_preset_remove"
    bl_label = "Delete FBX Preset"
    bl_options = {"REGISTER", "INTERNAL"}  # No UNDO: deleting a file cannot be undone

    filepath: StringProperty(subtype="FILE_PATH", options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        name = Path(self.filepath).stem
        message = f"Delete the FBX preset '{preset_display_name(name)}' from disk? This cannot be undone."

        linked = sum(1 for s in get_export_sets() if s.fbx_preset == name)
        if linked:
            message += f" {linked} Export Set(s) link to it and will not export until relinked."

        return context.window_manager.invoke_confirm(
            self, event, title="Delete FBX Preset", message=message, confirm_text="Delete", icon="WARNING"
        )

    def execute(self, context):
        if not is_user_fbx_preset(self.filepath):
            self.report({"WARNING"}, "Built-in presets cannot be deleted")
            return {"CANCELLED"}

        try:
            Path(self.filepath).unlink()
        except OSError as e:
            self.report({"ERROR"}, f"Could not delete preset: {e}")
            return {"CANCELLED"}

        self.report({"INFO"}, f"Deleted FBX preset '{preset_display_name(self.filepath)}'")
        return {"FINISHED"}


class SimpleToolbox_OT_FBXPresetOverwrite(bpy.types.Operator):
    """Save the current settings over this FBX preset"""

    bl_idname = "r0tools.fbx_preset_overwrite"
    bl_label = "Update FBX Preset"
    bl_options = {"REGISTER", "INTERNAL"}  # No UNDO: it writes a file

    filepath: StringProperty(subtype="FILE_PATH", options={"HIDDEN", "SKIP_SAVE"})  # type: ignore
    target: EnumProperty(items=TARGET_ITEMS, options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        name = Path(self.filepath).stem
        source = "Global settings" if self.target == "GLOBAL" else "this Export Set's override settings"
        message = f"Overwrite the FBX preset '{preset_display_name(name)}' with the current {source}?"

        linked = sum(1 for s in get_export_sets() if s.fbx_preset == name)
        if linked:
            message += f" {linked} linked Export Set(s) will export with the new values."

        return context.window_manager.invoke_confirm(
            self, event, title="Update FBX Preset", message=message, confirm_text="Overwrite", icon="WARNING"
        )

    def execute(self, context):
        if not is_user_fbx_preset(self.filepath):
            self.report({"WARNING"}, "Built-in presets cannot be overwritten")
            return {"CANCELLED"}

        settings = get_target_settings(self.target)
        if settings is None:
            self.report({"WARNING"}, "No settings to save")
            return {"CANCELLED"}

        try:
            write_fbx_presets(self.filepath, settings_to_fbx_values(settings))
        except OSError as e:
            self.report({"ERROR"}, f"Could not update preset: {e}")
            return {"CANCELLED"}

        self.report({"INFO"}, f"Updated FBX preset '{preset_display_name(self.filepath)}'")
        return {"FINISHED"}


# -------------------------------------------------------------------
#   Menus (Blender's native preset dropdown)
# -------------------------------------------------------------------


class _FBXPresetMenuBase:
    bl_label = "FBX Presets"
    preset_operator = SimpleToolbox_OT_FBXPresetPick.bl_idname
    preset_operator_defaults: dict = {}
    preset_add_operator_properties: dict | None = None  # None = no "New Preset" row
    show_remove = False
    update_menu: str | None = None

    def draw(self, context):
        layout = self.layout
        presets = list_fbx_presets()

        if not presets:
            layout.label(text="No FBX presets yet", icon="INFO")

        for display, filepath in presets:
            pick = layout.operator(self.preset_operator, text=display, translate=False)
            for attr, value in self.preset_operator_defaults.items():
                setattr(pick, attr, value)
            pick.filepath = filepath

        if self.preset_add_operator_properties is not None:
            wm = context.window_manager
            layout.separator()
            row = layout.row()

            name_field = row.row()
            name_field.emboss = "NORMAL"
            name_field.prop(wm, "preset_name", text="")

            add = row.operator(SimpleToolbox_OT_FBXPresetAdd.bl_idname, text="", icon="ADD")
            add.name = wm.preset_name
            for attr, value in self.preset_add_operator_properties.items():
                setattr(add, attr, value)

        if self.update_menu or self.show_remove:
            layout.separator()

        if self.update_menu:
            layout.menu(self.update_menu, icon="FILE_REFRESH")

        if self.show_remove:
            layout.menu("R0TOOLS_MT_fbx_presets_remove", icon="TRASH")


class R0TOOLS_MT_fbx_presets_global(_FBXPresetMenuBase, bpy.types.Menu):
    bl_description = "Load a Blender FBX preset into the Global settings"
    preset_operator_defaults = {"target": "GLOBAL", "mode": "COPY"}
    preset_add_operator_properties = {"target": "GLOBAL"}
    show_remove = True
    update_menu = "R0TOOLS_MT_fbx_presets_update_global"


class R0TOOLS_MT_fbx_presets_set(_FBXPresetMenuBase, bpy.types.Menu):
    bl_description = "Load a Blender FBX preset into this Export Set's override settings"
    preset_operator_defaults = {"target": "ACTIVE_SET", "mode": "COPY"}
    preset_add_operator_properties = {"target": "ACTIVE_SET"}
    show_remove = True
    update_menu = "R0TOOLS_MT_fbx_presets_update_set"


class R0TOOLS_MT_fbx_presets_link(_FBXPresetMenuBase, bpy.types.Menu):
    bl_description = "Link a Blender FBX preset to this Export Set, read on every export"
    preset_operator_defaults = {"target": "ACTIVE_SET", "mode": "LINK"}


class R0TOOLS_MT_fbx_presets_remove(bpy.types.Menu):
    bl_label = "Delete Preset"
    bl_description = "Delete one of your FBX presets from disk"

    def draw(self, context):
        layout = self.layout
        user_presets = [(d, p) for d, p in list_fbx_presets() if is_user_fbx_preset(p)]

        if not user_presets:
            layout.label(text="No user presets to delete", icon="INFO")
            return

        for display, filepath in user_presets:
            op = layout.operator(SimpleToolbox_OT_FBXPresetRemove.bl_idname, text=display, icon="X", translate=False)
            op.filepath = filepath


class _FBXPresetUpdateMenuBase:
    bl_label = "Update Preset"
    bl_description = "Save the current settings over one of your FBX presets"
    target = "GLOBAL"

    def draw(self, context):
        layout = self.layout
        user_presets = [(d, p) for d, p in list_fbx_presets() if is_user_fbx_preset(p)]

        if not user_presets:
            layout.label(text="No user presets to update", icon="INFO")
            return

        for display, filepath in user_presets:
            op = layout.operator(
                SimpleToolbox_OT_FBXPresetOverwrite.bl_idname, text=display, icon="FILE_REFRESH", translate=False
            )
            op.filepath = filepath
            op.target = self.target


class R0TOOLS_MT_fbx_presets_update_global(_FBXPresetUpdateMenuBase, bpy.types.Menu):
    target = "GLOBAL"


class R0TOOLS_MT_fbx_presets_update_set(_FBXPresetUpdateMenuBase, bpy.types.Menu):
    target = "ACTIVE_SET"


# ===================================================================
#   Register & Unregister
# ===================================================================

# fmt: off
classes = [
    SimpleToolbox_OT_FBXPresetPick,
    SimpleToolbox_OT_FBXPresetUnlink,
    SimpleToolbox_OT_FBXPresetAdd,
    SimpleToolbox_OT_FBXResetToBlenderDefaults,
    SimpleToolbox_OT_FBXPresetRemove,
    SimpleToolbox_OT_FBXPresetOverwrite,
    R0TOOLS_MT_fbx_presets_global,
    R0TOOLS_MT_fbx_presets_set,
    R0TOOLS_MT_fbx_presets_link,
    R0TOOLS_MT_fbx_presets_remove,
    R0TOOLS_MT_fbx_presets_update_global,
    R0TOOLS_MT_fbx_presets_update_set,
]
# fmt: on


def register():
    for cls in classes:
        log.debug(f"Register {cls.__name__}")
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        log.debug(f"Unregister {cls.__name__}")
        bpy.utils.unregister_class(cls)
