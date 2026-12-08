import logging

import bpy
from bpy.props import (  # type: ignore
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from .. import utils as u
from ..export_ops import formats
from ..export_ops.entries import *

log = logging.getLogger(__name__)


def _get_absolute_path(self):
    """
    Getter: Resolve stored relative path to absolute on the fly.
    """
    stored = self.get("export_path", "")
    if not stored:
        return ""

    absolute = u.to_absolute_path(stored)
    log.debug(f"Get absolute path; absolute: {absolute}")

    return absolute


def _set_absolute_path(self, value):
    """
    Setter: convert user typed absolute path to relative and store that.
    """

    self["export_path"] = u.to_relative_path(value) if value else ""

    log.debug(f"Set relative path: {self.export_path}")


class r0SimpleToolbox_PG_ObjectSetName(bpy.types.PropertyGroup):
    """Single object set name entry. Name of Object Set to use for export"""

    name: StringProperty(name="Object Set Name", description="Name of the object set", default="")  # type: ignore

    is_selected: BoolProperty(
        name="Selected", description="Include this object set in the export", default=False
    )  # type: ignore


def _on_override_toggled(self, context):
    formats.populate_override_from_global(self)


def _on_export_format_changed(self, context):
    """Keep the export path's extension and the override in step with the new format."""
    fmt = formats.entry_format(self)

    stored = self.export_path
    if stored:
        new_path = fmt.with_extension(stored, formats.entry_settings(self))
        if new_path != stored:
            # Write storage directly. The stored path is already relative
            self["export_path"] = new_path

    formats.populate_override_from_global(self)


class r0SimpleToolbox_PG_ExportEntryItem(bpy.types.PropertyGroup):
    """Property representing an entry in the Export List"""

    name: StringProperty(name="Name", default="", description="Export Entry Name")  # type: ignore

    consider_batch_export: BoolProperty(name="Batch", description="Consider this Set for batch exporting", default=False)  # type: ignore

    export_format: EnumProperty(
        name="Format",
        description="File format this entry exports to",
        items=formats.format_export_enum_items(),
        default=formats.DEFAULT_FORMAT.enum_id,
        update=_on_export_format_changed,
    )  # type: ignore

    use_override_settings: BoolProperty(
        name="Override",
        description="Use settings for this entry only, instead of the format's Global settings",
        default=False,
        update=_on_override_toggled,
    )  # type: ignore

    # Per format: export_settings_<key>, linked_preset_<key>, override_populated_<key>.
    # Added below the class from the format registry

    enum_export_source: EnumProperty(
        name="Export Source",
        description="Use Object Sets or Collections as export source",
        items=[
            ("SELECTION", "", "Use Selection", "RESTRICT_SELECT_OFF", 0),
            ("OBJECT_SETS", "", "Use Object Sets as Export source", "MESH_CUBE", 1),
            ("COLLECTION", "", "Use a Collection as Export source", "OUTLINER_COLLECTION", 2),
        ],
        default="SELECTION",
    )  # type: ignore

    export_collection_ptr: PointerProperty(
        type=bpy.types.Collection, name="Collection", description="Collection to export"
    )  # type: ignore

    export_individual_objects: BoolProperty(
        name="Individual Export", description="Export each object separately in the selection", default=False
    )  # type: ignore

    individual_at_origin: BoolProperty(
        name="Move to Origin",
        description="Individual Export: move each object to the world origin for its own file. Rotation and scale are kept.",
        default=False,
    )  # type: ignore

    object_sets_names: CollectionProperty(
        type=r0SimpleToolbox_PG_ObjectSetName, name="Object Set Names", description="List of object set names to export"
    )  # type: ignore

    export_path: StringProperty(
        name="Path", default="", description="Stored filepath (relative to .blend when possible)"
    )  # type: ignore | subtype="FILE_PATH" to add a built-in button to select path

    export_path_absolute: StringProperty(
        name="Path",
        default="",
        description="Resolved absolute path",
        get=_get_absolute_path,
        set=_set_absolute_path,
    )  # type: ignore

    export_at_frame: BoolProperty(
        name="Export at Frame",
        description="Toggle to set which timeline frame to export the objects from",
        default=False,
    )  # type: ignore

    export_frame: IntProperty(
        name="Frame", description="Timeline frame where the objects will be export from", default=1
    )  # type: ignore

    def get_selected_object_sets(self):
        """Return a list of selected object set names"""
        return [obj_set.name for obj_set in self.object_sets_names if obj_set.is_selected]


class R0PROP_UL_ExportSetsList(bpy.types.UIList):
    """UI List where each entry is an Export Set Item"""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        from ..export_ops import SimpleToolbox_OT_ExportObjects

        if self.layout_type in {"DEFAULT", "COMPACT"}:
            folder_missing = u.export_folder_missing(item)

            col = layout.column(align=True)

            header_row = col.row(align=True)
            export_sub_row = header_row.row(align=True)
            export_sub_row.scale_x = 1.1
            if any(not item.export_path, not item.export_path_absolute, folder_missing):
                export_sub_row.alert = True
                export_sub_row.enabled = all(is_valid_source, bool(item.export_path), not folder_missing)

            # Export Button
            export_op = export_sub_row.operator(SimpleToolbox_OT_ExportObjects.bl_idname, text="", icon="EXPORT")
            # export_op.export_path = item.export_path
            export_op.export_entry_index = index
            export_op.mkdirs_if_not_exist = data.mkdirs_if_not_exist

            if item.enum_export_source == "OBJECT_SETS":
                selected_object_sets = item.get_selected_object_sets()
                export_op.object_set_names = ", ".join(selected_object_sets)
            else:
                export_op.object_set_names = ""

            # Small separator
            header_row.separator()

            # Export Set Title
            if item.name:
                header_row.prop(item, "name", text="", emboss=False)
            else:
                # Show placeholder text when name is empty
                header_row.prop(
                    item,
                    "name",
                    text="",
                    emboss=False,
                    placeholder=f"Export Set {index + 1}",
                )

            # Format tag
            fmt_tag = formats.entry_format(item)
            format_label = header_row.row()
            format_label.alignment = "RIGHT"
            format_label.enabled = False
            format_label.label(text=fmt_tag.short_label)

            # Uses a linked preset or override settings
            if formats.linked_preset(item, fmt_tag) or item.use_override_settings:
                _icon = "PRESET" if formats.linked_preset(item, fmt_tag) else "PREFERENCES"
                header_row.label(text="", icon=_icon)

            # Uses Object Sets
            if item.enum_export_source == "OBJECT_SETS":
                header_row.label(text="", icon="MESH_CUBE")
            # Uses Collection
            elif item.enum_export_source == "COLLECTION":
                header_row.label(text="", icon="OUTLINER_COLLECTION")
            # Falls back to selection
            else:
                header_row.label(text="", icon="RESTRICT_SELECT_OFF")

            # Export at frame
            if item.export_at_frame:
                header_row.label(text="", icon="KEYTYPE_KEYFRAME_VEC")

            if item.export_individual_objects:
                header_row.label(text="", icon="EVENT_NDOF_BUTTON_1")

            # Small separator
            header_row.separator(factor=1)

            # Consider for batch export
            header_row.prop(item, "consider_batch_export", text="")

            # Button state based on context selection
            is_valid_source = False
            if item.enum_export_source == "OBJECT_SETS":
                is_valid_source = bool(item.get_selected_object_sets())
            elif item.enum_export_source == "COLLECTION":
                is_valid_source = item.export_collection_ptr is not None
            else:
                is_valid_source = bool(u.get_selected_objects())

            export_sub_row.enabled = is_valid_source and bool(item.export_path)

        elif self.layout_type in {"GRID"}:
            layout.alignment = "CENTER"
            layout.label(text=item.name or f"Export {index + 1}")


class r0SimpleToolbox_PG_ExportProps(bpy.types.PropertyGroup):
    export_sets_list_rows: IntProperty(name="Export Sets List Rows", default=6, min=1)  # type: ignore

    mkdirs_if_not_exist: BoolProperty(name="Create sub-paths", description="If chosen path does not exist in the filesystem, create the full path including sub-directories", default=True)  # type: ignore

    export_sets: CollectionProperty(
        type=r0SimpleToolbox_PG_ExportEntryItem, name="Export Sets", description=""
    )  # type: ignore

    active_index: IntProperty(
        name="Export Sets Index", description="Index of the active export set", default=0
    )  # type: ignore

    show_global_settings: BoolProperty(name="Edit Global Settings", description="Edit the Global settings of the active entry's format. They apply to every entry of that format that does not override them", default=False)  # type: ignore


r0SimpleToolbox_PG_ExportEntryItem.__annotations__.update(formats.entry_annotations())


# ===================================================================
#   Register & Unregister
# ===================================================================
# fmt: off
classes = [
    *formats.settings_classes(),
    r0SimpleToolbox_PG_ObjectSetName,
    r0SimpleToolbox_PG_ExportEntryItem,
    R0PROP_UL_ExportSetsList,
    r0SimpleToolbox_PG_ExportProps,
]
# fmt: on


load_post_handlers = []


def register():
    for cls in classes:
        log.debug(f"Register {cls.__name__}")
        bpy.utils.register_class(cls)

    log.debug(f"Register bpy.types.Scene.r0fl_toolbox_export_props")
    bpy.types.Scene.r0fl_toolbox_export_props = PointerProperty(
        type=r0SimpleToolbox_PG_ExportProps, name="r0fl Toolbox Export"
    )


def unregister():
    log.debug(f"Unregister bpy.types.Scene.r0fl_toolbox_export_props")
    del bpy.types.Scene.r0fl_toolbox_export_props

    for cls in reversed(classes):
        log.debug(f"Unregister {cls.__name__}")
        bpy.utils.unregister_class(cls)
