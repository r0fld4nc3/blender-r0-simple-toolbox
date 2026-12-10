import logging
import math
import time

import bmesh
import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    StringProperty,
)

from .. import utils as u

log = logging.getLogger(__name__)

# Lookups in order of preference (domain, bmesh layer collection getter)
_COLOUR_LAYER_LOOKUPS = (
    ("POINT", lambda bm: bm.verts.layers.float_color),
    ("POINT", lambda bm: bm.verts.layers.color),
    ("CORNER", lambda bm: bm.loops.layers.float_color),
    ("CORNER", lambda bm: bm.loops.layers.color),
)


def _get_or_create_colour_layer(bm, mesh, name: str):
    """
    Find an existing Colour Attribute named `name` on any domain/type, or create one.

    Returns:
        (domain, layer, created). `layer` is None when `name` is already used by a
        non-colour attribute, so nothing can be written.
    """

    for domain, get_layers in _COLOUR_LAYER_LOOKUPS:
        layer = get_layers(bm).get(name)
        if layer is not None:
            return domain, layer, False

    if mesh.attributes.get(name) is not None:
        # Name taken by a non-colour attribute
        return None, None, False

    # Same type: Colour (Float) on Face Corner
    return "CORNER", bm.loops.layers.float_color.new(name), True


def _vertex_values_from_edges(bm, edge_layer, use_max: bool) -> list[float]:
    """Per-vertex value from connected edges that have a value > 0 (average or max)"""
    bm.verts.index_update()
    values = [0.0] * len(bm.verts)

    if edge_layer is None:
        return values

    for vert in bm.verts:
        weights = [edge[edge_layer] for edge in vert.link_edges if edge[edge_layer] > 0.0]
        if weights:
            value = max(weights) if use_max else sum(weights) / len(weights)
            values[vert.index] = max(0.0, min(1.0, value))

    return values


def _fill_colour_attribute(obj, name: str, colour) -> bool:
    """
    Set every element of Colour attribute `name` to `colour` (RGBA).
    Works in Object and Edit mode(s).
    """
    mesh = obj.data

    if obj.mode == u.OBJECT_MODES.EDIT:
        bm = bmesh.from_edit_mesh(mesh)
        for domain, get_layers in _COLOUR_LAYER_LOOKUPS:
            layer = get_layers(bm).get(name)
            if layer is None:
                continue

            if domain == "POINT":
                for vert in bm.verts:
                    vert[layer] = colour
            else:
                for face in bm.faces:
                    for loop in face.loops:
                        loop[layer] = colour

            bmesh.update_edit_mesh(mesh)
            return True
        return False

    colour_attribute = mesh.color_attributes.get(name)
    if colour_attribute is None:
        return False

    colour_attribute.data.foreach_set("color", tuple(colour) * len(colour_attribute.data))
    mesh.update()
    return True


