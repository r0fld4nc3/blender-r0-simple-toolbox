import logging
from pathlib import Path

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatVectorProperty,
    IntProperty,
    StringProperty,
)

from .. import utils as u
from . import formats
from .entries import *

log = logging.getLogger(__name__)


class SimpleToolbox_OT_SelectPath(bpy.types.Operator):
    bl_idname = "r0tools.select_quick_export_path"
    bl_label = "Select"
    bl_description = "Open file browser to select a directory path"

    filepath: StringProperty(name="Path", description="Path to a directory", subtype="FILE_PATH", default="Untitled.fbx")  # type: ignore

    filename_ext = ".fbx"

    file_extension: StringProperty(
        name="Extension", description="File extension to use", default=".fbx", options={"HIDDEN"}
    )  # type: ignore

    filter_glob: StringProperty(default=f"*.fbx", options={"HIDDEN"})  # type: ignore

    # Every extension the entry's format accepts, separated by ';'
    allowed_extensions: StringProperty(default=".fbx", options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    directory: StringProperty(
        name="Directory", description="Directory path without filename", subtype="DIR_PATH", options={"SKIP_SAVE"}
    )  # type: ignore

    # Where to apply the data
    index: IntProperty(
        name="Export Set Index", description="Index of the export set to update", default=0, options={"HIDDEN"}
    )  # type: ignore

    def check(self, context):
        """Called when filename changes in the file browser"""
        change = False
        filepath = Path(self.filepath)

        if filepath.suffix.lower() not in self.allowed_extensions.split(";"):
            self.filepath = str(filepath.with_suffix(self.file_extension))
            change = True

        return change

    def invoke(self, context, event):
        export_item = get_export_set_at_index(self.index)

        # Extension and file filter from the entry's format
        if export_item is not None:
            fmt = formats.entry_format(export_item)
            self.file_extension = fmt.extension(formats.entry_settings(export_item), export_item.export_path)
            self.allowed_extensions = ";".join(fmt.extensions)
            self.filter_glob = fmt.filter_glob
            self.filepath = f"Untitled{self.file_extension}"

        self.filename_ext = self.file_extension

        # Get the current export set path if it exists
        if export_item is not None:
            current_path = export_item.export_path
            if current_path:
                # Resolve to absolute so file browser opens in right place
                self.filepath = u.to_absolute_path(current_path)

        # Open the file browser, configured to use the 'filepath' property to store the result
        context.window_manager.fileselect_add(self)

        return {"RUNNING_MODAL"}

    def execute(self, context):
        export_item = get_export_set_at_index(self.index)

        # Index valid?
        if export_item is None:
            self.report({"ERROR"}, "Invalid export set index")
            return {"CANCELLED"}

        filepath = Path(self.filepath)

        # Ensure correct extension
        if filepath.suffix.lower() not in self.allowed_extensions.split(";"):
            filepath = filepath.with_suffix(self.file_extension)

        # Validate directory exists or find closest existing parent
        directory_path = filepath.parent
        if not directory_path.exists():
            while not directory_path.exists() and directory_path != directory_path.parent:
                directory_path = directory_path.parent

            if directory_path.exists():
                self.directory = str(directory_path)
                self.report({"WARNING"}, f"Adjusted directory to: {directory_path}")

        # Store as relative path where possible
        stored_path = u.to_relative_path(str(filepath))

        export_item.export_path = stored_path

        # Stored absolute path - Handled automatically
        # absolute_path = u.to_absolute_path(str(filepath))
        # export_item.export_path_absolute = absolute_path

        self.report({"INFO"}, f"Set export path for '{export_item.name}': {filepath}")

        return {"FINISHED"}


class SimpleToolbox_OT_RelinkExportFolder(bpy.types.Operator):
    bl_idname = "r0tools.export_ops_relink_export_folder"
    bl_label = "Relink Folder"
    bl_description = (
        "Pick the folder this Export Set should export to\n"
        "Every Export Set that used the same missing folder is moved there too"
    )
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"})  # type: ignore
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})  # type: ignore
    filter_folder: BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})  # type: ignore

    def invoke(self, context, event):
        export_item = get_export_set_at_index(self.index)
        if export_item is None or not export_item.export_path:
            msg = f"Export Set '{export_item.name}' has no path to relink"
            self.report({"ERROR"}, msg)
            log.error(msg)
            return {"CANCELLED"}

        # Open the browser at the closest folder that still exists
        start = Path(export_item.export_path_absolute).parent
        while not start.is_dir() and start != start.parent:
            start = start.parent
        self.directory = str(start)

        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        export_item = get_export_set_at_index(self.index)
        if export_item is None or not export_item.export_path:
            msg = f"Export Set '{export_item.name}' has not path to relink"
            self.report({"ERROR"}, msg)
            log.error(msg)
            return {"CANCELLD"}

        new_dir = Path(bpy.path.abspath(self.directory))
        if not new_dir.is_dir():
            msg = f"Folder does not exist: {new_dir}"
            self.report({"ERROR"}, msg)
            log.error(msg)
            return {"CANCELLED"}

        old_dir = Path(export_item.export_path_absolute).parent
        count = relink_export_folder(str(old_dir), str(new_dir))

        msg = f"Relinked {count} Export Set(s) from '{old_dir}' to '{new_dir}'"
        self.report({"INFO"}, msg)
        log.info(msg)
        return {"FINISHED"}


