"""
Blender export presets for every Quick Export format.

Presets are Blender's own operator presets (presets/operator/<exporter>/*.py), so they are shared with File > Export.
They are read with `ast`, never executed.
Menus and operators work on the format of the active export entry.
"""

import ast
import logging
import os
from pathlib import Path

import bpy
from bpy.props import EnumProperty, StringProperty  # type: ignore

from ..entries import (
    get_active_export_set_index,
    get_export_set_at_index,
    get_export_sets,
)
from . import (
    entry_format,
    global_settings,
    linked_preset,
    override_settings,
    set_linked_preset,
)
from .base import ExportFormat

log = logging.getLogger(__name__)

TARGET_ITEMS = [
    ("GLOBAL", "Global", "Global settings of the active entry's format"),
    ("ACTIVE_SET", "Active Export Set", "Override settings of the active Export Set"),
]


# -------------------------------------------------------------------
#   Finding presets
# -------------------------------------------------------------------


def active_entry():
    return get_export_set_at_index(get_active_export_set_index())


def active_format() -> ExportFormat | None:
    item = active_entry()
    return entry_format(item) if item else None


def find_preset(fmt: ExportFormat, name: str) -> str | None:
    """Full path of a preset by file name (no extension), or None."""
    return bpy.utils.preset_find(name, fmt.preset_subdir)


def preset_display_name(name_or_path: str) -> str:
    return bpy.path.display_name(Path(name_or_path).stem, title_case=False)


def list_presets(fmt: ExportFormat) -> list[tuple[str, str]]:
    """(display name, file path) for every preset of a format, user presets first, no duplicates."""
    presets, seen = [], set()

    for directory in bpy.utils.preset_paths(fmt.preset_subdir):
        for path in sorted(Path(directory).glob("*.py"), key=lambda p: p.stem.lower()):
            if path.stem in seen:
                continue

            seen.add(path.stem)
            presets.append((preset_display_name(path.stem), str(path)))

    return presets


def user_preset_dir(fmt: ExportFormat, create: bool = False) -> str:
    return bpy.utils.user_resource("SCRIPTS", path=f"presets/{fmt.preset_subdir}", create=create)


def is_user_preset(fmt: ExportFormat, filepath: str) -> bool:
    """True only for presets in the user's own folder. Bundled presets are never deletable."""
    try:
        return Path(filepath).resolve().is_relative_to(Path(user_preset_dir(fmt)).resolve())
    except (OSError, ValueError):
        return False


def count_linked_entries(fmt: ExportFormat, name: str) -> int:
    return sum(1 for item in get_export_sets() if linked_preset(item, fmt) == name)


# -------------------------------------------------------------------
#   Reading and writing preset files
# -------------------------------------------------------------------


def read_preset(filepath: str) -> dict:
    """
    Read 'op.<prop> = <value>' lines from an operator preset without executing it.
    Unknown or non-literal lines are skipped.
    """
    values = {}

    try:
        tree = ast.parse(Path(filepath).read_text(encoding="utf-8"), filename=filepath)
    except (OSError, SyntaxError) as e:
        log.error(f"Could not read preset '{filepath}': {e}")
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


def kwargs_from_preset(fmt: ExportFormat, filepath: str) -> dict:
    """Preset values Quick Export lets a preset control, ready for the exporter."""
    valid = set(fmt.prop_names)
    return {k: v for k, v in read_preset(filepath).items() if k in valid}


def apply_values_to_settings(fmt: ExportFormat, values: dict, settings) -> int:
    """Copy exporter values into a settings group. Returns how many were applied."""
    applied = 0
    valid = set(fmt.prop_names)

    for key, value in values.items():
        if key not in valid:
            continue

        try:
            setattr(settings, key, value)
            applied += 1
        except (TypeError, ValueError) as e:
            log.warning(f"{fmt.label} value op.{key} = {value!r} not applied: {e}")

    return applied


def write_preset(filepath: str, values: dict):
    """Write a preset in the same format as Blender's own export presets."""
    lines = ["import bpy", "op = bpy.context.active_operator", ""]
    lines += [f"op.{key} = {value!r}" for key, value in values.items()]
    Path(filepath).write_text("\n".join(lines) + "\n", encoding="utf-8")