class SimpleToolbox_OT_EdgeDataToVertexColour(bpy.types.Operator):
    bl_label = "Edge Data to Vertex Colours"
    bl_idname = "r0tools.edge_data_to_vertex_colours"
    bl_description = (
        "Convert Edge Data to Vertex Colours.\nAvailable Edge Data to convert:\n- Edge Bevel Weight.\n- Edge Creases"
    )
    bl_options = {"REGISTER", "UNDO"}

    source: EnumProperty(
        name="Convert From",
        description="Edge data to convert",
        items=[
            ("BEVEL_WEIGHTS", "Bevel Weights", "Convert Edge Bevel Weights"),
            ("CREASES", "Creases", "Convert Edge Creases"),
        ],
        default="BEVEL_WEIGHTS",
    )  # type: ignore

    channel: EnumProperty(
        name="Channel",
        description="Colour channel to write the converted values to",
        items=[
            ("R", "Red", "Red Channel"),
            ("G", "Green", "Green Channel"),
            ("B", "Blue", "Blue Channel"),
        ],
        default="R",
    )  # type: ignore

    target_attribute_name: StringProperty(
        name="Attribute Name",
        description="Colour Attribute to write to. Created (Face Corner, Colour Float) if it does not exist",
        default="EdgeData",
    )  # type: ignore

    use_max_value: BoolProperty(
        name="Use Max Value",
        description="Use the heighest value among connected edges in instead of averaging",
        default=False,
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        return any(obj.type == u.OBJECT_TYPES.MESH for obj in u.get_selected_objects(context))

    def invoke(self, context, event):
        addon_edge_data_props = u.get_addon_edge_data_props()

        self.source = addon_edge_data_props.convert_data_as
        self.channel = addon_edge_data_props.apply_value_to_channel_enum
        self.target_attribute_name = addon_edge_data_props.vcol_layer_name
        self.use_max_value = addon_edge_data_props.convert_using_max_value

        return self.execute(context)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "target_attribute_name")

        row = layout.row(align=True)
        row.prop(self, "source", expand=True)

        row = layout.row(align=True)
        row.prop(self, "channel", expand=True)

        layout.prop(self, "use_max_value")

    def execute(self, context):
        attr_name = self.target_attribute_name.strip()
        if not attr_name:
            self.report({"ERROR"}, "Attribute name is empty")
            return {"CANCELLED"}

        channel_index = {"R": 0, "G": 1, "B": 2}[self.channel]
        use_bevel = self.source == "BEVEL_WEIGHTS"

        objects = list(u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]))

        start_time = time.time()

        ### Progress Bar ###
        wm = context.window_manager
        wm.progress_begin(0, len(objects))

        converted = 0
        no_edge_data = []
        name_clash = []

        for i, obj in enumerate(objects):
            mesh = obj.data
            in_edit_mode = obj.mode == u.OBJECT_MODES.EDIT

            if in_edit_mode:
                bm = bmesh.from_edit_mesh(mesh)
            else:
                bm = bmesh.new()
                bm.from_mesh(mesh)

            domain, colour_layer, created = _get_or_create_colour_layer(bm, mesh, attr_name)

            if colour_layer is None:
                name_clash.append(obj.name)
                if not in_edit_mode:
                    bm.free()
                wm.progress_update(i + 1)
                continue

            if use_bevel:
                edge_layer = u.bmesh_get_bevel_weight_edge_layer(bm)
            else:
                edge_layer = u.bmesh_get_crease_layer(bm)

            if edge_layer is None:
                no_edge_data.append(obj.name)

            values = _vertex_values_from_edges(bm, edge_layer, self.use_max_value)

            # Only picked channel changes. New Attribute starts Black.
            if domain == "POINT":
                for vert in bm.verts:
                    colour = [0.0, 0.0, 0.0, 1.0] if created else list(vert[colour_layer])
                    colour[channel_index] = values[vert.index]
                    vert[colour_layer] = colour
            else:
                for face in bm.faces:
                    for loop in face.loops:
                        colour = [0.0, 0.0, 0.0, 1.0] if created else list(loop[colour_layer])
                        colour[channel_index] = values[loop.vert.index]
                        loop[colour_layer] = colour

            if in_edit_mode:
                bmesh.update_edit_mesh(mesh)
            else:
                bm.to_mesh(mesh)
                bm.free()
                mesh.update()

            # Make attribute active so it's visible in Viewport mode
            colour_attribute = mesh.color_attributes.get(attr_name)
            if colour_attribute is not None:
                mesh.color_attributes.active_color = colour_attribute

            converted += 1
            wm.progress_update(i + 1)

        wm.progress_end()

        # Remember last used name in panel
        u.get_addon_edge_data_props().vcol_layer_name = attr_name

        total_time = time.time() - start_time
        source_label = "Bevel Weights" if use_bevel else "Creases"
        msg = f"{source_label} -> '{attr_name}' ({self.channel}) on {converted} object(s) in {total_time:.3f}s"

        if name_clash:
            msg += f". Skipped, '{attr_name}' is not a Colour Attribute: {', '.join(name_clash)}"
        if no_edge_data:
            msg += f". No {source_label} data on: {', '.join(no_edge_data)}"

        log.info(f"[EdgeDataToVertexColour] {msg}")
        self.report({"WARNING"} if (name_clash or no_edge_data) else {"INFO"}, msg)

        return {"FINISHED"} if converted else {"CANCELLED"}


