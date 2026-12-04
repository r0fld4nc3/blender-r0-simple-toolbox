import importlib
import logging
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)
from mathutils import Matrix, Quaternion, Vector

from . import settings
from . import utils as u
from .defines import INTERNAL_NAME
from .logs import set_root_logger_level
from .uv_ops import effective_thresholds, select_small_uv_islands

log = logging.getLogger(__name__)

# ===================================================================
#   MISC
# ===================================================================

# Store the original draw method BEFORE modifying it
_BUILTIN_ORIENTATIONS_PIE = bpy.types.VIEW3D_MT_orientations_pie
_ORIGINAL_ORIENTATIONS_PIE_DRAW = _BUILTIN_ORIENTATIONS_PIE.draw


def modified_orientations_pie_draw(self, context):
    """
    Modified draw method for the built-in Transform Orientations Pie Menu.

    Adds View More Operator and calls a custom Custom Transform Orientations Pie to show all Custom Transform Orientations.
    """

    # Call the stored original draw method directly
    _ORIGINAL_ORIENTATIONS_PIE_DRAW(self, context)

    len_custom_orientations = len(CustomTransformsOrientationsTracker.get_tracked_custom_orientations())
    if len_custom_orientations > 0:
        layout = self.layout
        pie = layout.menu_pie()
        pie.operator(
            "r0tools.show_custom_orientations_pie",
            text="View Custom",
            text_ctxt="Orientation",
        )


class CustomTransformsOrientationsTracker:
    # Class variable to store the list of custom orientations
    _custom_orientations = []
    _last_tracked_orientations = set()

    @classmethod
    # @bpy.app.handlers.persistent
    def track_custom_orientations(cls, scene, context=None):
        """
        Persistent handler to monitor and track changes in custom transform orientations.

        :param scene: Current Blender scene
        :param context: Optional context
        """

        log.debug(f"------------- Track Custom Orientations -------------")

        if not u.is_writing_context_safe(scene):
            return None

        try:
            # Attempt to extract current orientations
            current_orientations = cls.get_custom_transform_orientations()
            current_orientation_set = set(current_orientations)

            # Check for added orientations
            added_orientations = current_orientation_set - cls._last_tracked_orientations

            # Check for removed orientations
            removed_orientations = cls._last_tracked_orientations - current_orientation_set

            # Update if there are changes
            if added_orientations or removed_orientations:
                cls._custom_orientations = list(current_orientations)

                for orient in added_orientations:
                    log.debug(f"Custom Orientation Added: {orient}")

                for orient in removed_orientations:
                    log.debug(f"Custom Orientation Removed: {orient}")

                # Update the last tracked set
                cls._last_tracked_orientations = current_orientation_set

                # Update UI
                # for area in bpy.context.screen.areas:
                # area.tag_redraw()
        except Exception as e:
            log.error(f"Error tracking custom orientations: {e}")
            u.context_error_debug(error=e)

    @classmethod
    def get_custom_transform_orientations(cls):
        return u.get_custom_transform_orientations()

    @classmethod
    def get_tracked_custom_orientations(cls):
        """
        Retrieve the list of tracked custom orientations.

        :return: List of custom orientation names
        """
        return cls._custom_orientations

    @classmethod
    def register_handler(cls):
        """
        Register the custom orientation tracking handler.
        """
        # Remove any existing handlers to prevent duplicates
        # cls.unregister_handler()

        # >>>>> Moved to depsgraph.py and handled there
        # log.info(f"Register depsgraph_handler_post: {cls.track_custom_orientations.__name__}")
        # bpy.app.handlers.depsgraph_update_post.append(cls.track_custom_orientations)
        # <<<<<

        # Initial population of custom orientations
        cls._last_tracked_orientations = set(cls.get_custom_transform_orientations())
        cls._custom_orientations = list(cls._last_tracked_orientations)

    @classmethod
    def unregister_handler(cls):
        """
        Unregister the custom orientation tracking handler.
        """
        # Remove the handler if it exists
        if cls.track_custom_orientations in bpy.app.handlers.depsgraph_update_post:
            log.info(f"Unregister depsgraph_handler_post: {cls.track_custom_orientations.__name__}")
            bpy.app.handlers.depsgraph_update_post.remove(cls.track_custom_orientations)


class TRANSFORM_OT_SetCustomOrientation(bpy.types.Operator):
    """
    Operator responsible for picking the chosen Custom Transform Orientations from the Custom Transform Orientations Menu
    """

    bl_label = "Set Custom Orientation"
    bl_idname = "r0tools.set_custom_orientation"
    bl_description = "Sets the picked Custom Transform Orientation"

    orientation: StringProperty(name="Orientation")  # type: ignore

    def execute(self, context):
        # Reset the _invoked flag after selecting an orientation
        VIEW3D_MT_CustomOrientationsPieMenu._invoked = True

        try:
            if self.orientation in u.get_custom_transform_orientations():
                u.get_scene().transform_orientation_slots[0].type = self.orientation
            else:
                CustomTransformsOrientationsTracker.track_custom_orientations(bpy.context.scene)
                report_msg = f"Custom Transform Orientation '{self.orientation}' not found."
                self.report({"WARNING"}, report_msg)
                log.warning(f"{report_msg}")
            return {"FINISHED"}
        except Exception as err:
            report_msg = f"Could not set orientation: {err}"
            self.report({"ERROR"}, report_msg)
            log.warning(f"Could not set orientation: {err}")
            u.context_error_debug(error=err)
            return {"CANCELLED"}


class BUILTINS_OT_IconViewer(bpy.types.Operator):
    bl_label = "Icon Viewer"
    bl_idname = "r0tools.icon_viewer"
    bl_description = "Show the built-in Icon Viewer"
    bl_options = {"REGISTER"}

    def execute(self, context):
        addon_name = "bl_ext.blender_org.icon_viewer"
        if addon_name not in bpy.context.preferences.addons:
            # bpy.ops.preferences.addon_enable(module=addon_name)
            return {"FINISHED"}

        bpy.ops.iv.icons_show("INVOKE_DEFAULT")

        return {"FINISHED"}


# ===================================================================
#   PIE MENUS
# ===================================================================
# Pie menus are arranged in the order West, East, South, North, Northwest, Northeast Southwest Southeast
class VIEW3D_MT_CustomOrientationsPieMenu(bpy.types.Menu):
    bl_label = "Custom Transform Orientations"
    bl_idname = "VIEW3D_MT_r0_custom_orientations_pie"

    _current_start_index = 0
    _invoked = True
    _VALID_CONTEXTS = [u.AREA_TYPES.VIEW_3D]

    @classmethod
    def poll(cls, context):
        if u.get_context_area() not in cls._VALID_CONTEXTS:
            log.info(
                f"Not drawing Custom Transform Orientations Pie: '{u.get_context_area()} not in valid context areas: {cls._VALID_CONTEXTS}"
            )
            return False
        return True

    @classmethod
    def reset(cls):
        """Reset relevant class flags"""
        cls._current_start_index = 0
        cls._invoked = True

    def draw(self, context):
        log.info(f"Draw Custom Transform Orientations Pie Menu")
        layout = self.layout
        pie = layout.menu_pie()

        # Reset index if never called or coming from a different context
        if self.__class__._invoked:
            self.__class__.reset()

        custom_orientations = CustomTransformsOrientationsTracker.get_tracked_custom_orientations()

        # Calulate range of items to display
        remaining_orientations = len(custom_orientations) - self._current_start_index
        start_index = self._current_start_index
        end_index = min(start_index + 8, len(custom_orientations))

        log.debug(f"{remaining_orientations=}")
        log.debug(f"{start_index=}")
        log.debug(f"{end_index=}")

        total_added = 0  # 8 is the maximum allowed
        for orientation_name in custom_orientations[self.__class__._current_start_index :]:
            # Add custom transform to pie menu as an operator if not exceptions raised
            try:
                op = pie.operator(
                    "r0tools.set_custom_orientation",
                    text=orientation_name,
                    text_ctxt="Orientation",
                )
                # op.bl_description = f"Sets the > {orientation_name} < Custom Transform Orientation"
                op.orientation = orientation_name

                # Update iterations
                total_added += 1
                log.debug(f"({self.__class__._current_start_index}) {orientation_name}")
            except Exception as err:
                log.error(f"Error adding Custom Orientation to Pie Menu: {err}")
                u.context_error_debug(error=err)

            # "View More" if there are additional orientations
            if total_added == 7 and remaining_orientations > 8:
                try:
                    op = pie.operator("wm.call_menu_pie", text="View More", text_ctxt="Orientation")
                    op.name = "VIEW3D_MT_r0_custom_orientations_pie"

                    # Store the next starting index for the next call
                    # Compensate for now showing last entry with -1, so index starts at missing entry from this round
                    self.__class__._current_start_index = end_index - 1
                    # Ensure we're not treating it as invoked
                    self.__class__._invoked = False

                    # Update iterations
                    total_added += 1
                    log.debug(f"({self.__class__._current_start_index}) {orientation_name}")
                except Exception as err:
                    log.error(f"Error adding View More to Pie Menu: {err}")
                    u.context_error_debug(error=err)

            # Break the fill loop if we've successfully filled 8 entries
            if total_added >= 8:
                log.debug(f"Menu entries limit reached! Total added: {total_added}")
                break