def get_target_settings(target: str):
    item = active_entry()
    if item is None:
        return None

    fmt = entry_format(item)
    if target == "GLOBAL":
        return global_settings(fmt)

    return override_settings(item, fmt)


# -------------------------------------------------------------------
#   Operators
# -------------------------------------------------------------------


class SimpleToolbox_OT_ExportPresetPick(bpy.types.Operator):
    """Use this export preset"""

    bl_idname = "r0tools.export_preset_pick"
    bl_label = "Use Export Preset"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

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
        item = active_entry()
        if item is None:
            return {"CANCELLED"}

        fmt = entry_format(item)
        name = Path(self.filepath).stem
        display = preset_display_name(name)

        if self.mode == "LINK":
            set_linked_preset(item, name, fmt)
            self.report({"INFO"}, f"Linked {fmt.short_label} preset: '{display}'")
            return {"FINISHED"}

        settings = get_target_settings(self.target)
        if settings is None:
            self.report({"WARNING"}, "No export settings to load the preset into")
            return {"CANCELLED"}

        if self.target == "ACTIVE_SET" and not item.use_override_settings:
            item.use_override_settings = True

        count = apply_values_to_settings(fmt, read_preset(self.filepath), settings)

        self.report({"INFO"}, f"Loaded {fmt.short_label} preset '{display}' ({count} settings)")
        return {"FINISHED"}


class SimpleToolbox_OT_ExportPresetUnlink(bpy.types.Operator):
    """Stop using the linked preset for this Export Set"""

    bl_idname = "r0tools.export_preset_unlink"
    bl_label = "Unlink Export Preset"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    def execute(self, context):
        item = active_entry()
        if item:
            set_linked_preset(item, "")
        return {"FINISHED"}