class SimpleToolbox_OT_CreateEdgeDataColourAttribute(bpy.types.Operator):
    bl_label = "Create Colour Attribute"
    bl_idname = "r0tools.edge_data_create_colour_attribute"
    bl_description = (
        "Create the target Colour Attribute on the selected meshes if it does not exist, and make it active"
    )
    bl_options = {"REGISTER", "UNDO"}

    attribute_name: StringProperty(
        name="Attribute Name",
        description="Colour Attribute to create or make active",
        default="EdgeData",
    )  # type: ignore

    data_type: EnumProperty(
        name="Type",
        items=[
            ("FLOAT_COLOR", "Colour", "32-bit float per channel"),
            ("BYTE_COLOR", "Byte Colour", "8 bits per channel"),
        ],
        default="FLOAT_COLOR",
    )  # type: ignore

    domain: EnumProperty(
        name="Domain",
        items=[
            ("CORNER", "Face Corner", "Store per face corner"),
            ("POINT", "Vertex", "Store per vertex"),
        ],
        default="CORNER",
    )  # type: ignore

    fill: EnumProperty(
        name="Fill",
        description="How a newly created Colour Attribute is filled",
        items=[
            ("BLACK", "Create Non-Filled", "Create with all channels at 0"),
            ("WHITE", "Create Filled", "Create with all channels at 1"),
        ],
        default="BLACK",
    )  # type: ignore

    @classmethod
    def poll(cls, context):
        return any(obj.type == u.OBJECT_TYPES.MESH for obj in u.get_selected_objects(context))

    def invoke(self, context, event):
        addon_edge_data_props = u.get_addon_edge_data_props()
        self.attribute_name = addon_edge_data_props.vcol_layer_name
        self.fill = addon_edge_data_props.vcol_create_fill
        return self.execute(context)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "attribute_name")

        row = layout.row(align=True)
        row.prop(self, "data_type", expand=True)

        row = layout.row(align=True)
        row.prop(self, "domain", expand=True)

        row = layout.row(align=True)
        row.prop(self, "fill")

    def execute(self, context):
        attr_name = self.attribute_name.strip()
        if not attr_name:
            self.report({"ERROR"}, "Attribute name is empty")
            return {"CANCELLED"}

        created = 0
        activated = 0
        name_clash = []

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            mesh = obj.data
            colour_attribute = mesh.color_attributes.get(attr_name)

            if colour_attribute is None:
                if mesh.attributes.get(attr_name) is not None:
                    # Name taken
                    name_clash.append(obj.name)
                    continue

                colour_attribute = mesh.color_attributes.new(name=attr_name, type=self.data_type, domain=self.domain)
                fill_colour = (1.0, 1.0, 1.0, 1.0) if self.fill == "WHITE" else (0.0, 0.0, 0.0, 1.0)
                _fill_colour_attribute(obj, attr_name, fill_colour)
                # Refetch as the reference can go stale after Edit Mode bmesh
                colour_attribute = mesh.color_attributes.get(attr_name)
                created += 1

            mesh.color_attributes.active_color = colour_attribute
            activated += 1

        # Remember last used name in Panel
        u.get_addon_edge_data_props().vcol_layer_name = attr_name

        msg = f"'{attr_name}': created on {created}, active on {activated} object(s)"
        if name_clash:
            msg += f". Skipped, '{attr_name}' is not a colour attribute: {', '.join(name_clash)}"
            self.report({"WARNING"}, msg)
        else:
            self.report({"INFO"}, msg)

        return {"FINISHED"} if activated else {"CANCELLED"}