class SimpleToolbox_OT_AddExportSet(bpy.types.Operator):
    bl_label = "Add"
    bl_idname = "r0tools.export_sets_add"
    bl_description = "Add a new Export Set entry"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        addon_export_props = u.get_addon_export_props()

        new_set = get_export_sets().add()

        set_active_export_set_index(get_export_sets_count() - 1)

        return {"FINISHED"}


class SimpleToolbox_OT_RemoveExportSet(bpy.types.Operator):
    bl_label = "Remove"
    bl_idname = "r0tools.export_sets_remove"
    bl_description = "Remove selected Export Set entry"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(name="Index", description="Index of export set to remove", default=-1)  # type: ignore

    @classmethod
    def poll(cls, context):
        accepted_contexts = context.mode in [u.OBJECT_MODES.OBJECT]
        has_sets = get_export_sets()
        return accepted_contexts and has_sets

    def execute(self, context):
        index = get_active_export_set_index()

        if 0 <= index < get_export_sets_count():
            remove_export_set_at_index(index)
            set_active_export_set_index(max(0, index - 1))
            self.report({"INFO"}, f"Removed Export Set: {index}")

        return {"FINISHED"}


class SimpleToolbox_OT_DuplicateExportSet(bpy.types.Operator):
    bl_label = "Duplicate"
    bl_idname = "r0tools.export_sets_duplicate"
    bl_description = "Duplicate the active Export Set with all its settings, placing the copy below it"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return get_export_set_at_index(get_active_export_set_index()) is not None

    def execute(self, context):
        index = get_active_export_set_index()
        new_index = duplicate_export_set_at_index(index)

        if new_index is None:
            return {"CANCELLED"}

        set_active_export_set_index(new_index)
        msg: str = f"Duplicated Export Set: {get_export_set_name_at_index(new_index) or new_index + 1}"
        log.info(msg)
        self.report({"INFO"}, msg)

        return {"FINISHED"}


