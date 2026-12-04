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
from .export_ops import *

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

        if not filepath.suffix or filepath.suffix.lower() != self.file_extension.lower():
            self.filepath = str(filepath.with_suffix(self.file_extension))
            change = True

        return change

    def invoke(self, context, event):
        self.filter_glob = f"*{self.file_extension}"
        self.filename_ext = self.file_extension

        addon_export_props = u.get_addon_export_props()

        # Get the current export set path if it exists
        if 0 <= self.index < len(addon_export_props.export_sets):
            current_path = addon_export_props.export_sets[self.index].export_path
            if current_path:
                # Resolve to absolute so file browser opens in right place
                self.filepath = u.to_absolute_path(current_path)

        # Open the file browser, configured to use the 'filepath' property to store the result
        context.window_manager.fileselect_add(self)

        return {"RUNNING_MODAL"}

    def execute(self, context):
        addon_export_props = u.get_addon_export_props()

        # Index valid?
        if not (0 <= self.index < len(addon_export_props.export_sets)):
            self.report({"ERROR"}, "Invalid export set index")
            return {"CANCELLED"}

        filepath = Path(self.filepath)

        # Ensure correct extension
        if filepath.suffix.lower() != self.file_extension.lower():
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

        addon_export_props.export_sets[self.index].export_path = stored_path

        # Stored absolute path - Handled automatically
        # absolute_path = u.to_absolute_path(str(filepath))
        # addon_export_props.export_sets[self.index].export_path_absolute = absolute_path

        self.report({"INFO"}, f"Set export path for '{addon_export_props.export_sets[self.index].name}': {filepath}")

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
        export_props = u.get_addon_export_props()

        if 0 <= self.export_set_index < len(export_props.export_sets):
            export_item = export_props.export_sets[self.export_set_index]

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