class SimpleToolbox_OT_SelectEdgesWithValue(bpy.types.Operator):
    bl_label = "Select Edges With Value"
    bl_idname = "r0tools.edge_data_select_edges_with_value"
    bl_description = "Select Edges with Bevel Weight or Creases with the determined assigned value"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.EDIT_MESH]

    value_to_select: FloatProperty(default=0.0)  # type: ignore

    select_bweights: BoolProperty(default=True)  # type: ignore
    select_creases: BoolProperty(default=False)  # type: ignore

    @classmethod
    def description(cls, context, properties):
        value = round(properties.value_to_select, 2)

        if value == 0.0:
            return f"Select all Sharp Edges that have no Bevel Weight or Crease value assigned"

        return f"Select all Edges with Bevel Weight or Creases have an assigned value of {value}"

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            bm = bmesh.from_edit_mesh(obj.data)

            bm.edges.ensure_lookup_table()

            edge_bevel_layer = u.bmesh_get_bevel_weight_edge_layer(bm)
            crease_layer = u.bmesh_get_crease_layer(bm)

            if not edge_bevel_layer:
                edge_bevel_layer = u.bmesh_new_bevel_weight_edge_layer(bm)

            if not crease_layer:
                crease_layer = u.bmesh_new_crease_layer(bm)

            active_edge = None

            for edge in bm.edges:
                should_select = False

                # Edge-case: Select 0%
                # Selecting with 0% makes no sense without a specific context because
                # it would select all edges with no bevel edge weight.
                # It would make more sense to only select edges with 0% that are also sharp edges.
                zero_edge_case = math.isclose(self.value_to_select, 0)

                if self.select_bweights and edge_bevel_layer:
                    bweight_value = edge[edge_bevel_layer]
                    if math.isclose(bweight_value, self.value_to_select):
                        # Edge-case: 0%
                        if zero_edge_case:
                            should_select = not edge.smooth
                        else:
                            should_select = True

                if self.select_creases and crease_layer:
                    crease_value = edge[crease_layer]
                    if math.isclose(crease_value, self.value_to_select):
                        # Edge-case: 0%
                        if zero_edge_case:
                            should_select = not edge.smooth
                        else:
                            should_select = True

                # Update edge selection state
                if edge.select != should_select:
                    edge.select = should_select

                    if should_select and not active_edge:
                        active_edge = edge

            if active_edge:
                bm.select_history.clear()
                bm.select_history.add(edge)

            bmesh.update_edit_mesh(obj.data)

        return {"FINISHED"}


class SimpleToolbox_OT_ApplyEdgeDataValuePreset(bpy.types.Operator):
    bl_label = "Apply"
    bl_idname = "r0tools.apply_selected_edge_data_value_preset"
    bl_description = "Apply selected Edge Bevel Weight value preset to selected edges.\n\nMODIFIERS:\n- SHIFT: Select bevel weighted edges with value.\n- CTRL: Select creased edges with value"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.EDIT_MESH]
    preset_index: IntProperty(default=-1)  # type: ignore
    value: FloatProperty(default=-1.0)  # type: ignore

    select_instead: BoolProperty(default=False)  # type: ignore

    select_bweights: BoolProperty(default=False)  # type: ignore
    select_creases: BoolProperty(default=False)  # type: ignore

    @classmethod
    def description(cls, context, properties):
        value = round(properties.value, 2)

        if value == 0.0:
            return f"Apply selected Edge Bevel Weight value of {value} to selected edges.\n\n++SPECIAL CASE++: Selecting edges with a value of 0 will instead select ALL Sharp Edges that have no Bevel Weight or Crease value assigned to them.\n\nMODIFIERS:\n- SHIFT: Select all Sharp Edges that have no Bevel Weight value assigned.\n- CTRL: Select all Sharp Edges that have no Crease value assigned."

        return f"Apply selected Edge Bevel Weight or Crease value of {value} to selected edges.\n\nMODIFIERS:\n- SHIFT: Select Bevel Weighted edges with value {value}.\n- CTRL: Select Creased edges with value {value}"

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def invoke(self, context, event):
        self.select_instead = False  # Always reset
        self.select_bweights = False  # Always reset
        self.select_creases = False  # Always reset

        if event.shift:
            self.select_instead = True
            self.select_bweights = True
            self.select_creases = False
        elif event.ctrl:
            self.select_instead = True
            self.select_bweights = False
            self.select_creases = True

        return self.execute(context)

    def draw(self, context):
        layout = self.layout
        if self.select_instead:
            layout.label(text="Select: ")
        else:
            layout.label(text="Apply: ")
        layout.prop(self, "value", text="Value")

    def execute(self, context):
        addon_edge_data_props = u.get_addon_edge_data_props()

        apply_as_bevel_weight = addon_edge_data_props.apply_as_bevel_weights
        apply_as_crease = addon_edge_data_props.apply_as_creases

        value = -1

        # Prioritise `value`
        if self.value >= 0:
            value = self.value
        elif self.preset_index >= 0:
            # Ensure index is not out of bounds
            presets = addon_edge_data_props.edge_bweights_presets.presets
            if self.preset_index < len(presets):
                value = presets[self.preset_index].value
            else:
                self.report({"ERROR", f"Preset index {self.preset_index} is out of range."})
                return {"CANCELLED"}

        # Exit if we still don't have a valid value
        if value < 0:
            self.report({"INFO"}, "No value or preset specified.")
            return {"FINISHED"}

        if self.select_instead:
            if 0 <= value <= 1:
                # fmt: off
                bpy.ops.r0tools.edge_data_select_edges_with_value(
                    value_to_select=value,
                    select_bweights=self.select_bweights,
                    select_creases=self.select_creases
                )
                # fmt: on
            else:
                return {"CANCELLED"}
        else:
            for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
                bm = bmesh.from_edit_mesh(obj.data)

                bm.edges.ensure_lookup_table()

                crease_layer = u.bmesh_get_crease_layer(bm)
                edge_bevel_layer = u.bmesh_get_bevel_weight_edge_layer(bm)

                if not edge_bevel_layer:
                    edge_bevel_layer = u.bmesh_new_bevel_weight_edge_layer(bm)

                if not crease_layer:
                    crease_layer = u.bmesh_new_crease_layer(bm)

                for edge in bm.edges:
                    if edge.select:
                        if apply_as_bevel_weight:
                            edge[edge_bevel_layer] = value

                        if apply_as_crease:
                            edge[crease_layer] = value

                bmesh.update_edit_mesh(obj.data)

        return {"FINISHED"}