class SimpleToolbox_OT_ExportPresetAdd(bpy.types.Operator):
    """Save these settings as a new Blender export preset for this format"""

    bl_idname = "r0tools.export_preset_add"
    bl_label = "Add Export Preset"
    bl_options = {"REGISTER", "INTERNAL"}  # No UNDO: it writes a file

    name: StringProperty(name="Name", options={"SKIP_SAVE"})  # type: ignore
    target: EnumProperty(items=TARGET_ITEMS, options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def execute(self, context):
        fmt = active_format()
        settings = get_target_settings(self.target)
        if fmt is None or settings is None:
            self.report({"WARNING"}, "No settings to save")
            return {"CANCELLED"}

        file_name = bpy.path.clean_name(self.name.strip())
        if not self.name.strip():
            self.report({"WARNING"}, "Type a preset name first")
            return {"CANCELLED"}

        filepath = os.path.join(user_preset_dir(fmt, create=True), f"{file_name}.py")
        if os.path.exists(filepath):
            self.report({"WARNING"}, f"Preset '{file_name}' already exists. Use Update Preset to overwrite it")
            return {"CANCELLED"}

        try:
            write_preset(filepath, fmt.settings_to_kwargs(settings))
        except OSError as e:
            self.report({"ERROR"}, f"Could not save preset: {e}")
            return {"CANCELLED"}

        context.window_manager.preset_name = ""
        self.report({"INFO"}, f"Saved {fmt.short_label} preset '{preset_display_name(file_name)}'")
        return {"FINISHED"}


class SimpleToolbox_OT_ExportResetToBlenderDefaults(bpy.types.Operator):
    """Reset settings to the defaults of Blender's own exporter"""

    bl_idname = "r0tools.export_settings_reset_blender_defaults"
    bl_label = "Reset to Blender Defaults"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    target: EnumProperty(items=TARGET_ITEMS, options={"SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        fmt = active_format()
        settings = get_target_settings(self.target)
        if fmt is None or settings is None:
            return {"CANCELLED"}

        # The settings mirror Blender's exporter, so their own defaults are Blender's defaults
        for name in fmt.prop_names:
            settings.property_unset(name)

        self.report({"INFO"}, f"Reset {len(fmt.prop_names)} settings to Blender's {fmt.label} defaults")
        return {"FINISHED"}


class SimpleToolbox_OT_ExportPresetRemove(bpy.types.Operator):
    """Delete this export preset from disk"""

    bl_idname = "r0tools.export_preset_remove"
    bl_label = "Delete Export Preset"
    bl_options = {"REGISTER", "INTERNAL"}  # No UNDO: deleting a file cannot be undone

    filepath: StringProperty(subtype="FILE_PATH", options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        fmt = active_format()
        if fmt is None:
            return {"CANCELLED"}

        name = Path(self.filepath).stem
        message = f"Delete the {fmt.short_label} preset '{preset_display_name(name)}' from disk? This cannot be undone."

        linked = count_linked_entries(fmt, name)
        if linked:
            message += f" {linked} Export Set(s) link to it and will not export until relinked."

        return context.window_manager.invoke_confirm(
            self, event, title="Delete Export Preset", message=message, confirm_text="Delete", icon="WARNING"
        )

    def execute(self, context):
        fmt = active_format()
        if fmt is None or not is_user_preset(fmt, self.filepath):
            self.report({"WARNING"}, "Built-in presets cannot be deleted")
            return {"CANCELLED"}

        try:
            Path(self.filepath).unlink()
        except OSError as e:
            self.report({"ERROR"}, f"Could not delete preset: {e}")
            return {"CANCELLED"}

        self.report({"INFO"}, f"Deleted {fmt.short_label} preset '{preset_display_name(self.filepath)}'")
        return {"FINISHED"}


class SimpleToolbox_OT_ExportPresetOverwrite(bpy.types.Operator):
    """Save the current settings over this export preset"""

    bl_idname = "r0tools.export_preset_overwrite"
    bl_label = "Update Export Preset"
    bl_options = {"REGISTER", "INTERNAL"}  # No UNDO: it writes a file

    filepath: StringProperty(subtype="FILE_PATH", options={"HIDDEN", "SKIP_SAVE"})  # type: ignore
    target: EnumProperty(items=TARGET_ITEMS, options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        fmt = active_format()
        if fmt is None:
            return {"CANCELLED"}

        name = Path(self.filepath).stem
        source = "Global settings" if self.target == "GLOBAL" else "this Export Set's override settings"
        message = f"Overwrite the {fmt.short_label} preset '{preset_display_name(name)}' with the current {source}?"

        linked = count_linked_entries(fmt, name)
        if linked:
            message += f" {linked} linked Export Set(s) will export with the new values."

        return context.window_manager.invoke_confirm(
            self, event, title="Update Export Preset", message=message, confirm_text="Overwrite", icon="WARNING"
        )

    def execute(self, context):
        fmt = active_format()
        if fmt is None or not is_user_preset(fmt, self.filepath):
            self.report({"WARNING"}, "Built-in presets cannot be overwritten")
            return {"CANCELLED"}

        settings = get_target_settings(self.target)
        if settings is None:
            self.report({"WARNING"}, "No settings to save")
            return {"CANCELLED"}

        try:
            write_preset(self.filepath, fmt.settings_to_kwargs(settings))
        except OSError as e:
            self.report({"ERROR"}, f"Could not update preset: {e}")
            return {"CANCELLED"}

        self.report({"INFO"}, f"Updated {fmt.short_label} preset '{preset_display_name(self.filepath)}'")
        return {"FINISHED"}


# -------------------------------------------------------------------
#   Menus (Blender's native preset dropdown)
# -------------------------------------------------------------------


class _PresetMenuBase:
    bl_label = "Export Presets"
    preset_operator_defaults: dict = {}
    add_target: str | None = None  # None = no "New Preset" row
    show_remove = False
    update_menu: str | None = None

    def draw(self, context):
        layout = self.layout
        fmt = active_format()
        if fmt is None:
            layout.label(text="No active Export Set", icon="INFO")
            return

        presets = list_presets(fmt)
        if not presets:
            layout.label(text=f"No {fmt.short_label} presets yet", icon="INFO")

        for display, filepath in presets:
            pick = layout.operator(SimpleToolbox_OT_ExportPresetPick.bl_idname, text=display, translate=False)
            for attr, value in self.preset_operator_defaults.items():
                setattr(pick, attr, value)
            pick.filepath = filepath

        if self.add_target is not None:
            wm = context.window_manager
            layout.separator()
            row = layout.row()

            name_field = row.row()
            name_field.emboss = "NORMAL"
            name_field.prop(wm, "preset_name", text="")

            add = row.operator(SimpleToolbox_OT_ExportPresetAdd.bl_idname, text="", icon="ADD")
            add.name = wm.preset_name
            add.target = self.add_target

        if self.update_menu or self.show_remove:
            layout.separator()

        if self.update_menu:
            layout.menu(self.update_menu, icon="FILE_REFRESH")

        if self.show_remove:
            layout.menu("R0TOOLS_MT_export_presets_remove", icon="TRASH")


class R0TOOLS_MT_export_presets_global(_PresetMenuBase, bpy.types.Menu):
    bl_description = "Load a Blender export preset into this format's Global settings"
    preset_operator_defaults = {"target": "GLOBAL", "mode": "COPY"}
    add_target = "GLOBAL"
    show_remove = True
    update_menu = "R0TOOLS_MT_export_presets_update_global"


class R0TOOLS_MT_export_presets_set(_PresetMenuBase, bpy.types.Menu):
    bl_description = "Load a Blender export preset into this Export Set's override settings"
    preset_operator_defaults = {"target": "ACTIVE_SET", "mode": "COPY"}
    add_target = "ACTIVE_SET"
    show_remove = True
    update_menu = "R0TOOLS_MT_export_presets_update_set"


class R0TOOLS_MT_export_presets_link(_PresetMenuBase, bpy.types.Menu):
    bl_description = "Link a Blender export preset to this Export Set, read on every export"
    preset_operator_defaults = {"target": "ACTIVE_SET", "mode": "LINK"}


class R0TOOLS_MT_export_presets_remove(bpy.types.Menu):
    bl_label = "Delete Preset"
    bl_description = "Delete one of your presets for this format from disk"

    def draw(self, context):
        layout = self.layout
        fmt = active_format()
        user_presets = [(d, p) for d, p in list_presets(fmt) if is_user_preset(fmt, p)] if fmt else []

        if not user_presets:
            layout.label(text="No user presets to delete", icon="INFO")
            return

        for display, filepath in user_presets:
            op = layout.operator(SimpleToolbox_OT_ExportPresetRemove.bl_idname, text=display, icon="X", translate=False)
            op.filepath = filepath


class _PresetUpdateMenuBase:
    bl_label = "Update Preset"
    bl_description = "Save the current settings over one of your presets for this format"
    target = "GLOBAL"

    def draw(self, context):
        layout = self.layout
        fmt = active_format()
        user_presets = [(d, p) for d, p in list_presets(fmt) if is_user_preset(fmt, p)] if fmt else []

        if not user_presets:
            layout.label(text="No user presets to update", icon="INFO")
            return

        for display, filepath in user_presets:
            op = layout.operator(
                SimpleToolbox_OT_ExportPresetOverwrite.bl_idname, text=display, icon="FILE_REFRESH", translate=False
            )
            op.filepath = filepath
            op.target = self.target


class R0TOOLS_MT_export_presets_update_global(_PresetUpdateMenuBase, bpy.types.Menu):
    target = "GLOBAL"


class R0TOOLS_MT_export_presets_update_set(_PresetUpdateMenuBase, bpy.types.Menu):
    target = "ACTIVE_SET"


# ===================================================================
#   Register & Unregister
# ===================================================================

# fmt: off
classes = [
    SimpleToolbox_OT_ExportPresetPick,
    SimpleToolbox_OT_ExportPresetUnlink,
    SimpleToolbox_OT_ExportPresetAdd,
    SimpleToolbox_OT_ExportResetToBlenderDefaults,
    SimpleToolbox_OT_ExportPresetRemove,
    SimpleToolbox_OT_ExportPresetOverwrite,
    R0TOOLS_MT_export_presets_global,
    R0TOOLS_MT_export_presets_set,
    R0TOOLS_MT_export_presets_link,
    R0TOOLS_MT_export_presets_remove,
    R0TOOLS_MT_export_presets_update_global,
    R0TOOLS_MT_export_presets_update_set,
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
