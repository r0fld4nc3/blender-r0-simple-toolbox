from .base import ExportFormat

FBX = ExportFormat(
    key="fbx",
    enum_value=0,
    label="FBX",
    short_label="FBX",
    description="Autodesk FBX (.fbx)",
    icon="FILE_3D",
    operator="export_scene.fbx",
    selection_prop="use_selection",
    extensions=(".fbx",),
    source_class=("io_scene_fbx", "ExportFBX"),
    skip={"use_selection", "use_active_collection", "collection", "batch_mode", "use_batch_own_dir"},
    sections=(
        ("Include", ("object_types", "use_visible", "use_custom_props")),
        (
            "Transform",
            (
                "global_scale",
                "apply_scale_options",
                "axis_forward",
                "axis_up",
                "apply_unit_scale",
                "use_space_transform",
                "bake_space_transform",
            ),
        ),
        (
            "Geometry",
            (
                "mesh_smooth_type",
                "use_subsurf",
                "use_mesh_modifiers",
                "use_mesh_modifiers_render",
                "use_mesh_edges",
                "use_triangles",
                "use_tspace",
                "colors_type",
                "prioritize_active_color",
            ),
        ),
        (
            "Armature",
            (
                "primary_bone_axis",
                "secondary_bone_axis",
                "armature_nodetype",
                "use_armature_deform_only",
                "add_leaf_bones",
            ),
        ),
        (
            "Animation",
            (
                "bake_anim",
                "bake_anim_use_all_bones",
                "bake_anim_use_nla_strips",
                "bake_anim_use_all_actions",
                "bake_anim_force_startend_keying",
                "bake_anim_step",
                "bake_anim_simplify_factor",
            ),
        ),
        ("Paths", ("path_mode", "embed_textures", "use_metadata")),
    ),
)