class SimpleToolbox_OT_ShowCustomOrientationsPie(bpy.types.Operator):
    """
    Operator that is responsible for calling the Pie Menu.
    """

    bl_label = "Show Custom Transform Orientations Pie Menu"
    bl_idname = "r0tools.show_custom_orientations_pie"
    bl_description = "Show a pie menu with a maximum of 8 custom transform orientations"

    def execute(self, context):
        # Reset the _invoked flag after selecting an orientation
        VIEW3D_MT_CustomOrientationsPieMenu._invoked = True

        bpy.ops.wm.call_menu_pie(name="VIEW3D_MT_r0_custom_orientations_pie")
        return {"FINISHED"}


# ===================================================================
#   EXPERIMENTAL
# ===================================================================
class SimpleToolbox_OT_ExperimentalOP(bpy.types.Operator):
    bl_label = "Exp Op 1"
    bl_idname = "r0tools.experimental_op_1"
    bl_description = ""
    bl_options = {"REGISTER"}

    def get_viewport(self, context):
        # Get the active 3D viewport
        for area in context.screen.areas:
            if area.type == "VIEW_3D":
                # Get the region and region 3D view
                region = None
                rv3d = None
                for r in area.regions:
                    if r.type == "WINDOW":
                        region = r
                        break
                rv3d = area.spaces[0].region_3d

                # Exit the loop once we find a valid viewport
                break

        # Validate viewport
        if not (region and rv3d):
            self.report({"ERROR"}, "Could not find 3D viewport")
            return (None, None)

        return region, rv3d

    def get_loose_vertices(self, obj):
        obj_verts = [v.index for v in obj.data.vertices]
        loop_verts = []  # Vertices which are part of a loop
        loose_verts = []

        # bpy.ops.mesh.select_non_manifold() # Requires Edit Mode

        for p in obj.data.polygons:
            poly_idx = p.index
            poly_verts = [p.vertices[0], p.vertices[1], p.vertices[2]]
            loop_verts.append(poly_verts)

            log.debug(f"P{poly_idx}: {poly_verts}")

        for v in obj_verts:
            found = False
            for vert_loop in loop_verts:
                if v in vert_loop:
                    found = True
                    break

            if not found:
                loose_verts.append(v)

        if loose_verts:
            log.debug(f"{obj.name} has {len(loose_verts)} loose vertices: {loose_verts}")

        return loose_verts

    def execute(self, context):
        log.info("------------- Experimental Operator 1 -------------")
        region, rv3d = self.get_viewport(context)

        # Get the actual viewport dimensions
        viewport_width = region.width
        viewport_height = region.height
        viewport_diagonal = math.sqrt(viewport_width**2 + viewport_height**2)

        log.info(f"Viewport WxH: {viewport_width}x{viewport_height}")

        orig_active = context.view_layer.objects.active

        visible_objects = [o for o in u.iter_scene_objects() if o.visible_get()]

        for o in visible_objects:
            self.get_loose_vertices(o)

        context.view_layer.objects.active = orig_active

        return {"FINISHED"}


# ===================================================================
#   DEV OPS
# ===================================================================
class SimpleToolbox_OT_ReloadNamedScripts(bpy.types.Operator):
    bl_label = "Reload Script(s)"
    bl_idname = "r0tools.reload_named_scripts"
    bl_description = "Reload only specified scripts from a name text box"
    bl_options = {"REGISTER"}

    def get_input_modules(self) -> list[str]:
        text = u.get_addon_props().reload_modules_prop
        modules = []
        if text:
            modules.extend([t.strip() for t in text.split(",")])

        return modules

    def reload_module(self, mod_name) -> bool:
        try:
            # Check if the module is already imported
            if mod_name in sys.modules:
                # Reload the module
                module = sys.modules[mod_name]
                importlib.reload(module)

                # If it's an addon, re-register its classes
                if hasattr(module, "register"):
                    try:
                        module.unregister()
                    except Exception as unreg_err:
                        log.error(f"Error unregistering {mod_name}: {unreg_err}")

                    try:
                        module.register()
                    except Exception as reg_err:
                        log.error(f"Error re-registering {mod_name}: {reg_err}")

                log.info(f"Reloaded {mod_name}")
                return True
            else:
                log.info(f"Module {mod_name} not found in sys.modules")
                return False
        except Exception as e:
            log.error(f"Error reloading {mod_name}: {e}")
            return False

    def execute(self, context):
        log.info("------------- Reload Named Scripts -------------")
        modules = self.get_input_modules()

        if not modules:
            modules.append(INTERNAL_NAME)

        failures = []
        successes = []
        if modules:
            for module in modules:
                try:
                    success = self.reload_module(module)
                except Exception as e:
                    log.error(e)
                    success = False
                if success:
                    successes.append(module)
                else:
                    failures.append(module)

        log.info(f"Reloaded: {successes}")
        log.info(f"Failed: {failures}")

        reload_msg = f"Reloaded {len(successes)}. Unable to reload {len(failures)}"

        try:
            self.report({"INFO"}, reload_msg)
        except Exception as e:
            log.error(f"Error reporting results: {e}")

        u.show_notification(reload_msg)

        return {"FINISHED"}


class SimpleToolbox_OT_FixImageDataPaths(bpy.types.Operator):
    bl_label = "Fix Image Data Paths"
    bl_idname = "r0tools.fix_image_data_paths"
    bl_description = "Attempts to fix image data paths for broken link/filepath data references.\n-SHIFT: Dry Run (will not make any changes. Check terminal for output)"
    bl_options = {"REGISTER", "UNDO"}

    dry_run: BoolProperty(default=False, name="Dry Run")  # type: ignore

    def invoke(self, context, event):
        self.dry_run = event.shift

        return self.execute(context)

    def execute(self, context):
        blender_version = f"{bpy.app.version[0]}.{bpy.app.version[1]}"
        config_path = u.get_bl_config_path()

        if not config_path:
            log.warning(f"Config path '{config_path}' is not valid.")
            return {"FINISHED"}

        for image in bpy.data.images:
            fp: str = image.filepath

            is_relative_fp: bool = fp.startswith("//") or fp.startswith("\\\\")

            if not Path(fp).exists() and not is_relative_fp:
                fp_split = fp.split(blender_version)
                if len(fp_split) > 1:
                    log.info(f"Fix  : {fp}")
                    fp_fix = config_path + fp_split[1]
                    if Path(fp_fix).exists():
                        if not self.dry_run:
                            image.filepath = fp_fix
                            log.info(f"Fixed: {fp_fix}")
                        else:
                            log.info(f"[DRY] Fixed: {fp_fix}")
                    else:
                        log.info(f"Not fixed: {fp} -> ({fp_fix})")

        return {"FINISHED"}