class SimpleToolbox_OT_ApplyEdgeDataValueFromActiveEdge(bpy.types.Operator):
    bl_label = "Apply from Active Edge"
    bl_idname = "r0tools.apply_edge_data_value_from_active_edge"
    bl_description = (
        "Applies to all selected edges the data value (edge bevel weight or crease) from the active selected edge"
    )
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.EDIT_MESH]

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        addon_edge_data_props = u.get_addon_edge_data_props()

        source_value = None
        source_found = False
        source_layer = None

        apply_as_bevel_weight = addon_edge_data_props.apply_as_bevel_weights
        apply_as_crease = addon_edge_data_props.apply_as_creases

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            # Create bmesh representation for each
            bm = bmesh.from_edit_mesh(obj.data)
            bm.edges.ensure_lookup_table()
            active_element = bm.select_history.active

            # Check if the active element is an edge
            if active_element and isinstance(active_element, bmesh.types.BMEdge):
                if apply_as_bevel_weight:
                    layer = u.bmesh_get_bevel_weight_edge_layer(bm)
                    if layer is None:
                        continue
                    source_value = active_element[layer]
                elif apply_as_crease:
                    layer = u.bmesh_get_crease_layer(bm)
                    if layer is None:
                        continue
                    source_value = active_element[layer]

                source_found = True
                source_layer = layer
                break

        if not source_layer:
            self.report({"WARNING"}, "Data layer not present in object with active edge. Assign a value first.")
            return {"CANCELLED"}

        if not source_found:
            self.report({"WARNING"}, "No active edge found in selection")
            return {"CANCELLED"}

        if not any([apply_as_bevel_weight, apply_as_crease]):
            return {"CANCELLED"}

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            # Create bmesh representation for each
            bm = bmesh.from_edit_mesh(obj.data)
            bm.edges.ensure_lookup_table()

            if apply_as_bevel_weight:
                get_layer = u.bmesh_get_bevel_weight_edge_layer
                new_layer = u.bmesh_new_bevel_weight_edge_layer
            elif apply_as_crease:
                get_layer = u.bmesh_get_crease_layer
                new_layer = u.bmesh_new_crease_layer

            layer = get_layer(bm)
            if layer is None:
                layer = new_layer(bm)

            for edge in bm.edges:
                if edge.select:
                    edge[layer] = source_value

            bmesh.update_edit_mesh(obj.data)

        return {"FINISHED"}


