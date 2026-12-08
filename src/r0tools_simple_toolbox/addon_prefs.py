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

from . import utils as u
from .defines import ADDON_CATEGORY, INTERNAL_NAME
from .keymaps import draw_keymap_settings

log = logging.getLogger(__name__)


def _reregister_panels(self, context):
    from .export_ops.ui import register_panels as export_ops_register_panels
    from .export_ops.ui import unregister_panels as export_ops_unregister_panels
    from .object_sets.ui import register_panels as os_register_panels
    from .object_sets.ui import unregister_panels as os_unregister_panels
    from .vertex_groups.ui import register_panels as vg_register_panels
    from .vertex_groups.ui import unregister_panels as vg_unregister_panels

    log.info("Reregistering panels.")

    os_unregister_panels()
    os_register_panels()

    vg_unregister_panels()
    vg_register_panels()

    export_ops_unregister_panels()
    export_ops_register_panels()


class AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = INTERNAL_NAME

    debug: BoolProperty(name="Debug", description="Set Debug State", default=False)  # type: ignore

    check_update_startup: BoolProperty(
        name="Check Update on Startup",
        description="Flag to set whether to check for extension updates on startup or not",
        default=True,
    )  # type: ignore

    experimental_features: BoolProperty(
        name="Experimental Features",
        description="Toggle experimental features",
        default=False,
    )  # type: ignore

    dev_tools: BoolProperty(
        name="Dev Tools",
        description="Toggle Dev Tool features",
        default=False,
    )  # type: ignore

    clear_sharp_axis_float_prop: FloatProperty(
        name="Clear Sharp Axis Threshold",
        default=0.0,
        min=0.0,
        description="Threshold value for vertex/edge selection",
        update=lambda self, context: u.save_preferences(),
    )  # type: ignore

    OPERATOR_COLUMN_SIZE_X = 0.7

    #########################
    ### CUSTOM PROPERTIES ###
    #########################
    custom_properties_list_rows: IntProperty(name="Custom Properties List Rows", default=6, min=1)  # type: ignore

    #########################
    ### OBJECT ATTRIBUTES ###
    #########################
    object_attributes_list_rows: IntProperty(name="Object Attributes List Rows", default=6, min=1)  # type: ignore

    ###################
    ### OBJECT SETS ###
    ###################
    object_sets_default_colour: FloatVectorProperty(
        name="Object Sets Default Colour",
        subtype="COLOR",
        size=4,  # RGBA
        min=0.0,
        max=1.0,
        default=(1.0, 1.0, 1.0, 1.0),
    )  # type: ignore

    #######################
    ### EDGE DATA RESET ###
    #######################
    edge_reset_sharp: BoolProperty(name="Reset Edge Sharpness", description="Set whether to always reset this component", default=True)  # type: ignore
    edge_reset_seam: BoolProperty(name="Reset Edge Seam", description="Set whether to always reset this component", default=True)  # type: ignore
    edge_reset_crease: BoolProperty(name="Reset Edge Crease", description="Set whether to always reset this component", default=True)  # type: ignore
    edge_reset_bevel_weight: BoolProperty(name="Reset Edge Bevel Weight", description="Set whether to always reset this component", default=True)  # type: ignore

    edge_data_bweight_presets_alt_view: BoolProperty(name="Toggle Alternative View", description="Toggle between a set of buttons configured by arranged presets or a simple set of buttons", default=True)  # type: ignore

    ###############
    ### KEYMAPS ###
    ###############
    keymap_toggle_wire: StringProperty(name="Toggle Wire Display Mode Key", default="FOUR")  # type: ignore
    keymap_object_sets_modal: StringProperty(name="Object Sets Modal Key", default="ONE")  # type: ignore
    keymap_vertex_groups_modal: StringProperty(name="Vertex Groups Modal Key", default="SIX")  # type: ignore

    ##########################
    ### PANEL ATTRIBUTIONS ###
    ##########################
    panel_attributions_object_sets: StringProperty(
        name="Object Sets Panel Categories", default=f"{ADDON_CATEGORY}", update=_reregister_panels
    )  # type: ignore
    panel_attributions_vertex_groups: StringProperty(
        name="Vertex Groups Panel Categories", default=f"{ADDON_CATEGORY}", update=_reregister_panels
    )  # type: ignore
    panel_attributions_export_ops: StringProperty(
        name="Export Ops Panel Categories", default=f"{ADDON_CATEGORY}", update=_reregister_panels
    )  # type: ignore

    ###################
    ### EXPORT SETS ###
    ###################
    # export_settings_global_<format>: one pointer per export format, added below the class
    export_paths_relative_on_save: BoolProperty(
        name="Relative Export Paths on Save",
        description="When saving, store Quick Export paths relative to the .blend file, so they follow the project when folders are renamed or moved",
        default=True,
    )  # type: ignore

    #########################
    ### OBJECT ATTRIBUTES ###
    #########################
    object_attributes_to_keep: StringProperty(
        name="Attributes To Keep",
        description="Comma-separated list of attribute names to never delete",
        default="sharp_edge, uv_seam, custom_normal, material_index, UVMap",
    )  # type: ignore

    r0_double_subdiv_modifier_base_name: StringProperty(
        name="Double Subdiv Modifier Name", default="Subdivision"
    )  # type: ignore

    def draw(self, context):
        addon_object_sets_props = u.get_addon_object_sets_props()

        layout = self.layout
        layout.use_property_split = False

        row = layout.row()
        row.prop(self, "debug", text="Debug Mode")

        row = layout.row()
        row.prop(self, "experimental_features", text="Experimental Features")

        row = layout.row()
        row.prop(self, "check_update_startup", text="Check update on startup")

        layout.prop(self, "clear_sharp_axis_float_prop", text="Clear Sharp Edges Threshold")

        # --- Object Sets ---
        object_sets_settings_box = layout.box()
        row = object_sets_settings_box.row()
        row.label(text="Object Sets Settings")
        row = object_sets_settings_box.row()
        row.prop(addon_object_sets_props, "object_sets_modal_width")
        row = object_sets_settings_box.row()
        row.prop(addon_object_sets_props, "object_sets_list_rows")
        # Object Sets Use Colour
        row = object_sets_settings_box.row()
        row.prop(addon_object_sets_props, "object_sets_use_colour")

        row = object_sets_settings_box.row()
        row.prop(addon_object_sets_props, "object_sets_colour_allow_override")

        if addon_object_sets_props.object_sets_use_colour:
            row = object_sets_settings_box.row()
            row.prop(self, "object_sets_default_colour", text="Default Colour")

        # --- Panel Attributions ---
        from .export_ops.operators import (
            SimpleToolbox_OT_ExportOpsPanelAttributionsRestoreDefaults,
        )
        from .object_sets.operators import (
            SimpleToolbox_OT_ObjectSetsPanelAttributionsRestoreDefaults,
        )
        from .vertex_groups.operators import (
            SimpleToolbox_OT_VertexGroupsPanelAttributionsRestoreDefaults,
        )

        panel_attributions_box = layout.box()
        # --- Object Sets ---
        row = panel_attributions_box.row(align=True)
        row.prop(self, "panel_attributions_object_sets")
        row.operator(SimpleToolbox_OT_ObjectSetsPanelAttributionsRestoreDefaults.bl_idname, text="", icon="LOOP_BACK")

        # --- Vertex Groups ---
        row = panel_attributions_box.row(align=True)
        row.prop(self, "panel_attributions_vertex_groups")
        row.operator(SimpleToolbox_OT_VertexGroupsPanelAttributionsRestoreDefaults.bl_idname, text="", icon="LOOP_BACK")

        # --- Export Ops ---
        row = panel_attributions_box.row(align=True)
        row.prop(self, "panel_attributions_export_ops")
        row.operator(SimpleToolbox_OT_ExportOpsPanelAttributionsRestoreDefaults.bl_idname, text="", icon="LOOP_BACK")
        row = layout.row()
        row.prop(self, "export_paths_relative_on_save")

        # --- Custom Properties ---
        custom_properties_settings_box = layout.box()
        row = custom_properties_settings_box.row(align=True)
        row.label(text="Custom Properties Settings")
        row = custom_properties_settings_box.row(align=True)
        row.prop(self, "custom_properties_list_rows")

        # --- Object Attributes ---
        from .data_ops.data_operators import (
            SimpleToolbox_OT_ObjectAttributesRestoreDefaults,
        )

        object_attributes_box = layout.box()
        row = object_attributes_box.row()
        row.label(text="Object Attributes")
        row = object_attributes_box.row(align=True)
        row.prop(self, "object_attributes_to_keep")
        row.operator(SimpleToolbox_OT_ObjectAttributesRestoreDefaults.bl_idname, text="", icon="LOOP_BACK")

        # --- Keymaps ---
        draw_keymap_settings(layout, self)

    def save_axis_threshold(self):
        addon_prefs = bpy.context.preferences.addons[INTERNAL_NAME].preferences
        addon_prefs.clear_sharp_axis_float_prop = self.clear_sharp_axis_float_prop
        # log.info(f"Saved Property: clear_sharp_axis_float_prop -> {self.clear_sharp_axis_float_prop}")


# Adds one global export settings slot per format in FORMATS (export_settings_global_fbx, _gltf, _obj, _usd, ...).
# Saves writing a PointerProperty by hand for each format.
# A format added to FORMATS gets its slot here automatically.
# Must run after the class definition and before register() because Blender ignores annotations added after registration.
from .export_ops.formats import global_settings_annotations  # noqa: E402

AddonPreferences.__annotations__.update(global_settings_annotations())


# ===================================================================
#   Register & Unregister
# ===================================================================

classes = [
    AddonPreferences,
]


def register():
    for cls in classes:
        log.debug(f"[INFO] Register {cls.__name__}")
        bpy.utils.register_class(cls)


def unregister():
    for cls in classes:
        log.debug(f"[INFO] Unregister {cls.__name__}")
        bpy.utils.unregister_class(cls)


def unregister():
    for cls in classes:
        log.debug(f"[INFO] Unregister {cls.__name__}")
        bpy.utils.unregister_class(cls)