class SimpleToolbox_OT_ReloadImages(bpy.types.Operator):
    bl_label = "Reload Images"
    bl_idname = "r0tools.reload_images"
    bl_description = "Reloads textures loaded and referenced in the current Blend file"
    bl_options = {"REGISTER", "UNDO"}

    print_full_path: BoolProperty(default=False, name="Print full path")  # type: ignore

    def invoke(self, context, event):
        self.print_full_path = event.shift

        return self.execute(context)

    def execute(self, context):
        images = list(bpy.data.images)
        total = len(bpy.data.images) - 1
        last = total - 1

        # Print column widths, compute once up-front
        counter_width = len(f"[{last}/{last}]")
        name_width = max((len(image.name) for image in images), default=0)

        for idx, image in enumerate(images):
            counter = f"[{idx:>{len(str(last))}}/{last}]"  # right-align the index so the numbers line up ([ 5/21])

            if image.filepath:
                if self.print_full_path:
                    abs_path: Path = Path(bpy.path.abspath(image.filepath, library=image.library)).resolve()
                else:
                    abs_path = image.filepath
            else:
                abs_path = "<no filepath>"  # generated / packed

            log.info(f"{counter} Reload: {image.name:<{name_width}} ({abs_path})")
            image.reload()

        self.report({"INFO"}, f"Reloaded {total} images")

        return {"FINISHED"}


# ===================================================================
#   OBJECT OPS
# ===================================================================
class SimpleToolbox_OT_ClearChildrenRecurse(bpy.types.Operator):
    bl_label = "Clear Children"
    bl_idname = "r0tools.clear_all_objects_children"
    bl_description = "For each selected object, clears parenting keeping transform for each child object.\n\n- SHIFT: Recursively clears parenting for ALL object children and sub-children"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return u.get_selected_objects(context) and context.mode == u.OBJECT_MODES.OBJECT

    recurse: BoolProperty(name="Recursively clear all children", default=False)  # type: ignore

    def process_child_object(self, child):
        """Handle visibility and selection state for a child object"""

        was_hidden = child.hide_get()
        was_hidden_viewport = child.hide_viewport

        if was_hidden:
            child.hide_set(False)

        if was_hidden_viewport:
            child.hide_viewport = False

        child.select_set(True)
        bpy.context.view_layer.objects.active = child
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")

        if was_hidden:
            child.hide_set(True)

        if was_hidden_viewport:
            child.hide_viewport = True

    def invoke(self, context, event):
        self.recurse = False  # Always reset

        if event.shift:
            self.recurse = True

        return self.execute(context)

    def execute(self, context):
        log.info("------------- Clear Object(s) Children -------------")
        parent_objs = 0
        total_children_cleared = 0

        problem_objects = []

        active_obj = bpy.context.view_layer.objects.active

        # Match selected objects' data names to mesh names
        for o in u.iter_scene_objects(selected=True):
            log.debug(f"Iter {o.name}")

            for child in u.iter_obj_children(o, recursive=self.recurse):
                # log.info(f"Child: {child.name}")
                try:
                    self.process_child_object(child)
                    total_children_cleared += 1
                except Exception as e:
                    log.error(e)
                    u.context_error_debug(error=e)
                    problem_objects.append(child)

            parent_objs += 1

        bpy.context.view_layer.objects.active = active_obj

        cleared_msg = f"Cleared {total_children_cleared} child objects for {parent_objs} main objects."
        # u.show_notification(cleared_msg)
        self.report({"INFO"}, cleared_msg)

        if problem_objects:
            u.deselect_all()
            for obj in problem_objects:
                if obj.name in bpy.data.objects:
                    obj.select_set(True)
                    child.hide_set(False)
                    child.hide_viewport = False
            issues_msg = f"The following objects have raised issues: {', '.join([obj.name for obj in problem_objects])}"
            u.show_notification(issues_msg)
            self.report({"WARNING"}, issues_msg)

        return {"FINISHED"}


class SimpleToolbox_OT_RemoveUnusedMaterials(bpy.types.Operator):
    bl_idname = "r0tools.remove_unused_material_slots"
    bl_label = "Remove Unused Materials"
    bl_description = "Remove material slots not used by any face on all selected mesh objects"
    bl_options = {"REGISTER", "UNDO"}

    fix_broken_assignments: bpy.props.BoolProperty(
        name="Fix Broken Assignments",
        description="Ensure objects with broken/invalid assignments have at least one material assigned (the default assignment is material in the first slot)",
        default=True,
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode == u.OBJECT_MODES.OBJECT and any(
            u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH])
        )

    def invoke(self, context, event):
        self.fix_broken_assignments = not event.shift

        return self.execute(context)

    def execute(self, context):
        log.info("------------- Remove Unused Materials -------------")

        # Fix broken assignments first
        if self.fix_broken_assignments:
            fixed: int = 0
            for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
                if u.ensure_material_assignment(obj):
                    fixed += 1

        # Slot count per selected mesh, to report what was removed
        before = {
            obj: len(obj.material_slots)
            for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH], context=context)
        }

        original_active = u.get_active_object()
        if not original_active:
            original_active = u.set_active_object(next(iter(before)))

        bpy.ops.object.material_slot_remove_unused()

        u.set_active_object(original_active)

        removed = 0
        for obj, count in before.items():
            gone = count - len(obj.material_slots)
            removed += gone
            if gone:
                log.debug(f"'{obj.name}': removed {gone} slot(s)")

        self.report({"INFO"}, f"Removed {removed} unused material slot(s) from {len(before)} object(s)")
        return {"FINISHED"}


class SimpleToolbox_OT_DuplicateActiveMaterial(bpy.types.Operator):
    bl_idname = "r0tools.active_material_duplicate"
    bl_label = "Duplicate Material"
    bl_description = (
        "Duplicate the active material and add it to the material slot list without overriding the active slot"
    )
    bl_options = {"REGISTER", "UNDO"}

    placement: bpy.props.EnumProperty(
        name="Placement",
        description="Where to place the duplicated material slot",
        items=(
            (
                "APPEND",
                "Append",
                "Add the duplicated material at the end of the material slot list",
            ),
            (
                "AFTER_ACTIVE",
                "After Active Slot",
                "Insert the duplicated material slot directly after the active slot",
            ),
        ),
        default="AFTER_ACTIVE",
    )  # type: ignore

    make_active: bpy.props.BoolProperty(
        name="Make Duplicate Active", description="Select the new duplicated material slot after creation", default=True
    )  # type: ignore

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return u.can_duplicate_active_material(context)

    def execute(self, context):

        log.info("------------- Duplicate Active Material -------------")

        obj = u.get_active_object()

        if not u.can_duplicate_active_material(context):
            self.report({"WARNING"}, "No active material to duplicate")
            return {"CANCELLED"}

        source_index = obj.active_material_index
        source_slot = obj.material_slots[source_index]
        source_material = source_slot.material
        source_link = source_slot.link

        duplicated_material = source_material.copy()

        new_index = u.append_material_to_new_slot(obj, duplicated_material, link=source_link)

        if self.placement == "AFTER_ACTIVE":
            target_index = source_index + 1

            moved = u.move_material_slot_to_index(context, obj, from_index=new_index, to_index=target_index)

            if moved:
                new_index = target_index
            else:
                msg = f"Duplicated material '{source_material.name}' was appended, but could not be moved after the active slot for Object '{obj.name}'"

                log.warning(msg)

                self.report({"WARNING"}, msg)

        if self.make_active:
            obj.active_material_index = new_index

            msg = f"Duplicated '{source_material.name}' to slot {new_index} for Object '{obj.name}'"

            log.info(msg)

            self.report({"INFO"}, msg)

        return {"FINISHED"}


