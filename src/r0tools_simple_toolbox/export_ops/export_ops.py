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


def draw_quick_export_sets_uilist(layout, context):
    """Draw the Quick Export Sets UI list"""

    from .operators import (
        SimpleToolbox_OT_AddExportSet,
        SimpleToolbox_OT_BatchExportObjects,
        SimpleToolbox_OT_DuplicateExportSet,
        SimpleToolbox_OT_MoveExportSet,
        SimpleToolbox_OT_RemoveExportSet,
        SimpleToolbox_OT_SelectPath,
        SimpleToolbox_OT_ToggleBatchAll,
    )

    path_row_height_scale = 1.2

    addon_prefs = u.get_addon_prefs()
    addon_export_props = u.get_addon_export_props()
    addon_object_sets_props = u.get_addon_object_sets_props()

    # Global Settings Button
    global_settings_btn_row = layout.row()
    global_settings_btn_row.prop(
        addon_export_props,
        "show_edit_global_fbx_export_settings",
        text="Global Settings",
        icon="PREFERENCES",
    )
    global_settings_btn_row.scale_y = path_row_height_scale

    if addon_export_props.show_edit_global_fbx_export_settings:
        global_box = layout.box()

        global_preset_row = global_box.row(align=True)
        global_preset_row.menu("R0TOOLS_MT_fbx_presets_global", text="Load FBX Preset", icon="PRESET")
        reset_op = global_preset_row.operator("r0tools.fbx_settings_reset_blender_defaults", text="", icon="LOOP_BACK")
        reset_op.target = "GLOBAL"

        draw_fbx_export_settings(global_box, addon_prefs.export_settings_global_fbx)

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

    # Export Path
    path_row = layout.row(align=True)

    # Mark red if no path set
    if not export_item.export_path_absolute or not export_item.export_path:
        path_row.alert = True
        path_row.label(text="", icon="ERROR")

    path_row.prop(export_item, "export_path_absolute", text="")
    op = path_row.operator(SimpleToolbox_OT_SelectPath.bl_idname, text="", icon="FILE_FOLDER")
    op.index = active_index

    if export_item.export_path_absolute:
        export_dir = Path(export_item.export_path_absolute).parent

        path_row.separator(factor=0.5)
        open_sub = path_row.row(align=True)
        open_sub.enabled = export_dir.exists()
        open_op = open_sub.operator("wm.path_open", text="", icon="FOLDER_REDIRECT")
        open_op.filepath = str(export_dir)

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

        # FBX Export Settings
        custom_fbx_settings_header, custom_fbx_settings_panel = options_panel.panel(
            "simpletoolbox_pt_export_fbx_settings", default_closed=True
        )
        if custom_fbx_settings_header:
            custom_fbx_settings_header.label(text="FBX Settings")

        if custom_fbx_settings_panel:
            from .fbx_presets import (
                SimpleToolbox_OT_FBXPresetUnlink,
                SimpleToolbox_OT_FBXResetToBlenderDefaults,
                find_fbx_preset,
                preset_display_name,
            )

            # Linked preset (read on every export)
            link_row = custom_fbx_settings_panel.row(align=True)
            link_row.label(text="Linked Preset")
            linked = export_item.fbx_preset
            if linked and not find_fbx_preset(linked):
                link_row.alert = True
            link_row.menu(
                "R0TOOLS_MT_fbx_presets_link",
                text=preset_display_name(linked) if linked else "None",
                icon="LINKED" if linked else "UNLINKED",
            )
            if linked:
                link_row.operator(SimpleToolbox_OT_FBXPresetUnlink.bl_idname, text="", icon="X")

            # Override settings are ignored while a preset is linked
            settings_col = custom_fbx_settings_panel.column()
            settings_col.enabled = not linked

            checkbox_row = settings_col.row()
            checkbox_row.alignment = "RIGHT"
            checkbox_row.prop(export_item, "use_custom_fbx_settings")

            if export_item.use_custom_fbx_settings:
                set_preset_row = settings_col.row(align=True)
                set_preset_row.menu("R0TOOLS_MT_fbx_presets_set", text="Load FBX Preset", icon="PRESET")
                reset_op = set_preset_row.operator(
                    SimpleToolbox_OT_FBXResetToBlenderDefaults.bl_idname, text="", icon="LOOP_BACK"
                )
                reset_op.target = "ACTIVE_SET"

                draw_fbx_export_settings(settings_col, export_item.export_settings_fbx)


