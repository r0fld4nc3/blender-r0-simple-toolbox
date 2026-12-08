"""
Export format registry.

To add a format: write a module with an ExportFormat (see fbx.py), import it
below and add it to FORMATS. Settings, presets, the dropdown and the exporter
pick it up from here.
"""

import importlib
import logging

from bpy.props import BoolProperty, PointerProperty, StringProperty  # type: ignore

from ... import utils as u
from .base import ExportFormat
from .fbx import FBX
from .gltf import GLTF
from .obj import OBJ
from .usd import USD

log = logging.getLogger(__name__)

FORMATS: tuple[ExportFormat, ...] = (FBX, GLTF, OBJ, USD)
DEFAULT_FORMAT = FBX

for _fmt in FORMATS:
    _fmt.build()

_BY_ID = {fmt.enum_id: fmt for fmt in FORMATS}

# Each format keeps its own enum_value, so FORMATS can be reordered freely
_values = [fmt.enum_value for fmt in FORMATS]
assert len(_values) == len(set(_values)), f"Duplicate ExportFormat.enum_value in {_values}"


# -------------------------------------------------------------------
#   Lookups
# -------------------------------------------------------------------


def get_format(enum_id: str) -> ExportFormat:
    return _BY_ID.get(enum_id, DEFAULT_FORMAT)


def entry_format(export_item) -> ExportFormat:
    return get_format(export_item.export_format)


def format_export_enum_items() -> list[tuple]:
    # String value of export format to show up in export format dropdown: label, short_label
    return [(fmt.enum_id, fmt.short_label, fmt.description, fmt.icon, fmt.enum_value) for fmt in FORMATS]


def settings_classes() -> list[type]:
    return [fmt.settings_class for fmt in FORMATS]


def global_settings(fmt: ExportFormat):
    """Global settings of a format, shared by every export entry of that format."""
    return getattr(u.get_addon_prefs(), f"export_settings_global_{fmt.key}", None)


def override_settings(export_item, fmt: ExportFormat | None = None):
    fmt = fmt or entry_format(export_item)
    return getattr(export_item, f"export_settings_{fmt.key}", None)


def entry_settings(export_item):
    """The settings an export entry exports with: its override when on, otherwise the format's global settings."""
    fmt = entry_format(export_item)
    if export_item.use_override_settings:
        return override_settings(export_item, fmt)
    return global_settings(fmt)


def linked_preset(export_item, fmt: ExportFormat | None = None) -> str:
    fmt = fmt or entry_format(export_item)
    return getattr(export_item, f"linked_preset_{fmt.key}", "")


def set_linked_preset(export_item, name: str, fmt: ExportFormat | None = None):
    fmt = fmt or entry_format(export_item)
    setattr(export_item, f"linked_preset_{fmt.key}", name)


def copy_settings(fmt: ExportFormat, source, target) -> int:
    count = 0
    for name in fmt.prop_names:
        try:
            setattr(target, name, getattr(source, name))
            count += 1
        except (TypeError, ValueError, AttributeError) as e:
            log.warning(f"{fmt.label}: could not copy '{name}': {e}")
    return count


def populate_override_from_global(export_item):
    """The first time an entry overrides a format, start from that format's global settings."""
    if not export_item.use_override_settings:
        return

    fmt = entry_format(export_item)
    populated_prop = f"override_populated_{fmt.key}"
    if getattr(export_item, populated_prop, True):
        return

    source = global_settings(fmt)
    target = override_settings(export_item, fmt)
    if source is not None and target is not None:
        copy_settings(fmt, source, target)

    setattr(export_item, populated_prop, True)


# -------------------------------------------------------------------
#   Property definitions added to other classes
# -------------------------------------------------------------------


def global_settings_annotations() -> dict:
    """export_settings_global_<key> pointers, for the add-on preferences."""
    return {
        f"export_settings_global_{fmt.key}": PointerProperty(
            type=fmt.settings_class, name=f"{fmt.label} Export Settings", description=f"Global {fmt.label} settings"
        )
        for fmt in FORMATS
    }


def entry_annotations() -> dict:
    """Per-format override settings, linked preset and seeded flag, for an export entry."""
    annotations = {}

    for fmt in FORMATS:
        annotations[f"export_settings_{fmt.key}"] = PointerProperty(
            type=fmt.settings_class,
            name=f"{fmt.label} Export Settings",
            description=f"{fmt.label} settings for this entry",
        )
        annotations[f"linked_preset_{fmt.key}"] = StringProperty(
            name=f"Linked {fmt.short_label} Preset",
            description=f"Blender {fmt.label} export preset read on every export. Takes priority over Global and Override settings",
            default="",
        )
        annotations[f"override_populated_{fmt.key}"] = BoolProperty(default=False, options={"HIDDEN"})

    return annotations


# -------------------------------------------------------------------
#   Register & Unregister
# -------------------------------------------------------------------

# Settings PropertyGroups are registered by addon_properties/export_props.py,
# because the export entry and the add-on preferences point to them.
modules_load_order = ("presets",)

modules = [importlib.import_module(f".{name}", __package__) for name in modules_load_order]


def register():
    for mod in modules:
        if hasattr(mod, "register"):
            mod.register()
            log.debug(f"Registered: {mod.__name__}")


def unregister():
    for mod in reversed(modules):
        if hasattr(mod, "unregister"):
            mod.unregister()
            log.debug(f"Unregistered: {mod.__name__}")
