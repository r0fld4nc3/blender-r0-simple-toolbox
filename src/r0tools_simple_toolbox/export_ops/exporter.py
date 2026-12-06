import logging
from pathlib import Path
from types import SimpleNamespace

import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty

from .. import utils as u
from . import formats
from .entries import *
from .formats import presets

log = logging.getLogger(__name__)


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
        export_item = get_export_set_at_index(self.export_entry_index)
        if export_item is None:
            msg = f"Invalid export set index: {self.export_entry_index}"
            log.error(msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        # Format and the settings it exports with (Global or this entry's Override)
        fmt = formats.entry_format(export_item)
        if not fmt.is_available():
            msg = fmt.unavailable_reason()
            log.error(msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        settings = formats.entry_settings(export_item)
        if settings is None:
            msg = f"No {fmt.label} settings found"
            log.error(msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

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

            export_path = Path(fmt.with_extension(str(export_path), settings))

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
            export_kwargs = fmt.settings_to_kwargs(settings)

            # A linked Blender preset takes precedence over Global and Override settings
            linked = formats.linked_preset(export_item, fmt)
            if linked:
                preset_path = presets.find_preset(fmt, linked)
                if not preset_path:
                    _msg: str = f"Linked {fmt.short_label} preset '{linked}' not found"
                    log.error(_msg)
                    self.report({"ERROR"}, _msg)
                    return {"CANCELLED"}

                export_kwargs.update(presets.kwargs_from_preset(fmt, preset_path))

            # The extension can depend on the final values (glTF: GLB or separate files)
            export_path = Path(fmt.with_extension(str(export_path), SimpleNamespace(**export_kwargs)))
            extension = export_path.suffix

            if self.export_individual_objects:
                exported_count = 0

                for obj in objects_to_export:
                    u.deselect_all()
                    u.select_object(obj, set_active=True)

                    safe_name = u.sanitize_filename(obj.name)
                    individual_path = directory / f"{safe_name}{extension}"

                    original_matrix = obj.matrix_world.copy()
                    if export_item.individual_at_origin:
                        at_origin = original_matrix.copy()
                        at_origin.translation = (0.0, 0.0, 0.0)
                        obj.matrix_world = at_origin
                        context.view_layer.update()

                    try:
                        result = fmt.export(str(individual_path), **export_kwargs)
                    finally:
                        if export_item.individual_at_origin:
                            obj.matrix_world = original_matrix
                            context.view_layer.update()

                    if result == {"FINISHED"}:
                        exported_count += 1

                msg: str = f"Exported {exported_count} of {len(objects_to_export)} files to: {directory}"
            else:
                fmt.export(str(export_path), **export_kwargs)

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


# ===================================================================
#   Register & Unregister
# ===================================================================

# fmt: off
classes = [
    SimpleToolbox_OT_ExportObjects,
    SimpleToolbox_OT_BatchExportObjects,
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