class SimpleToolbox_OT_SelectEdgeDataValueFromActiveEdge(bpy.types.Operator):
    bl_label = "Select from Active Edge"
    bl_idname = "r0tools.select_edge_data_value_from_active_edge"
    bl_description = "Selects all edges the data value (edge bevel weight or crease) from the active selected edge"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.EDIT_MESH]

    add_to_selection: BoolProperty(name="Add to selection", default=False)  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def invoke(self, context, event):
        self.add_to_selection = False  # Always reset

        if event.shift:
            self.add_to_selection = True

        return self.execute(context)

    def execute(self, context):
        addon_edge_data_props = u.get_addon_edge_data_props()

        source_value = None
        source_found = False
        source_layer = None

        apply_as_bevel_weight = addon_edge_data_props.apply_as_bevel_weights
        apply_as_crease = addon_edge_data_props.apply_as_creases

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            # Create bmesh representation for each
            bm = bmesh.from_edit_mesh(obj.data)
            bm.edges.ensure_lookup_table()
            active_element = bm.select_history.active

            # Check if the active element is an edge
            if active_element and isinstance(active_element, bmesh.types.BMEdge):
                if apply_as_bevel_weight:
                    layer = u.bmesh_get_bevel_weight_edge_layer(bm)
                    if layer is None:
                        continue
                    source_value = active_element[layer]
                elif apply_as_crease:
                    layer = u.bmesh_get_crease_layer(bm)
                    if layer is None:
                        continue
                    source_value = active_element[layer]

                source_found = True
                source_layer = layer
                break

        if not source_layer:
            self.report({"WARNING"}, "Data layer not present in object with active edge. Assign a value first.")
            return {"CANCELLED"}

        if not source_found:
            self.report({"WARNING"}, "No active edge found in selection")
            return {"CANCELLED"}

        if not any([apply_as_bevel_weight, apply_as_crease]):
            return {"CANCELLED"}

        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            # Create bmesh representation for each
            bm = bmesh.from_edit_mesh(obj.data)
            bm.edges.ensure_lookup_table()

            # Clear selection
            if not self.add_to_selection:
                for vert in bm.verts:
                    vert.select = False
                for edge in bm.edges:
                    edge.select = False
                for face in bm.faces:
                    face.select = False

            if apply_as_bevel_weight:
                get_layer = u.bmesh_get_bevel_weight_edge_layer
            elif apply_as_crease:
                get_layer = u.bmesh_get_crease_layer

            layer = get_layer(bm)
            if layer is None:
                continue

            for edge in bm.edges:
                if math.isclose(edge[layer], source_value):
                    edge.select = True

            bm.select_flush_mode()

            bmesh.update_edit_mesh(obj.data)

        return {"FINISHED"}


class SimpleToolbox_OT_SelectColourAttributeLayer(bpy.types.Operator):
    bl_label = "Select Colour Attribute Layer"
    bl_idname = "r0tools.select_vcol_layer"
    bl_description = "Set the named Colour Attribute as active on the selected objects"
    bl_options = {"REGISTER", "UNDO"}

    accepted_contexts = [u.OBJECT_MODES.OBJECT, u.OBJECT_MODES.EDIT_MESH]

    attribute_name: StringProperty(name="Attribute Name", description="Colour Attributes to make active")  # type: ignore

    @classmethod
    def poll(cls, context):
        return context.mode in cls.accepted_contexts and u.get_selected_objects(context)

    def execute(self, context):
        self.attribute_name = self.attribute_name or u.get_addon_edge_data_props().vcol_layer_name

        objects_applied = 0
        for obj in u.iter_scene_objects(selected=True, types=[u.OBJECT_TYPES.MESH]):
            colour_attribute = obj.data.color_attributes.get(self.attribute_name, None)
            if colour_attribute:
                obj.data.color_attributes.active_color = colour_attribute
                objects_applied += 1

        msg = f"Selected Colour Attribute '{self.attribute_name}' for {objects_applied} Objects"
        log.info(msg)
        self.report({"INFO"}, msg)

        return {"FINISHED"}


# fmt: off
classes = [
    SimpleToolbox_OT_EdgeDataToVertexColour,
    SimpleToolbox_OT_CreateEdgeDataColourAttribute,
    SimpleToolbox_OT_ApplyEdgeDataValuePreset,
    SimpleToolbox_OT_SelectEdgesWithValue,
    SimpleToolbox_OT_ApplyEdgeDataValueFromActiveEdge,
    SimpleToolbox_OT_SelectEdgeDataValueFromActiveEdge,
    SimpleToolbox_OT_SelectColourAttributeLayer
]
# fmt: on


def register():
    for cls in classes:
        log.debug(f"Register {cls.__name__}")
        bpy.utils.register_class(cls)


def unregister():
    for cls in classes:
        log.debug(f"Unregister {cls.__name__}")
        bpy.utils.unregister_class(cls)