class SimpleToolbox_OT_FindModifierSearch(bpy.types.Operator):
    bl_idname = "r0tools.find_modifier_search"
    bl_label = "Find Modifiers"
    bl_description = 'Find and select objects whose modifier name(s) or type(s) match the given search text criteria.\nTo search for a mix of name and type and/or multiple criteria, use a comma-separated string, ex.: "!!, weld, nodes"\nNote: Case Insensitive\n\n- SHIFT: Add to selection'
    bl_options = {"INTERNAL"}

    add_to_selection: BoolProperty(default=False, name="Add To Selection")  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode == u.OBJECT_MODES.OBJECT

    def invoke(self, context, event):
        self.add_to_selection = False  # Always reset

        if event.shift:
            self.add_to_selection = True

        return self.execute(context)

    def execute(self, context):
        addon_props = u.get_addon_props()
        addon_find_modifier_props = u.get_addon_find_modifier_props()

        log.info("------------- Find Modifier(s) Search -------------")

        search_text = addon_props.find_modifier_search_text.lower()
        search_terms = [s.strip() for s in search_text.split(",") if s.strip()]

        log.info(f"{search_text=}")
        log.info(f"(FLAG) {self.add_to_selection=}")

        # Use a dictionary to group objects by category.
        # The key will be the modifier name, example: "DATA_TRANSFER".
        # Value is a Set to handle duplicates automatically.
        found_by_category = {}
        mod_names_and_types = {}

        if search_terms:
            view_layer_objs = bpy.context.view_layer.objects

            for obj in view_layer_objs:
                if not u.object_visible(obj):
                    continue

                obj_modifiers = obj.modifiers
                for modifier in obj_modifiers:
                    mod_name = modifier.name.lower()
                    mod_type_lower = modifier.type.lower()

                    mod_type_key = modifier.name

                    for term in search_terms:
                        if term in mod_name or term in mod_type_lower:
                            log.debug(
                                f"Match: term '{term}' in mod name '{mod_name}' or mod type '{mod_type_lower}' on object '{obj.name}'"
                            )

                            if mod_type_key not in found_by_category:
                                found_by_category[mod_type_key] = set()

                            found_by_category[mod_type_key].add(obj)
                            mod_names_and_types[modifier.name] = modifier.type

        found_objects_collection = addon_find_modifier_props.objects_list.found_objects
        found_objects_collection.clear()

        # Sort categories alphabetically
        sorted_categories = sorted(found_by_category.keys())

        for category in sorted_categories:
            header_item = found_objects_collection.add()

            # header_item.category_name = category.replace("_", " ").title()
            cat_mod_type = mod_names_and_types.get(category)
            header_item.category_name = f"{category} ({cat_mod_type})"

            # Sort objects alphabetically
            objects_in_category = sorted(list(found_by_category[category]), key=lambda o: o.name)
            for obj in objects_in_category:
                list_item = found_objects_collection.add()
                list_item.obj = obj

        all_unique_objects = set()
        if found_by_category:
            # The * operator unpacks the sets from the dictionary values
            all_unique_objects = set().union(*found_by_category.values())

        sorted_objects = sorted(list(all_unique_objects), key=lambda o: o.name)

        if not self.add_to_selection:
            u.deselect_all()

        if sorted_objects:
            for obj in sorted_objects:
                u.select_object(obj, add=True, set_active=False)

            u.set_active_object(sorted_objects[-1])

        if not found_by_category and search_terms:
            self.report({"INFO"}, "No objects found with matching modifiers.")

        return {"FINISHED"}


class SimpleToolbox_OT_FindModifierSelectObject(bpy.types.Operator):
    bl_idname = "r0tools.find_modifier_select_object"
    bl_label = "Select Object"
    bl_description = "Select this object and make it active.\n\n- SHIFT: Add to selection"
    bl_options = {"REGISTER", "UNDO"}

    # This property will receive the object name from the UIList button.
    item_index: bpy.props.IntProperty(default=-1)  # type: ignore
    add_to_selection: bpy.props.BoolProperty(default=False)  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode == u.OBJECT_MODES.OBJECT

    def invoke(self, context, event):
        self.add_to_selection = False  # Always reset

        if event.shift:
            self.add_to_selection = True

        return self.execute(context)

    def execute(self, context):
        """
        if self.select_all:
            return self.execute_select_all(context)
        else:
            return self.execute_select_single(context)
        """

        return self.execute_select_single(context)

    def execute_select_all(self, context):
        """Unused"""
        addon_find_modifier_props = u.get_addon_find_modifier_props()
        found_items = addon_find_modifier_props.objects_list.found_objects

        if not found_items:
            self.report({"WARNING"}, "No objects in the list to select.")
            return {"CANCELLED"}

        if not self.add_to_selection:
            u.deselect_all()

        objects_to_select = []
        for item in found_items:
            if item.obj:
                objects_to_select.append(item.obj)

        if not objects_to_select:
            return {"CANCELLED"}

        for obj in objects_to_select:
            # obj.select_set(True)
            u.select_object(obj, add=True, context=context)

        u.set_active_object(objects_to_select[0])

        return {"FINISHED"}

    def execute_select_single(self, context):
        addon_find_modifier_props = u.get_addon_find_modifier_props()
        found_items = addon_find_modifier_props.objects_list.found_objects

        if self.item_index < 0 or self.item_index >= len(found_items):
            self.report({"WARNING"}, "Invalid object list index.")
            return {"CANCELLED"}

        item = found_items[self.item_index]

        if item.category_name:
            self.report({"WARNING"}, "Selected list item is a category header, not an object.")
            return {"CANCELLED"}

        if not item.obj:
            self.report({"WARNING"}, "Object pointer is no longer valid.")
            return {"CANCELLED"}

        if self.add_to_selection:
            u.select_object(item.obj, add=True, context=context)
        else:
            u.deselect_all()
            u.select_object(item.obj, context=context)

        return {"FINISHED"}


class SimpleToolbox_OT_FindModifierSelectCategory(bpy.types.Operator):
    bl_idname = "r0tools.find_modifier_select_category"
    bl_label = "Select in Category"
    bl_description = "Selects all objects in a Category"
    bl_options = {"REGISTER", "UNDO"}

    category_name: StringProperty()  # type: ignore

    extend: BoolProperty(
        name="Extend Selection", description="Add to existing selection", default=False
    )  # type: ignore

    def invoke(self, context, event):
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        find_modifier_props = u.get_addon_find_modifier_props()
        found_objects_collection = find_modifier_props.objects_list.found_objects

        if not self.extend:
            u.deselect_all()

        objects_to_select = []
        in_target_category = False

        for item in found_objects_collection:
            if item.category_name:
                # Found category header
                if item.category_name == self.category_name:
                    in_target_category = True
                elif in_target_category:
                    # Stop when detected another target category
                    break
            elif in_target_category and item.obj:
                objects_to_select.append(item.obj)

        if not objects_to_select:
            self.report({"WARNING"}, f"No objects found in category '{self.category_name}'")

        for obj in objects_to_select:
            u.select_object(obj, add=True)

        return {"FINISHED"}


class SimpleToolbox_OT_FindModifierClearList(bpy.types.Operator):
    bl_idname = "r0tools.find_modifier_clear_list"
    bl_label = "Clear List"
    bl_description = "Clears the found objects list"
    bl_options = {"REGISTER"}

    def execute(self, context):
        addon_find_modifier_props = u.get_addon_find_modifier_props()
        addon_find_modifier_props.objects_list.found_objects.clear()

        return {"FINISHED"}


class SimpleToolbox_OT_ToggleWireDisplay(bpy.types.Operator):
    """Toggle Wire Display"""

    bl_idname = "r0tools.toggle_wire_display_mode"
    bl_label = "Toggle Wire Display"

    def execute(self, context):
        wires = 0
        textureds = 0
        other = 0
        objects = [obj for obj in u.get_selected_objects() if obj and obj.type == "MESH"]

        if not objects:
            return {"FINISHED"}

        for obj in objects:
            if obj.display_type == "WIRE":
                wires += 1
            elif obj.display_type == "TEXTURED":
                textureds += 1
            else:
                other += 1  # SOLID, BOUNDING_BOX, or other modes

        display_mode = "TEXTURED"  # Default
        vp_show_wire = False  # Default

        if wires > textureds and textureds > 0:
            log.debug(f"(1) WIRE")
            display_mode = "WIRE"
            vp_show_wire = True
        elif textureds > wires and wires > 0:
            log.debug(f"(2) TEXTURED")
            display_mode = "TEXTURED"
            vp_show_wire = False
        elif other == len(objects):  # If all objects are neither wire nor textured
            log.debug(f"(3) WIRE")
            display_mode = "WIRE"
            vp_show_wire = True
        else:
            # Default case
            display_mode = "WIRE" if wires == 0 else "TEXTURED"
            vp_show_wire = True if wires == 0 else False

        # Apply the new display type
        for obj in objects:
            obj.display_type = display_mode
            obj.show_wire = vp_show_wire  # Helps revert Hops alteration

        return {"FINISHED"}


