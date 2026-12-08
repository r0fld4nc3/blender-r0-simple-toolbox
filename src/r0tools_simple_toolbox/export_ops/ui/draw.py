import logging
from pathlib import Path

import bpy

from ... import utils as u
from .. import formats
from ..entries import (
    export_folder_missing,
    get_active_export_set_index,
    get_export_set_at_index,
)
from ..formats import presets

log = logging.getLogger(__name__)

_SEPARATOR_FACTOR: float = 0.5


def draw_quick_export_sets_uilist(layout, context):
    """Draw the Quick Export Sets UI list"""

    from ..exporter import SimpleToolbox_OT_BatchExportObjects
    from ..operators import (
        SimpleToolbox_OT_AddExportSet,
        SimpleToolbox_OT_DuplicateExportSet,
        SimpleToolbox_OT_MoveExportSet,
        SimpleToolbox_OT_RemoveExportSet,
        SimpleToolbox_OT_ToggleBatchAll,
    )

    path_row_height_scale = 1.2

    addon_prefs = u.get_addon_prefs()
    addon_export_props = u.get_addon_export_props()
    addon_object_sets_props = u.get_addon_object_sets_props()

    # Export Sets Row Number Slider
    row = layout.row()
    col_left = row.column()
    col_left.alignment = "LEFT"
    col_left.prop(addon_export_props, "export_sets_list_rows", text="Rows:")
    col_right = row.column()
    col_right.separator()

    row = layout.row()

    # Left Section - List
    col_left = row.column()

    col_left.template_list(
        "R0PROP_UL_ExportSetsList",
        "",
        addon_export_props,
        "export_sets",
        addon_export_props,
        "active_index",
        rows=addon_export_props.export_sets_list_rows,
    )

    batch_export_row = col_left.row(align=True)
    batch_export_row.operator(SimpleToolbox_OT_BatchExportObjects.bl_idname, icon="EXPORT")

    all_ticked = bool(len(addon_export_props.export_sets)) and all(
        s.consider_batch_export for s in addon_export_props.export_sets
    )
    batch_export_row.operator(
        SimpleToolbox_OT_ToggleBatchAll.bl_idname, text="", icon="CHECKBOX_HLT" if all_ticked else "CHECKBOX_DEHLT"
    )

    # Right side - Buttons
    col_right = row.column(align=True)
    col_right.alignment = "RIGHT"
    col_right.scale_x = addon_prefs.OPERATOR_COLUMN_SIZE_X
    col_right.operator(SimpleToolbox_OT_AddExportSet.bl_idname, text="+")
    col_right.operator(SimpleToolbox_OT_RemoveExportSet.bl_idname, text="-")
    col_right.separator()
    col_right.operator(SimpleToolbox_OT_DuplicateExportSet.bl_idname, text="", icon="DUPLICATE")

    col_right.separator()
    move_up = col_right.operator(SimpleToolbox_OT_MoveExportSet.bl_idname, text="", icon="TRIA_UP")
    move_up.direction = "UP"

    move_down = col_right.operator(SimpleToolbox_OT_MoveExportSet.bl_idname, text="", icon="TRIA_DOWN")
    move_down.direction = "DOWN"

    # Selected Export Set Options
    active_index = get_active_export_set_index()
    export_item = get_export_set_at_index(active_index)

    if not export_item:
        return

    # Export Source Options
    export_sources_row = layout.row(align=True)

    # Use Object Sets button
    export_sources_row.prop(
        export_item,
        "enum_export_source",
        expand=True,
    )

    export_sources_row.separator()

    # Export Individual Objects
    export_sources_row.prop(export_item, "export_individual_objects", text="", icon="EVENT_NDOF_BUTTON_1")

    origin_sub = export_sources_row.row(align=True)
    origin_sub.enabled = export_item.export_individual_objects
    origin_sub.prop(export_item, "individual_at_origin", text="", icon="OBJECT_ORIGIN")

    # Draw Export Settings
    draw_export_settings(layout, export_item, addon_export_props)

    options_panel_header, options_panel = layout.panel("simpletoolbox_pt_export_options", default_closed=False)
    if options_panel_header:
        options_panel_header.label(text="Options")

    if options_panel:
        # Object Sets Section
        if export_item.enum_export_source == "OBJECT_SETS":
            object_sets_panel_header, object_sets_panel = options_panel.panel(
                "simpletoolbox_pt_export_use_object_sets", default_closed=True
            )

            if object_sets_panel_header:
                object_sets_panel_header.label(text="Object Sets")

            if object_sets_panel:
                available_sets = u.get_object_sets()

                if available_sets:
                    object_sets_panel.template_list(
                        "R0PROP_UL_ObjectSetsViewList",
                        "",
                        addon_object_sets_props,
                        "object_sets",
                        addon_object_sets_props,
                        "object_sets_index",
                        rows=len([obj_set for obj_set in available_sets if not obj_set.separator]),
                    )
                else:
                    no_sets_row = object_sets_panel.row()
                    no_sets_row.label(text="No Object Sets available", icon="INFO")
        # Collection Section
        elif export_item.enum_export_source == "COLLECTION":
            export_collection_panel_header, export_collection_panel = options_panel.panel(
                "simpletoolbox_pt_export_use_collection", default_closed=True
            )

            if export_collection_panel_header:
                export_collection_panel_header.label(text="Collection")

            if export_collection_panel:
                export_collection_panel.prop(export_item, "export_collection_ptr", text="")

        # Frame Export Settings
        frame_export_header, frame_export_panel = options_panel.panel(
            "simpletoolbox_pt_frame_export", default_closed=True
        )
        if frame_export_header:
            frame_export_header.label(text="Export frame")

        if frame_export_panel:
            export_row = frame_export_panel.row()
            export_row.alignment = "RIGHT"

            # Checkbox
            export_row.prop(export_item, "export_at_frame", text="")

            # Frame Column
            right_col = export_row.column()
            right_col.scale_x = 0.88
            right_col.enabled = export_item.export_at_frame  # Dynamic contextual enable
            right_col.prop(export_item, "export_frame")