class SimpleToolbox_OT_ExportObjects(bpy.types.Operator):
    bl_label = "Quick Export"
    bl_idname = "r0tools.quick_export_objects"
    bl_description = "Export Selection"
    bl_options = {"REGISTER"}

    mkdirs_if_not_exist: BoolProperty(name="Create sub-paths", description="If chosen path does not exist in the filesystem, create the full path including sub-directories", default=False)  # type: ignore

    object_set_names: StringProperty(
        name="Object Set Names", description="Comma-separated list of object set names to export", default=""
    )  # type: ignore

    # Add index to identify which export entry
    export_entry_index: IntProperty(
        name="Export Entry Index", description="Index of the export entry being used", default=-1
    )  # type: ignore

    export_individual_objects: BoolProperty(
        name="Export Individual Objects",
        description="Export each object as a separate file named after the object",
        default=False,
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        # NOTE: For the other ways to "poll" check the `export_sub_row.enabled`
        # section in export_props.py in draw_item, where it dynamically
        # update this Operator based on conditions
        return context.mode in [u.OBJECT_MODES.OBJECT]

    def execute(self, context):
        with u.suspend_local_view(context):
            return self._export(context)

    def _export(self, context):
        # Get the export settings
        addon_prefs = u.get_addon_prefs()

        settings = addon_prefs.export_settings_global_fbx

        export_item = get_export_set_at_index(self.export_entry_index)
        if export_item is None:
            msg = f"Invalid export set index: {self.export_entry_index}"
            log.error(msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        # Uses custom FBX settings?
        if export_item.use_custom_fbx_settings:
            settings = export_item.export_settings_fbx

        # Indiviual export for this item?
        self.export_individual_objects = export_item.export_individual_objects

        # Store current selection to restore later
        original_selection = u.get_selected_objects()
        original_active = u.get_active_object()
        original_timeline_frame = u.get_scene().frame_current

        states_modified = []
        objects_to_export: set = set()

        log.info(f"Original active: {original_active}")

        try:
            # Resolve objects to export based on source
            export_source = export_item.enum_export_source
            log.info(f"Export Source: {export_source}")

            if export_source == "OBJECT_SETS":
                if not self.object_set_names:
                    msg: str = "No object set names provided"
                    self.report({"WARNING"}, msg)
                    log.warning(msg)
                    return {"CANCELLED"}

                object_set_names_list = [name.strip() for name in self.object_set_names.split(",") if name.strip()]
                object_sets = u.get_object_sets()

                for obj_set in object_sets:
                    if obj_set.name not in object_set_names_list:
                        continue

                    for obj_ref in obj_set.objects:
                        obj = obj_ref.object
                        if obj and obj.name in bpy.data.objects:
                            objects_to_export.add(obj)

                if not objects_to_export:
                    msg: str = "No objects found in specified object sets"
                    self.report({"WARNING"}, msg)
                    log.warning(msg)
                    return {"CANCELLED"}

            elif export_source == "COLLECTION":
                target_collection = export_item.export_collection_ptr
                if not target_collection:
                    msg: str = "No collection selection for export"
                    self.report({"WARNING"}, msg)
                    log.warning(msg)
                    return {"CANCELLED"}

                objects_to_export = u.get_objects_in_collection(target_collection)

                if not objects_to_export:
                    msg: str = f"Collection '{target_collection.name}' is empty"
                    self.report({"WARNING"}, msg)
                    log.warning(msg)
                    return {"CANCELLED"}

            else:  # SELECTION
                if not original_selection:
                    msg: str = "No objects selected for export"
                    self.report({"WARNING"}, msg)
                    return {"CANCELLED"}
                objects_to_export = set(original_selection)

            _to_export_names = set(o.name for o in objects_to_export if o is not None)
            log.info(f"Objects to export ({len(_to_export_names)}): {_to_export_names}")

            # Handle scene state
            u.deselect_all()

            if export_item.export_at_frame:
                u.get_scene().frame_set(export_item.export_frame)

            for obj in objects_to_export:
                states_modified.extend(u.unhide_object_and_collections(obj))
                u.select_object(obj, add=True, set_active=True)

            view_layer_objects = context.view_layer.objects
            skipped = sorted(
                o.name for o in objects_to_export if o.name not in view_layer_objects or not o.select_get()
            )
            if skipped:
                shown = ", ".join(skipped[:5]) + ("..." if len(skipped) > 5 else "")
                self.report({"WARNING"}, f"Skipped {len(skipped)} hidden or excluded objects: {shown}")
                objects_to_export = {o for o in objects_to_export if o.name not in skipped}

                # Stop when nothing to export
                if not objects_to_export:
                    msg: str = "Nothing to export: all objects are hidden or excluded"
                    self.report({"WARNING"}, msg)
                    log.warning(msg)
                    return {"CANCELLED"}

            # Resolve export path
            raw_path = export_item.export_path
            if not raw_path:
                msg: str = "No export path defined"
                self.report({"WARNING"}, msg)
                log.warning(msg)
                return {"CANCELLED"}

            export_path = Path(u.to_absolute_path(raw_path))

            if export_path.suffix.lower() != ".fbx":
                export_path = export_path.with_suffix(".fbx")

            log.info(f"Export path: {export_path}")

            directory = export_path.parent
            if not directory.exists():
                if self.mkdirs_if_not_exist:
                    directory.mkdir(parents=True, exist_ok=True)
                    msg = f"Created directory: {directory}"
                    self.report({"INFO"}, msg)
                    log.info(msg)
                else:
                    msg: str = f"Export directory does not exist: {directory}"
                    self.report({"ERROR"}, msg)
                    log.error(msg)
                    return {"CANCELLED"}

            # Handle Export
            fbx_kwargs = {
                # "filepath": str(export_path),
                "check_existing": False,
                "filter_glob": "*.fbx",
                # "use_selection": settings.use_selection,
                "use_visible": settings.use_visible,
                "use_active_collection": False,
                "collection": "",
                "global_scale": settings.global_scale,
                "apply_unit_scale": settings.apply_unit_scale,
                "apply_scale_options": settings.apply_scale_options,
                "use_space_transform": settings.use_space_transform,
                "bake_space_transform": settings.bake_space_transform,
                "object_types": settings.get_object_types_set(),
                "use_mesh_modifiers": settings.use_mesh_modifiers,
                "use_mesh_modifiers_render": settings.use_mesh_modifiers_render,
                "mesh_smooth_type": settings.mesh_smooth_type,
                "colors_type": settings.colors_type,
                "prioritize_active_color": settings.prioritize_active_color,
                "use_subsurf": settings.use_subsurf,
                "use_mesh_edges": settings.use_mesh_edges,
                "use_tspace": settings.use_tspace,
                "use_triangles": settings.use_triangles,
                "use_custom_props": settings.use_custom_props,
                "add_leaf_bones": settings.add_leaf_bones,
                "primary_bone_axis": settings.primary_bone_axis,
                "secondary_bone_axis": settings.secondary_bone_axis,
                "use_armature_deform_only": settings.use_armature_deform_only,
                "armature_nodetype": settings.armature_nodetype,
                # Use main toggle to handle properties
                "bake_anim": settings.bake_anim,
                "bake_anim_use_all_bones": settings.bake_anim_use_all_bones and settings.bake_anim,
                "bake_anim_use_nla_strips": settings.bake_anim_use_nla_strips and settings.bake_anim,
                "bake_anim_use_all_actions": settings.bake_anim_use_all_actions and settings.bake_anim,
                "bake_anim_force_startend_keying": settings.bake_anim_force_startend_keying and settings.bake_anim,
                "bake_anim_step": settings.bake_anim_step,
                "bake_anim_simplify_factor": settings.bake_anim_simplify_factor,
                "path_mode": settings.path_mode,
                "embed_textures": settings.embed_textures,
                "batch_mode": "OFF",
                "use_batch_own_dir": settings.use_batch_own_dir,
                "use_metadata": settings.use_metadata,
                "axis_forward": settings.axis_forward,
                "axis_up": settings.axis_up,
            }

            # Linked Blender FBX preset takes precedence over Global and Override settings
            if export_item.fbx_preset:
                from .fbx_presets import fbx_kwargs_from_preset, find_fbx_preset

                preset_path = find_fbx_preset(export_item.fbx_preset)
                if not preset_path:
                    _msg: str = f"Linked FBX preset '{export_item.fbx_preset}' not found"
                    log.error(_msg)
                    self.report({"ERROR"}, _msg)
                    return {"CANCELLED"}

                fbx_kwargs.update(fbx_kwargs_from_preset(preset_path))

            if self.export_individual_objects:
                exported_count = 0

                for obj in objects_to_export:
                    u.deselect_all()
                    u.select_object(obj, set_active=True)

                    safe_name = u.sanitize_filename(obj.name)
                    individual_path = directory / f"{safe_name}.fbx"

                    original_matrix = obj.matrix_world.copy()
                    if export_item.individual_at_origin:
                        at_origin = original_matrix.copy()
                        at_origin.translation = (0.0, 0.0, 0.0)
                        obj.matrix_world = at_origin
                        context.view_layer.update()

                    try:
                        result = bpy.ops.export_scene.fbx(
                            filepath=str(individual_path), use_selection=True, **fbx_kwargs
                        )
                    finally:
                        if export_item.individual_at_origin:
                            obj.matrix_world = original_matrix
                            context.view_layer.update()

                    if result == {"FINISHED"}:
                        exported_count += 1

                msg: str = f"Exported {exported_count} of {len(objects_to_export)} files to: {directory}"
            else:
                bpy.ops.export_scene.fbx(filepath=str(export_path), use_selection=True, **fbx_kwargs)

                msg: str = f"Exported to: {export_path}"

            self.report({"INFO"}, msg)
            log.info(msg)

        finally:
            u.get_scene().frame_set(original_timeline_frame)

            # Restore original selection
            u.deselect_all()

            for obj in original_selection:
                u.select_object(obj, add=True)

            u.set_active_object(original_active)

            # Restore original visibility state
            u.restore_visibility_state(states_modified)

        return {"FINISHED"}


class SimpleToolbox_OT_BatchExportObjects(bpy.types.Operator):
    bl_label = "Batch Export"
    bl_idname = "r0tools.quick_export_batch_export"
    bl_description = "Batch export sets that have been marked as such"
    bl_options = {"REGISTER"}

    mkdirs_if_not_exist: BoolProperty(name="Create sub-paths", description="If chosen path does not exist in the filesystem, create the full path including sub-directories", default=False)  # type: ignore

    object_set_names: StringProperty(
        name="Object Set Names", description="Comma-separated list of object set names to export", default=""
    )  # type: ignore

    # Add index to identify which export entry
    export_entry_index: IntProperty(
        name="Export Entry Index", description="Index of the export entry being used", default=-1
    )  # type: ignore

    export_individual_objects: BoolProperty(
        name="Export Individual Objects",
        description="Export each selected object as a separate file named after the object",
        default=False,
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        batch_sets = [s for s in get_export_sets() if s.consider_batch_export and s.export_path]
        return context.mode == u.OBJECT_MODES.OBJECT and bool(batch_sets)

    def execute(self, context):
        addon_export_props = u.get_addon_export_props()
        export_sets = u.get_export_sets()

        batch = [(idx, export_set) for idx, export_set in enumerate(export_sets) if export_set.consider_batch_export]

        # One entry per set: (display name, status)
        results: list[tuple[str, str]] = []

        with u.suspend_local_view(context):
            for index, export_set in batch:
                display_name = export_set.name or f"Export Set {index + 1}"

                if not export_set.export_path:
                    results.append((display_name, "NO_PATH"))
                    continue

                try:
                    result = bpy.ops.r0tools.quick_export_objects(
                        mkdirs_if_not_exist=addon_export_props.mkdirs_if_not_exist,
                        object_set_names=",".join(export_set.get_selected_object_sets()),
                        export_entry_index=index,
                        export_individual_objects=self.export_individual_objects,
                    )
                    results.append((display_name, "EXPORTED" if result == {"FINISHED"} else "FAILED"))
                except Exception as e:
                    log.error(f"Batch export of '{display_name}' failed: {e}")
                    results.append((display_name, "FAILED"))

        exported_count = sum(1 for _, status in results if status == "EXPORTED")
        summary = f"Batch Export: {exported_count} of {len(results)} sets exported"

        self.report({"INFO"} if exported_count == len(results) else {"WARNING"}, summary)
        log.info(summary)

        if not bpy.app.background:
            status_icons = {"EXPORTED": "CHECKMARK", "FAILED": "ERROR", "NO_PATH": "QUESTION"}
            status_labels = {"EXPORTED": "", "FAILED": " (failed, see console)", "NO_PATH": " (no export path)"}

            def draw_summary(menu, _context):
                for name, status in results:
                    menu.layout.label(text=f"{name}{status_labels[status]}", icon=status_icons[status])

            context.window_manager.popup_menu(draw_summary, title=summary, icon="EXPORT")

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
    SimpleToolbox_OT_AddExportSet,
    SimpleToolbox_OT_RemoveExportSet,
    SimpleToolbox_OT_DuplicateExportSet,
    SimpleToolbox_OT_MoveExportSet,
    SimpleToolbox_OT_ToggleBatchAll,
    SimpleToolbox_OT_RenameExportSet,
    SimpleToolbox_OT_ToggleObjectSetSelection,
    SimpleToolbox_OT_ExportObjects,
    SimpleToolbox_OT_BatchExportObjects,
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