class SimpleToolbox_OT_AddDoubleSubdivModifiers(bpy.types.Operator):
    bl_idname = "r0tools.add_double_subdiv_modifiers"
    bl_label = "Add Double Subdiv"

    def execute(self, context):
        addon_prefs = u.get_addon_prefs()
        addon_props = u.get_addon_props()

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            # Check for existing modifiers
            mods = obj.modifiers
            mods_name_type = {mod.name: mod.type for mod in mods}

            subdivs = 0
            for mod_type in mods_name_type.values():
                if subdivs >= 2:
                    break

                if mod_type in ["SUBSURF"]:
                    subdivs += 1

            if subdivs >= 2:
                log.info(f"{obj.name} has minumum {subdivs} subdiv modifiers already.")
                break

            # Add required modifiers
            max_iters = 2 - subdivs
            # Catch negative if needed
            if max_iters < 0:
                max_iters = 0

            for i in range(0, max_iters):
                new_modifier = obj.modifiers.new(name=addon_prefs.r0_double_subdiv_modifier_base_name, type="SUBSURF")
                new_modifier.levels = 2
                new_modifier.render_levels = 2
                new_modifier.quality = 3

                if i == 0 and subdivs < 1:
                    new_modifier.use_creases = True

                if i > 0 or i == max_iters - 1:
                    new_modifier.use_creases = False

        return {"FINISHED"}


class SimpleToolbox_OT_PropagateSubdivLevels(bpy.types.Operator):

    bl_idname = "r0tools.propagate_subdiv_levels"
    bl_label = "Propagate Subdivision Level"
    bl_description = "Propagates the Levels and Render Levels of the active object's subdivision modifier to the subdivision modifier of the selected objects"

    modifier_name: StringProperty(name="Modifier Name", default="")  # type: ignore
    levels: IntProperty(default=2)  # type: ignore

    @classmethod
    def poll(cls, context):
        selection = u.get_selected_objects(context)

        return bool(selection)

    def execute(self, context):
        active_obj = u.get_active_object()
        selection = u.get_selected_objects(context)

        if not selection or not active_obj.modifiers:
            return {"CANCELLED"}

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.CURVE, u.OBJECT_TYPES.MESH]):
            # Check for existing modifiers
            mod = obj.modifiers.get(self.modifier_name)

            if not mod or mod.type != "SUBSURF":
                return {"CANCELLED"}

            mod.levels = self.levels
            mod.render_levels = self.levels

        return {"FINISHED"}


# ===================================================================
#   MESH OPS
# ===================================================================
class SimpleToolbox_OT_DissolveNthEdge(bpy.types.Operator):
    bl_label = "Remove Nth Edges"
    bl_idname = "r0tools.nth_edges_dissolve"
    bl_description = "Remove Nth (every other) edges from edge loops.\nSelect one edge per disconnected mesh to define the starting point.\n\nBy default, the selection automatically expands to include all connected edges in the loop. To limit the operation to only the manually selected contiguous edges or restrict it to the original ring selection, disable 'Expand Edges.'"
    bl_options = {"REGISTER", "UNDO"}

    expand_edges: BoolProperty(name="Expand Edges", default=True)  # type: ignore
    keep_initial_selection: BoolProperty(name="Keep Selected Edges", default=True)  # type: ignore

    @classmethod
    def poll(cls, context):
        # Ensure at least one object is selected
        return u.get_selected_objects(context) and context.mode == u.OBJECT_MODES.EDIT_MESH

    def process_object(self, obj, context):
        log.debug(f"Processing {obj.name}")

        # Ensure Object Mode
        if context.mode != u.OBJECT_MODES.OBJECT:
            u.set_mode_object()

        # Deselect all, and only select relevant object to operate on
        u.deselect_all()

        # Make active
        u.select_object(obj)

        if context.mode != u.OBJECT_MODES.EDIT_MESH:
            u.set_mode_edit()

        # Create a bmesh
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        bm.edges.ensure_lookup_table()
        bm.select_mode = {"EDGE"}

        # Currently selected edges from all meshes
        # Ideally this should only be 1 edge per disconnected mesh
        initial_selection = [edge for edge in bm.edges if edge.select]

        # Edges to delete from all meshes
        edges_delete = []

        for i, edge in enumerate(initial_selection):
            log.debug(f"{i} {edge.index}")

            # Deselect all bm edges
            for e in bm.edges:
                e.select = False

            # Select the one edge being iterated
            edge.select = True
            bm.select_history.clear()  # Optionally clear previous elements
            bm.select_history.add(edge)  # Make active edge

            # Select the ring and nth
            u.mesh_select_edge_rings()

            total_selected = len([edge for edge in bm.edges if edge.select])
            log.debug(f"Total Before Nth: {total_selected}")

            bpy.ops.mesh.select_nth()

            selected_edges = [edge.index for edge in bm.edges if edge.select]

            remaining_edges = total_selected - len(selected_edges)
            log.debug(f"Estimated remaining edges: {remaining_edges}")

            if remaining_edges < 3:
                # We've hit below the threshold, don't process this object
                for e in bm.edges:
                    e.select = False
                continue

            if self.expand_edges:
                u.mesh_select_edge_loops()

            # Store those edges
            edges_delete.extend([edge for edge in bm.edges if edge.select])

            # Deselect initial edge we want to keep
            edge.select = False

        # Make sure to deselect all bm edges too
        for e in bm.edges:
            e.select = False

        for edge in edges_delete:
            edge.select = True
        bm.select_history.validate()  # Ensure that only selected elements are in select_history

        bpy.ops.mesh.dissolve_mode(use_verts=True)

        # Update the mesh
        bmesh.update_edit_mesh(me)
        bm.free()

        # Select initial selection of edges
        if self.keep_initial_selection:
            for edge in initial_selection:
                if edge.is_valid:
                    edge.select = True

        u.set_mode_object()

    def execute(self, context):
        log.info("------------- Dissolve Nth Edges -------------")

        original_active_obj = context.active_object
        original_mode = context.mode

        if original_mode != u.OBJECT_MODES.OBJECT:
            u.set_mode_object()

        # Collect selected mesh objects
        selected_objects = [obj for obj in context.selected_objects if obj.type == u.OBJECT_TYPES.MESH]
        for obj in selected_objects:
            self.process_object(obj, context)

        # Restore selection
        for obj in selected_objects:
            u.select_object(obj, add=True, set_active=False)
        u.set_active_object(original_active_obj)

        # Return to the original active object and mode
        u.set_object_mode(original_mode)

        return {"FINISHED"}