def draw_export_settings(layout, export_item, addon_export_props):
    from ..operators import (
        SimpleToolbox_OT_RelinkExportFolder,
        SimpleToolbox_OT_SelectPath,
    )

    """Foldable Export Settings panel: format, linked preset and Global or Override settings."""
    header, panel = layout.panel("simpletoolbox_pt_export_settings", default_closed=False)

    if panel is None:
        return

    export_formats = formats.entry_format(export_item)
    header.label(text=f"Export Settings ({export_formats.short_label})")

    active_index = get_active_export_set_index()

    # ---------------------------------------------------------------------
    # Export Path
    # ---------------------------------------------------------------------
    # Output label row
    path_output_label = panel.row(align=True)
    path_output_label.label(text="Output Path:")

    path_row = panel.row(align=True)

    # Mark red if no path set, or its folder does not exist
    folder_missing = export_folder_missing(export_item)
    if not export_item.export_path_absolute or not export_item.export_path or folder_missing:
        path_row.alert = True
        path_row.label(text="", icon="ERROR")

    path_row.prop(export_item, "export_path_absolute", text="")
    op = path_row.operator(SimpleToolbox_OT_SelectPath.bl_idname, text="", icon="FILE_FOLDER")
    op.index = active_index

    if export_item.export_path_absolute:
        export_dir = Path(export_item.export_path_absolute).parent

        path_row.separator(factor=_SEPARATOR_FACTOR)
        open_sub = path_row.row(align=True)
        open_sub.enabled = export_dir.exists()
        open_op = open_sub.operator("wm.path_open", text="", icon="FOLDER_REDIRECT")
        open_op.filepath = str(export_dir)

        path_row.separator(factor=_SEPARATOR_FACTOR)

    if folder_missing:
        warn_row = panel.row(align=True)
        warn_row.alert = True
        warn_row.label(text="Export folder not found", icon="ERROR")
        relink_op = warn_row.operator(
            SimpleToolbox_OT_RelinkExportFolder.bl_idname, text="Relink Folder", icon="UNLINKED"
        )
        relink_op.index = active_index

    col = panel.column()

    # Format
    format_row = col.row(align=True)
    format_row.prop(export_item, "export_format", text="Format")

    if not export_formats.is_available():
        warn = col.row()
        warn.alert = True
        warn.label(text=export_formats.unavailable_reason(), icon="ERROR")
        return

    # Linked preset (read on every export)
    linked = formats.linked_preset(export_item, export_formats)
    link_split = col.split(factor=0.25, align=True)
    link_split.label(text="Preset")

    link_row = link_split.row(align=True)
    if linked and not presets.find_preset(export_formats, linked):
        link_row.alert = True
    link_row.menu(
        "R0TOOLS_MT_export_presets_link",
        text=presets.preset_display_name(linked) if linked else "Link Preset",
        icon="LINKED" if linked else "UNLINKED",
    )
    if linked:
        link_row.operator(presets.SimpleToolbox_OT_ExportPresetUnlink.bl_idname, text="", icon="X")

    col.separator(factor=_SEPARATOR_FACTOR)

    # Global or Override
    mode_row = col.row(align=True)
    mode_row.prop(
        addon_export_props,
        "show_global_settings",
        text=f"Global {export_formats.short_label} Settings",
        icon="WORLD",
        toggle=True,
    )
    mode_row.prop(export_item, "use_override_settings", text="Override", icon="PREFERENCES", toggle=True)

    if linked:
        info = col.row()
        info.enabled = False
        info.label(text="The linked preset is used instead of these settings", icon="INFO")

    if addon_export_props.show_global_settings:
        box = col.box()
        box.label(text=f"Global: applies to every {export_formats.short_label} entry without Override", icon="WORLD")
        _draw_settings_box(
            box, export_formats, formats.global_settings(export_formats), "GLOBAL", "R0TOOLS_MT_export_presets_global"
        )

    if export_item.use_override_settings:
        box = col.box()
        box.label(text="Override: this entry only", icon="PREFERENCES")
        box_col = box.column()
        box_col.enabled = not linked
        _draw_settings_box(
            box_col,
            export_formats,
            formats.override_settings(export_item, export_formats),
            "ACTIVE_SET",
            "R0TOOLS_MT_export_presets_set",
        )


def _draw_settings_box(layout, fmt, settings, target: str, preset_menu: str):
    if settings is None:
        layout.label(text=f"No {fmt.label} settings found", icon="ERROR")
        return

    preset_row = layout.row(align=True)
    preset_row.menu(preset_menu, text=f"Load {fmt.short_label} Preset", icon="PRESET")
    reset_op = preset_row.operator(
        presets.SimpleToolbox_OT_ExportResetToBlenderDefaults.bl_idname, text="", icon="LOOP_BACK"
    )
    reset_op.target = target

    fmt.draw_settings(layout, settings, f"simpletoolbox_pt_export_{target.lower()}")
