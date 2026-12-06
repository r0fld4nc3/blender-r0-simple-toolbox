"""
Build PropertyGroups that mirror the settings of one of Blender's exporters.

Python exporters (FBX, glTF) are copied from their operator class annotations, so dynamic enums such as glTF's export format keep working.
Exporters written in C (OBJ, USD) are always registered, so they are copied from the operator's RNA.
"""

import importlib
import logging

import bpy
from bpy.props import (  # type: ignore
    BoolProperty,
    BoolVectorProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    IntVectorProperty,
    StringProperty,
)

log = logging.getLogger(__name__)

# File browser and call-site properties. Quick Export controls these itself
ALWAYS_SKIP = {
    "filepath",
    "directory",
    "filename",
    "files",
    "check_existing",
    "filter_glob",
    "filemode",
    "display_type",
    "sort_method",
    "hide_props_region",
}

# Keyword arguments that only make sense on the operator itself
_DROPPED_KEYWORDS = {"update", "get", "set", "poll", "get_transform", "set_transform"}

# Dynamic enum items must stay referenced from Python, or Blender shows garbage
_enum_items_cache: dict[tuple[str, str], list] = {}


def is_skipped(name: str, extra_skip: set[str]) -> bool:
    return name in ALWAYS_SKIP or name in extra_skip or name.startswith("filter_")


def _safe_items_callback(key: tuple[str, str], callback, fallback: list):
    """Wrap a dynamic enum items callback so it can never raise inside the UI."""

    def items(self, context):
        try:
            result = list(callback(self, context))
        except Exception as e:  # The exporter add-on may be disabled
            log.debug(f"Enum items for {key} fell back to defaults: {e}")
            result = list(fallback)

        _enum_items_cache[key] = result
        return result

    return items


def annotations_from_class(
    module_name: str, class_name: str, skip: set[str], enum_fallbacks: dict[str, list] | None = None
) -> dict:
    """Copy the property definitions of a Python operator class (and its mix-ins)."""
    enum_fallbacks = enum_fallbacks or {}
    cls = getattr(importlib.import_module(module_name), class_name)
    out = {}

    for bl_class in reversed(cls.__mro__):
        for name, deferred in (bl_class.__dict__.get("__annotations__") or {}).items():
            if is_skipped(name, skip) or not hasattr(deferred, "function"):
                continue

            kw = {k: v for k, v in deferred.keywords.items() if k not in _DROPPED_KEYWORDS}
            kw["options"] = set(kw.get("options", set())) - {"SKIP_SAVE", "HIDDEN"}

            if callable(kw.get("items")):
                kw["items"] = _safe_items_callback((class_name, name), kw["items"], enum_fallbacks.get(name, []))

            out[name] = deferred.function(**kw)

    return out


_SCALAR = {
    "BOOLEAN": (BoolProperty, BoolVectorProperty),
    "INT": (IntProperty, IntVectorProperty),
    "FLOAT": (FloatProperty, FloatVectorProperty),
}


def annotations_from_rna(op_idname: str, skip: set[str]) -> dict:
    """Copy the property definitions of a registered operator from its RNA."""
    mod, fn = op_idname.split(".")
    rna = getattr(getattr(bpy.ops, mod), fn).get_rna_type()
    out = {}

    for p in rna.properties:
        name = p.identifier
        if name == "rna_type" or is_skipped(name, skip) or p.is_hidden:
            continue

        kw = {"name": p.name, "description": p.description}

        if p.type in _SCALAR:
            single, vector = _SCALAR[p.type]

            if p.array_length:
                func = vector
                kw.update(size=p.array_length, default=tuple(p.default_array))
            else:
                func = single
                kw["default"] = p.default

            if p.type != "BOOLEAN":
                kw.update(min=p.hard_min, max=p.hard_max, soft_min=p.soft_min, soft_max=p.soft_max)

            if p.type == "FLOAT":
                kw.update(step=int(p.step), precision=p.precision)

            if p.type == "FLOAT" or p.subtype not in {"NONE", "UNSIGNED"}:
                kw["subtype"] = "NONE" if p.subtype == "UNSIGNED" else p.subtype

            out[name] = func(**kw)

        elif p.type == "STRING":
            out[name] = StringProperty(default=p.default, maxlen=p.length_max, **kw)

        elif p.type == "ENUM":
            items = [(i.identifier, i.name, i.description, i.icon, i.value) for i in p.enum_items]
            if not items:
                log.debug(f"{op_idname}.{name}: dynamic enum skipped")
                continue

            if p.is_enum_flag:
                out[name] = EnumProperty(items=items, default=set(p.default_flag), options={"ENUM_FLAG"}, **kw)
            else:
                out[name] = EnumProperty(items=items, default=p.default, **kw)

    return out


def make_settings_group(class_name: str, annotations: dict, doc: str = "") -> type:
    return type(
        class_name,
        (bpy.types.PropertyGroup,),
        {"__annotations__": dict(annotations), "__doc__": doc or class_name},
    )