class SimpleToolbox_OT_ResetEdgeData(bpy.types.Operator):
    bl_label = "Reset Edge Data"
    bl_idname = "r0tools.reset_edge_data"
    bl_description = "Removes Seams, Sharps, Creases and Bevel Edge Weights from edges"
    bl_options = {"REGISTER", "UNDO"}

    reset_sharp: BoolProperty(name="Sharp", default=True)  # type: ignore
    reset_seam: BoolProperty(name="Seam", default=True)  # type: ignore
    reset_crease: BoolProperty(name="Crease", default=True)  # type: ignore
    reset_bevel_weight: BoolProperty(name="Bevel Weight", default=True)  # type: ignore

    def draw(self, context):
        layout = self.layout

        row = layout.row()
        row.label(text="Pick what to affect. Changes are persistent.", icon="INFO")

        row = layout.row()
        split = row.split(align=True)
        split.prop(self, "reset_sharp")
        split.prop(self, "reset_seam")

        row = layout.row()
        split = row.split(align=True)
        split.prop(self, "reset_crease")
        split.prop(self, "reset_bevel_weight")

    @classmethod
    def poll(cls, context):
        return u.get_selected_objects(context) and context.mode == u.OBJECT_MODES.EDIT_MESH

    def invoke(self, context, event):
        addon_prefs = u.get_addon_prefs()

        self.reset_sharp = addon_prefs.edge_reset_sharp
        self.reset_seam = addon_prefs.edge_reset_seam
        self.reset_crease = addon_prefs.edge_reset_crease
        self.reset_bevel_weight = addon_prefs.edge_reset_bevel_weight

        # Show the redo panel
        # return context.window_manager.invoke_props_dialog(self)

        return self.execute(context)

    def execute(self, context):
        addon_prefs = u.get_addon_prefs()

        # Sync operator preferences to Addon Preferences
        addon_prefs.edge_reset_sharp = self.reset_sharp
        addon_prefs.edge_reset_seam = self.reset_seam
        addon_prefs.edge_reset_crease = self.reset_crease
        addon_prefs.edge_reset_bevel_weight = self.reset_bevel_weight

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            bm = bmesh.from_edit_mesh(obj.data)

            bm.edges.ensure_lookup_table()

            crease_layer = u.bmesh_get_crease_layer(bm)
            edge_bevel_layer = u.bmesh_get_bevel_weight_edge_layer(bm)

            for edge in bm.edges:
                if edge.select:
                    if self.reset_seam:
                        edge.seam = False
                    if self.reset_sharp:
                        edge.smooth = True  # smooth=True means sharp=False
                    if self.reset_crease and crease_layer:
                        edge[crease_layer] = 0.0

                    if self.reset_bevel_weight and edge_bevel_layer:
                        edge[edge_bevel_layer] = 0.0

            bmesh.update_edit_mesh(obj.data)

        return {"FINISHED"}


class SimpleToolbox_OT_RestoreRotationFromSelection(bpy.types.Operator):
    bl_label = "Restore Rotation"
    bl_idname = "r0tools.rotation_from_selection"
    bl_description = (
        "Use the selected vertices/edges/faces to define how each object should be oriented.\n"
        "By default the selection ends up facing down (e.g. select the base of a pyramid to make it point up).\n\n"
        "SHIFT: Keep the object where it is and move the rotation into its transform instead,\n"
        "so Clear Rotation (Alt+R) makes it upright"
    )
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="Mode",
        items=[
            (
                "ROTATE",
                "Rotate Object",
                "Rotate the object so the selection faces the chosen direction. Mesh data is untouched",
            ),
            (
                "RESTORE",
                "Restore Rotation",
                "Keep the object visually in place. Rotate the mesh data upright and put the inverse rotation on the object, so clearing rotation makes it upright",
            ),
        ],
        default="ROTATE",
    )  # type: ignore

    target_axis: EnumProperty(
        name="Selection Faces",
        description="World direction the selection's normal should point to",
        items=[
            ("NEG_Z", "-Z (Down)", ""),
            ("POS_Z", "+Z (Up)", ""),
            ("NEG_X", "-X", ""),
            ("POS_X", "+X", ""),
            ("NEG_Y", "-Y", ""),
            ("POS_Y", "+Y", ""),
        ],
        default="NEG_Z",
    )  # type: ignore

    pivot: EnumProperty(
        name="Pivot",
        description="Point to rotate around (Rotate Object mode only)",
        items=[
            ("SELECTION", "Selection", "The selection stays in place"),
            ("ORIGIN", "Object Origin", "The object origin stays in place"),
        ],
        default="SELECTION",
    )  # type: ignore

    align_tanget: BoolProperty(
        name="Align Edge to Axis",
        description="Also spin around the target axis so the longest selected edge lines up with world axis",
        default=False,
    )  # type: ignore

    _AXES = {
        "NEG_Z": Vector((0.0, 0.0, -1.0)),
        "POS_Z": Vector((0.0, 0.0, 1.0)),
        "NEG_X": Vector((-1.0, 0.0, 0.0)),
        "POS_X": Vector((1.0, 0.0, 0.0)),
        "NEG_Y": Vector((0.0, -1.0, 0.0)),
        "POS_Y": Vector((0.0, 1.0, 0.0)),
    }

    @classmethod
    def poll(cls, context):
        return context.mode == u.OBJECT_MODES.EDIT_MESH and bool(context.objects_in_mode_unique_data)

    def invoke(self, context, event):
        self.mode = "RESTORE" if event.shift else "ROTATE"
        return self.execute(context)

    def darw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.prop(self, "mode")
        layout.prop(self, "target_axis")
        row = layout.row()
        row.enabled = self.mode == "ROTATE"
        row.prop(self, "pivot")
        layout.prop(self, "align_tanget")

    def execute(self, context):
        log.info("------------- Restore Rotation From Selection -------------")

        target = self._AXES[self.target_axis]
        # Reference axis for the optional spin. Must not be parallel to target
        ref_axis = Vector((0.0, 0.1, 0.0)) if abs(target.x) > 0.5 else Vector((1.0, 0.0, 0.0))

        done = 0
        for obj in context.objects_in_mode_unique_data:
            if obj.type != "MESH":
                continue

            bm = bmesh.from_edit_mesh(obj.data)
            frame = u.selection_frame(bm)
            if frame is None:
                log.debug(f"No usable selection on {obj.name}, skipping.")
                continue
            normal_local, tanget_local, median_local = frame

            mw = obj.matrix_world.copy()
            mat3 = mw.to_3x3()
            normal_world = (mat3.inverted_safe().transposed() @ normal_local).normalized()

            # Shortest rotation taking the selection normal onto the target axis
            delta = normal_world.rotation_difference(target)

            if self.align_tanget and tanget_local is not None:
                t = delta @ (mat3 @ tanget_local)
                t -= t.project(target)
                if t.length > 1e-8:
                    t.normalize()
                    angle = math.atan2(t.cross(ref_axis).dot(target), t.dot(ref_axis))
                    delta = Quaternion(target, angle) @ delta

            if self.mode == "ROTATE":
                pivot = mw @ median_local if self.pivot == "SELECTION" else mw.translation.copy()
                obj.matrix_world = (
                    Matrix.Translation(pivot) @ delta.to_matrix().to_4x4() @ Matrix.Translation(-pivot) @ mw
                )
            else:
                # Mesh data becomes upright in local space, object holds the inverse rotation
                # World result is unchanged: T @ delta^-1 @ S @ (S^-1 @ (delta @ R) @ S) == T @ R @ S

                loc, rot, scale = mw.decompose()
                scale_mat = Matrix.Diagonal(scale)
                data_mat = scale_mat.inverted_safe() @ (delta @ rot).to_matrix() @ scale_mat
                bmesh.ops.transform(bm, matrix=data_mat.to_4x4(), verts=bm.verts)
                bmesh.update_edit_mesh(obj.data)
                obj.matrix_world = Matrix.LocRotScale(loc, delta.inverted(), scale)

            done += 1

        if not done:
            msg = "Nothing selected to orient from."
            log.warning(msg)
            self.report({"WARNING"}, msg)
            return {"CANCELLED"}

        msg = f"Oriented {done} object(s) from selection."
        log.info(msg)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class SimpleToolbox_OT_SelectEmptyObjects(bpy.types.Operator):
    bl_label = "Check Empty Objects"
    bl_idname = "r0tools.select_empty_objects"
    bl_description = "Evaluates which objects in the scene have no or potentially unusable geometry data.\nCondition for a potentially invalid mesh is:\n    - No vertices, edges and faces\n    - No faces but has vertices (non manifold)\nCondition for a potentially invalid curve is:\n    - Less that 1 or no spline points\n\n- SHIFT: Add to current selection"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.OBJECT]

    add_to_selection: BoolProperty(name="Add to Selection", default=False)  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts

    def invoke(self, context, event):
        self.add_to_selection = False  # Always reset

        if event.shift:
            self.add_to_selection = True

        return self.execute(context)

    def execute(self, context):
        log.info("------------- Select Empty Objects -------------")

        if not self.add_to_selection:
            u.deselect_all()

        flagged = []

        # Process mesh objects
        for obj in u.iter_scene_objects(types=[u.OBJECT_TYPES.MESH]):
            # Check if object is visible
            if not u.is_object_visible_in_viewport(obj):
                continue

            log.info(f"Processing: {obj.name}")

            temp_mesh = None
            temp_obj = None

            # Check for relevant modifiers that create geometry
            for modifier in obj.modifiers:
                if modifier.type in {"SOLIDIFY", "SCREW", "BOOLEAN"}:
                    # Create a temporary mesh and object
                    temp_mesh = bpy.data.meshes.new(f"{obj.name}-tempmesh-mod-check")
                    temp_obj = bpy.data.objects.new(f"{obj.name}-tempobj-mod-check", temp_mesh)
                    bpy.context.collection.objects.link(temp_obj)

                    # Copy the original object's transformations
                    temp_obj.location = obj.location.copy()
                    temp_obj.rotation_euler = obj.rotation_euler.copy()
                    temp_obj.scale = obj.scale.copy()

                    # Copy original mesh data to temporary mesh
                    temp_mesh.from_pydata(
                        [v.co for v in obj.data.vertices],
                        [list(edge.vertices) for edge in obj.data.edges],
                        [list(face.vertices) for face in obj.data.polygons],
                    )
                    temp_mesh.update()

                    # Copy relevant modifiers to the temporary object
                    for mod in obj.modifiers:
                        if mod.type in {"SOLIDIFY", "SCREW", "BOOLEAN"}:
                            new_modifier = temp_obj.modifiers.new(name=mod.name, type=mod.type)
                            for prop in dir(mod):
                                if not prop.startswith("_") and prop not in {
                                    "name",
                                    "type",
                                }:
                                    try:
                                        setattr(new_modifier, prop, getattr(mod, prop))
                                    except AttributeError:
                                        pass  # Skip properties that don't exist

                    # Apply the modifiers
                    u.set_active_object(temp_obj)
                    for mod in temp_obj.modifiers:
                        try:
                            bpy.ops.object.modifier_apply(modifier=mod.name)
                        except Exception as e:
                            log.error(f"Error applying modifier '{mod.name}' to temp object '{temp_obj.name}: {e}")

                    u.deselect_object(temp_obj)
                    break  # Exit the modifiers loop

            # Create a BMesh from the temporary or original mesh
            bm = bmesh.new()
            bm.from_mesh(temp_mesh if temp_mesh else obj.data)
            bm.verts.ensure_lookup_table()

            # Check for non-manifold vertices and faces
            non_manifold_verts = [v for v in bm.verts if not v.is_manifold] if bm.verts else True  # True is Manifold
            faces = [f for f in bm.faces]

            log.debug(f"{obj.name} Vertices: {len(bm.verts)}")
            log.debug(f"{obj.name} Non-Manifold: {bool(non_manifold_verts)}")
            log.debug(f"{obj.name} Faces: {len(faces)}")

            # Flag the object if it has non-manifold vertices and no faces
            if non_manifold_verts and not faces:
                flagged.append(obj)

            # Clean up temporary objects and meshes
            if temp_obj:
                log.info(f"Deleting temporary object: {temp_obj.name}")
                bpy.data.objects.remove(temp_obj)
            if temp_mesh:
                log.info(f"Deleting temporary mesh: {temp_mesh.name}")
                bpy.data.meshes.remove(temp_mesh)

            bm.free()

        # Process curve objects
        for obj in u.iter_scene_objects(types=[u.OBJECT_TYPES.CURVE]):
            if not u.is_object_visible_in_viewport(obj):
                continue

            log.info(f"Processing curve: {obj.name}")

            # Check if has spline with points
            has_points = False
            splines = obj.data.splines
            if splines:
                for spline in splines:
                    # Check both bezier and nurbs/poly points
                    if len(spline.bezier_points) > 1 or len(spline.points) > 1:
                        has_points = True
                        break

                log.debug(f"{obj.name} Splines: {len(obj.data.splines)}")
                log.debug(f"{obj.name} Has Points: {has_points}")

            # Flag the curve if it has no points
            if not has_points:
                flagged.append(obj)

        # Report the results
        msg = f"Found {len(flagged)} potentially invalid objects"
        log.info(f"{msg}")
        for i, flagged_obj in enumerate(flagged, start=1):
            log.info(f"({i}) {flagged_obj.name}")
            u.select_object(flagged_obj, add=True, set_active=(i == 1))

        self.report({"INFO"}, msg)

        return {"FINISHED"}