def draw_fbx_export_settings(layout, settings):
    """Draw FBX export settings UI"""

    split_factor = 0.5

    main_col = layout.column()

    # Include
    box = main_col.box()
    box.label(text="Include")

    row = box.row()
    col = row.column()

    """
    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Limit to")
    prop_row.prop(settings, "use_selection")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_visible")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_active_collection")
    if settings.use_active_collection:
        prop_row.prop(settings, "collection", text="")
    """

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Object Types:")
    prop_col = prop_row.column(align=True)
    for export_type in (
        ("export_empty", "Empty"),
        ("export_camera", "Camera"),
        ("export_light", "Light"),
        ("export_armature", "Armature"),
        ("export_mesh", "Mesh"),
        ("export_other", "Other"),
    ):
        prop_col.prop(settings, export_type[0], text=export_type[1], toggle=True)

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_custom_props")

    # Transform
    box = main_col.box()
    box.label(text="Transform", icon="ORIENTATION_GLOBAL")

    row = box.row(align=True)
    col = row.column()

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Scale")
    prop_row.prop(settings, "global_scale", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Apply Scalings")
    prop_row.prop(settings, "apply_scale_options", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Forward")
    prop_row.prop(settings, "axis_forward", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Up")
    prop_row.prop(settings, "axis_up", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "apply_unit_scale")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_space_transform")
    # row.prop(settings, "bake_space_transform")

    # Geometry
    box = main_col.box()
    box.label(text="Geometry", icon="MESH_DATA")

    row = box.row()
    col = row.column()

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Smoothing")
    prop_row.prop(settings, "mesh_smooth_type", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_subsurf")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_mesh_modifiers")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    sub = prop_row.row()
    sub.enabled = settings.use_mesh_modifiers
    sub.prop(settings, "use_mesh_modifiers_render")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_mesh_edges")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_triangles")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_tspace")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Vertex Colours")
    prop_row.prop(settings, "colors_type", text="")
    if settings.colors_type != "NONE":
        prop_row = col.row()
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "prioritize_active_color")

    # Armature
    box = main_col.box()
    box.label(text="Armature", icon="ARMATURE_DATA")

    row = box.row()
    col = row.column()

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Primary Bone Axis")
    prop_row.prop(settings, "primary_bone_axis", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Secondary Bone Axis")
    prop_row.prop(settings, "secondary_bone_axis", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Armature Type")
    prop_row.prop(settings, "armature_nodetype", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "use_armature_deform_only")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="")  # Spacer
    prop_row.prop(settings, "add_leaf_bones")

    # Animation
    box = main_col.box()
    # box.label(text="Animation", icon="ANIM")
    row = box.row()
    row.prop(settings, "bake_anim", text="")
    row.label(text="Animation", icon="ANIM")

    row = box.row()
    col = row.column()

    if settings.bake_anim:
        prop_row = col.split(factor=split_factor)
        prop_row.alignment = "RIGHT"
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "bake_anim_use_all_bones")

        prop_row = col.split(factor=split_factor)
        prop_row.alignment = "RIGHT"
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "bake_anim_use_nla_strips")

        prop_row = col.split(factor=split_factor)
        prop_row.alignment = "RIGHT"
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "bake_anim_use_all_actions")

        prop_row = col.split(factor=split_factor)
        prop_row.alignment = "RIGHT"
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "bake_anim_force_startend_keying")

        prop_row = col.split(factor=split_factor)
        prop_row.alignment = "RIGHT"
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "bake_anim_step")

        prop_row = col.split(factor=split_factor)
        prop_row.alignment = "RIGHT"
        prop_row.label(text="")  # Spacer
        prop_row.prop(settings, "bake_anim_simplify_factor")

    # File Settings
    box = main_col.box()
    box.label(text="File", icon="FILE")

    row = box.row()
    col = row.column()

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Path Mode")
    prop_row.prop(settings, "path_mode", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Embed Textures")
    prop_row.prop(settings, "embed_textures", text="")

    prop_row = col.split(factor=split_factor)
    prop_row.alignment = "RIGHT"
    prop_row.label(text="Use Metadata")
    prop_row.prop(settings, "use_metadata", text="")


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
