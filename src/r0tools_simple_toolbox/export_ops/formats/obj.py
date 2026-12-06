from .base import ExportFormat

OBJ = ExportFormat(
    key="obj",
    enum_value=2,
    label="Wavefront OBJ",
    short_label="OBJ",
    description="Wavefront OBJ (.obj)",
    icon="FILE_3D",
    operator="wm.obj_export",
    selection_prop="export_selected_objects",
    extensions=(".obj",),
    skip={"export_selected_objects", "collection"},
    sections=(
        ("Transform", ("forward_axis", "up_axis", "global_scale")),
        ("Objects", ("apply_modifiers", "export_eval_mode")),
        (
            "Geometry",
            (
                "export_uv",
                "export_normals",
                "export_colors",
                "export_curves_as_nurbs",
                "export_triangulated_mesh",
                "export_vertex_groups",
            ),
        ),
        (
            "Grouping",
            ("export_object_groups", "export_material_groups", "export_smooth_groups", "smooth_group_bitflags"),
        ),
        ("Materials", ("export_materials", "export_pbr_extensions", "path_mode")),
        ("Animation", ("export_animation", "start_frame", "end_frame")),
    ),
)