class SimpleToolbox_OT_SelectNonUniformScaleObjects(bpy.types.Operator):
    bl_label = "Check Non-Uniform Objects"
    bl_idname = "r0tools.select_non_uniform_scale_objects"
    bl_description = "Evaluates which objects in the scene have a non-uniform scale. The comparison threshold tolerance can be adjusted"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.OBJECT]

    tolerance: FloatProperty(
        name="Tolerance",
        description="Maximum allowed distance from a scale of (1, 1, 1)",
        default=1e-5,
        min=1e-9,
        soft_max=1e2,
        precision=6,
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts

    def execute(self, context):
        target_scale = Vector((1.0, 1.0, 1.0))

        objs_to_select = [
            obj
            for obj in u.iter_scene_objects(types=[u.OBJECT_TYPES.MESH, u.OBJECT_TYPES.CURVE, u.OBJECT_TYPES.SURFACE])
            if (obj.scale - target_scale).length > self.tolerance
        ]

        if not objs_to_select:
            self.report({"INFO"}, "No objects with non-uniform scale found.")
            return {"FINISHED"}

        u.deselect_all()

        for obj in objs_to_select:
            u.select_object(obj, add=True)

        self.report({"INFO"}, f"Selected {len(objs_to_select)} objects with non-uniform scale.")
        return {"FINISHED"}


class SimpleToolbox_OT_ClearAxisSharpEdgesX(bpy.types.Operator):
    bl_label = "Clear Sharp X"
    bl_idname = "r0tools.clear_sharp_axis_x"
    bl_description = "Clears sharp edges along the X axis"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.OBJECT, u.OBJECT_MODES.EDIT_MESH]

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        u.op_clear_sharp_along_axis("Y")  # Y so as to clear along the axis, not across it
        return {"FINISHED"}


class SimpleToolbox_OT_ClearAxisSharpEdgesY(bpy.types.Operator):
    bl_label = "Clear Sharp X"
    bl_idname = "r0tools.clear_sharp_axis_y"
    bl_description = "Clears sharp edges along the Y axis"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.OBJECT, u.OBJECT_MODES.EDIT_MESH]

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        u.op_clear_sharp_along_axis("X")  # X so as to clear along the axis, not across it
        return {"FINISHED"}