class SimpleToolbox_OT_MoveExportSet(bpy.types.Operator):
    bl_label = "Move"
    bl_idname = "r0tools.export_sets_move"
    bl_description = "Move the active Export Set up or down in the list"
    bl_options = {"REGISTER", "UNDO"}

    direction: EnumProperty(
        name="Direction",
        items=[
            ("UP", "Up", "Move the Export Set Up"),
            ("DOWN", "Down", "Move the Export Set Down"),
        ],
        default="UP",
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        return get_export_sets_count() > 1

    def execute(self, context):
        new_index = move_export_set(get_active_export_set_index(), self.direction)

        if new_index is None:
            return {"CANCELLED"}

        set_active_export_set_index(new_index)
        return {"FINISHED"}


class SimpleToolbox_OT_ToggleBatchAll(bpy.types.Operator):
    bl_label = "Toggle Batch"
    bl_idname = "r0tools.export_sets_toggle_batch_all"
    bl_description = "Tick Batch on every Export Set, or untick all if they are all ticked"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return get_export_sets_count() > 0

    def execute(self, context):
        export_sets = get_export_sets()
        new_state = not all(s.consider_batch_export for s in export_sets)

        for export_set in export_sets:
            export_set.consider_batch_export = new_state

        return {"FINISHED"}


class SimpleToolbox_OT_RenameExportSet(bpy.types.Operator):
    bl_label = "Rename"
    bl_idname = "r0tools.rename_export_set"
    bl_description = "Rename the selected Export Set entry"

    new_name: StringProperty(name="New Object Set Name", default="")  # type: ignore

    def invoke(self, context, event):
        index = get_active_export_set_index()

        if 0 <= index < get_export_sets_count():
            export_set = get_export_set_at_index(index)
            self.new_name = export_set.name

        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        index = get_active_export_set_index()

        if 0 <= index < get_export_sets_count():
            export_set = get_export_set_at_index(index)
            old_name = export_set.name
            success = set_export_set_name(export_set, self.new_name)
            if success:
                self.report({"INFO"}, f"Renamed '{old_name}' to '{self.new_name}'")

        return {"FINISHED"}


class SimpleToolbox_OT_ToggleObjectSetSelection(bpy.types.Operator):
    """Toggle object set selection for export"""

    bl_idname = "r0tools.toggle_object_set_selection"
    bl_label = "Toggle Object Set"
    bl_options = {"REGISTER", "UNDO"}

    export_set_index: IntProperty()  # type: ignore
    object_set_name: StringProperty()  # type: ignore

    def execute(self, context):
        export_item = get_export_set_at_index(self.export_set_index)

        if export_item is not None:

            # Find if this object set is already in the collection
            found = None
            for obj_set in export_item.object_sets_names:
                if obj_set.name == self.object_set_name:
                    found = obj_set
                    break

            if found:
                found.is_selected = not found.is_selected
            else:
                new_entry = export_item.object_sets_names.add()
                new_entry.name = self.object_set_name
                new_entry.is_selected = True

        return {"FINISHED"}


class SimpleToolbox_OT_ExportOpsPanelAttributionsRestoreDefaults(bpy.types.Operator):
    bl_label = "Reset"
    bl_idname = "r0tools.export_ops_panel_attributions_restore_defaults"
    bl_description = "Restores default list of attributes to keep"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        addon_prefs = u.get_addon_prefs()

        prop_rna = addon_prefs.bl_rna.properties["panel_attributions_export_ops"]
        default = prop_rna.default

        addon_prefs.panel_attributions_export_ops = default

        self.report({"INFO"}, f"Restored default panel attributes: {default}")
        return {"FINISHED"}


# ===================================================================
#   Register & Unregister
# ===================================================================

# fmt: off
classes = [
    SimpleToolbox_OT_SelectPath,
    SimpleToolbox_OT_RelinkExportFolder,
    SimpleToolbox_OT_AddExportSet,
    SimpleToolbox_OT_RemoveExportSet,
    SimpleToolbox_OT_DuplicateExportSet,
    SimpleToolbox_OT_MoveExportSet,
    SimpleToolbox_OT_ToggleBatchAll,
    SimpleToolbox_OT_RenameExportSet,
    SimpleToolbox_OT_ToggleObjectSetSelection,
    SimpleToolbox_OT_ExportOpsPanelAttributionsRestoreDefaults,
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