class SimpleToolbox_OT_UVCheckIslandThresholds(bpy.types.Operator):
    bl_label = "Check UV Island Sizes"
    bl_idname = "r0tools.uv_check_island_thresholds"
    bl_description = "Iterates over UV Islands of selected objects and selects islands below defined thresholds"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [
        u.OBJECT_MODES.OBJECT,
        u.OBJECT_MODES.EDIT,
        u.OBJECT_MODES.EDIT_MESH,
    ]

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        log.info("------------- Check UV Islands Size Thresholds -------------")
        t_start = time.perf_counter()

        addon_props = u.get_addon_props()

        uv_x = u.get_uvmap_size_x()
        uv_y = u.get_uvmap_size_y()
        px_scale = uv_x * uv_y

        threshold = (
            addon_props.uvisland_sizecheck_arearelative if addon_props.use_uvisland_sizecheck_arearelative else None
        )

        threshold_px = (
            addon_props.uvisland_sizecheck_area_pixelcoverage
            if addon_props.use_uvisland_sizecheck_area_pixelcoverage
            else None
        )

        threshold_pct = (
            addon_props.uvisland_sizecheck_area_pixelpercentage
            if addon_props.use_uvisland_sizecheck_area_pixelpercentage
            else None
        )

        log.info(f"Texture size: {uv_x}x{uv_y} ({px_scale:,} px²)")

        cutoffs = effective_thresholds(uv_x, uv_y, threshold, threshold_px, threshold_pct)
        if not cutoffs:
            msg = "No size check is enabled, nothing to do"
            log.warning(msg)
            self.report({"WARNING"}, msg)
            return {"CANCELLED"}

        labels = {"relative": "Relative area", "pixels": "Pixel coverage", "percentage": "Pixel percentage"}
        raw_values = {"relative": f"{threshold}", "pixels": f"{threshold_px} px²", "percentage": f"{threshold_pct}%"}
        log.info("Thresholds (each also shown as relative area and pixels):")
        for key, label in labels.items():
            if key in cutoffs:
                rel = cutoffs[key]
                log.info(f"  {label:<17} <= {raw_values[key]:<16} (rel {rel:.3e} | {rel * px_scale:.2f} px²)")
            else:
                log.info(f"  {label:<17} disabled")

        # All checks measure the same quantity, so the largest cutoff decides what gets selected
        dominant = max(cutoffs, key=cutoffs.get)
        log.info(
            f"Effective cutoff: rel {cutoffs[dominant]:.3e} ({cutoffs[dominant] * px_scale:.2f} px²), "
            f"set by '{labels[dominant]}'"
        )

        original_mode = u.OBJECT_MODES.EDIT if context.mode == u.OBJECT_MODES.EDIT_MESH else context.mode
        if context.mode != u.OBJECT_MODES.OBJECT:
            u.set_object_mode(u.OBJECT_MODES.OBJECT)  # Flush Edit-Mode data to meshes once

        total_small_islands = 0
        total_faces = 0
        total_meshes = 0
        skipped_no_uv = []
        objects_with_small = []

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            if not obj.data.uv_layers:
                skipped_no_uv.append(obj.name)
                continue

            islands, faces, _ = select_small_uv_islands(obj, uv_x, uv_y, threshold, threshold_px, threshold_pct)
            total_small_islands += len(islands)
            total_faces += len(faces)
            total_meshes += 1
            if islands:
                objects_with_small.append((obj.name, len(islands)))

        u.set_object_mode(original_mode)
        msg = f"Selected {total_small_islands} small island(s) across {total_meshes} mesh object(s)"

        if skipped_no_uv:
            log.warning(f"Skipped {len(skipped_no_uv)} mesh(es) without UV maps: {', '.join(skipped_no_uv)}")
        if objects_with_small:
            log.info(
                "Objects with small islands: " + ", ".join(f"{name} ({count})" for name, count in objects_with_small)
            )

        msg = f"Selected {total_small_islands} small island(s) across {total_meshes} mesh object(s)"
        log.info(f"{msg} | {total_faces} face(s) | {(time.perf_counter() - t_start) * 1000:.1f} ms total")
        self.report({"INFO"}, msg)

        return {"FINISHED"}


class SimpleToolbox_OT_ClearAxisSharpEdgesZ(bpy.types.Operator):
    bl_label = "Clear Sharp X"
    bl_idname = "r0tools.clear_sharp_axis_z"
    bl_description = "Clears sharp edges along the Z axis (XY plane)"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.OBJECT, u.OBJECT_MODES.EDIT_MESH]

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        u.op_clear_sharp_along_axis("Z")  # Z: along the XY axis
        return {"FINISHED"}


class SimpleToolbox_OT_ToggleDebugMode(bpy.types.Operator):
    bl_label = "Debug"
    bl_idname = "r0tools.toggle_debug_mode"
    bl_description = "Toggle debug mode for more log printing information and context"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        addon_prefs = u.get_addon_prefs()
        addon_prefs.debug = not addon_prefs.debug
        settings_mgr = settings.get_settings_manager()
        if addon_prefs.debug:
            log.info("Set logging mode: DEBUG")
            set_root_logger_level(logging.DEBUG)
            settings_mgr.settings.debug = True
        else:
            log.info("Set logging mode: INFO")
            set_root_logger_level(logging.INFO)
            settings_mgr.settings.debug = False
        return {"FINISHED"}


class SimpleToolbox_OT_ShowAddonPreferences(bpy.types.Operator):
    bl_label = "Open Addon Prefs"
    bl_idname = "r0tools.show_addon_preferences"
    bl_description = "Open the Preferences window with the addon pre-selected"
    bl_options = {"REGISTER", "INTERNAL"}

    def execute(self, context):
        bpy.ops.preferences.addon_show(module=INTERNAL_NAME)
        return {"FINISHED"}


# ===================================================================
#   Register & Unregister
# ===================================================================

# fmt: off
classes = [
    SimpleToolbox_OT_ToggleWireDisplay,
    SimpleToolbox_OT_AddDoubleSubdivModifiers,
    SimpleToolbox_OT_PropagateSubdivLevels,
    
    VIEW3D_MT_CustomOrientationsPieMenu,
    SimpleToolbox_OT_ShowCustomOrientationsPie,
    TRANSFORM_OT_SetCustomOrientation,
    BUILTINS_OT_IconViewer,
    
    SimpleToolbox_OT_ReloadNamedScripts,
    SimpleToolbox_OT_FixImageDataPaths,
    SimpleToolbox_OT_ReloadImages,
    SimpleToolbox_OT_ClearChildrenRecurse,
    
    SimpleToolbox_OT_FindModifierSearch,
    SimpleToolbox_OT_FindModifierSelectObject,
    SimpleToolbox_OT_FindModifierSelectCategory,
    SimpleToolbox_OT_FindModifierClearList,
    
    SimpleToolbox_OT_RemoveUnusedMaterials,
    SimpleToolbox_OT_DuplicateActiveMaterial,
    
    SimpleToolbox_OT_DissolveNthEdge,
    SimpleToolbox_OT_ResetEdgeData,
    SimpleToolbox_OT_RestoreRotationFromSelection,
    SimpleToolbox_OT_SelectEmptyObjects,SimpleToolbox_OT_SelectNonUniformScaleObjects,
    SimpleToolbox_OT_ClearAxisSharpEdgesX,
    SimpleToolbox_OT_ClearAxisSharpEdgesY,
    SimpleToolbox_OT_ClearAxisSharpEdgesZ,

    SimpleToolbox_OT_UVCheckIslandThresholds,

    SimpleToolbox_OT_ToggleDebugMode,
    SimpleToolbox_OT_ShowAddonPreferences,
]
# fmt: on


addon_keymaps = []


def register_keymapping():
    wm = bpy.context.window_manager

    keymap = wm.keyconfigs.addon.keymaps.new(name="3D View", space_type="VIEW_3D")
    keymap_item = keymap.keymap_items.new(
        SimpleToolbox_OT_ShowCustomOrientationsPie.bl_idname, type="NONE", value="PRESS"
    )
    log.debug(f"Added keymap item: {(keymap, keymap_item)}")
    addon_keymaps.append((keymap, keymap_item))


def unregister_keymapping():
    for km, kmi in addon_keymaps:
        km.keymap_items.remove(kmi)
    addon_keymaps.clear()


def register():
    for cls in classes:
        log.debug(f"Register {cls.__name__}")
        bpy.utils.register_class(cls)

    CustomTransformsOrientationsTracker.register_handler()

    _BUILTIN_ORIENTATIONS_PIE.draw = modified_orientations_pie_draw


def unregister():
    for cls in classes:
        log.debug(f"Unregister {cls.__name__}")
        bpy.utils.unregister_class(cls)

    CustomTransformsOrientationsTracker.unregister_handler()

    _BUILTIN_ORIENTATIONS_PIE.draw = _ORIGINAL_ORIENTATIONS_PIE_DRAW
