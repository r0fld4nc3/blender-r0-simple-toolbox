import logging
from dataclasses import dataclass, field
from typing import Callable

import bpy

from ... import utils as u
from . import factory

log = logging.getLogger(__name__)

OTHER_SECTION = "Other"


@dataclass
class ExportFormat:
    """
    Describes one export format: which Blender operator writes it and how its settings are built,
    grouped in the UI and turned into operator arguments.
    """

    key: str  # Lower case, used in property names: export_settings_global_<key>
    enum_value: int  # Saved in .blend files to remember an entry's format. Unique, never change or reuse one
    label: str  # Shown in the format dropdown
    short_label: str  # Shown as a tag in the export list
    description: str
    icon: str
    operator: str  # e.g. "export_scene.fbx"
    selection_prop: str  # Operator property that limits the export to selected objects
    extensions: tuple[str, ...]  # Allowed file extensions, the first is the default

    # Where the settings come from. (module, class) for Python exporters, None to read the operator's RNA
    source_class: tuple[str, str] | None = None

    # Operator properties Quick Export sets itself or that should never be stored
    skip: set[str] = field(default_factory=set)

    # (section title, (property names...)). Anything not listed goes in "Other"
    sections: tuple[tuple[str, tuple[str, ...]], ...] = ()

    # Fallback items for dynamic enums, used if the exporter add-on is disabled
    enum_fallbacks: dict[str, list] = field(default_factory=dict)

    # Optional: pick the extension from the settings (glTF: GLB or separate)
    extension_from_settings: Callable | None = None

    # Filled by build()
    settings_class: type | None = field(default=None, init=False)
    prop_names: tuple[str, ...] = field(default=(), init=False)
    build_error: str = field(default="", init=False)

    # -----------------------------------------------------------------
    #   Building
    # -----------------------------------------------------------------

    @property
    def enum_id(self) -> str:
        return self.key.upper()

    @property
    def settings_class_name(self) -> str:
        return f"r0SimpleToolbox_PG_{self.key.upper()}ExportSettings"

    @property
    def preset_subdir(self) -> str:
        return f"operator/{self.operator}"

    @property
    def filter_glob(self) -> str:
        return ";".join(f"*{ext}" for ext in self.extensions)

    def build(self) -> type:
        """Create the settings PropertyGroup class. Called once, at import time."""
        annotations = {}

        try:
            if self.source_class:
                annotations = factory.annotations_from_class(*self.source_class, self.skip, self.enum_fallbacks)
            else:
                annotations = factory.annotations_from_rna(self.operator, self.skip)
        except Exception as e:
            self.build_error = str(e)
            log.error(f"Could not read the {self.label} exporter settings: {e}")

        self.prop_names = tuple(annotations.keys())
        self.settings_class = factory.make_settings_group(
            self.settings_class_name, annotations, f"{self.label} export settings, mirrored from Blender's exporter"
        )
        return self.settings_class

    # -----------------------------------------------------------------
    #   Exporting
    # -----------------------------------------------------------------

    def _operator(self):
        mod, fn = self.operator.split(".")
        return getattr(getattr(bpy.ops, mod), fn)

    def operator_prop_names(self) -> set[str]:
        """Property names the exporter has in the running Blender, or an empty set if it is missing."""
        try:
            return set(self._operator().get_rna_type().properties.keys()) - {"rna_type"}
        except (KeyError, AttributeError, RuntimeError):
            return set()

    def is_available(self) -> bool:
        return bool(self.operator_prop_names())

    def unavailable_reason(self) -> str:
        if self.build_error:
            return f"{self.label} settings could not be read: {self.build_error}"
        return f"The {self.label} exporter is not available. Check that its add-on is enabled in Preferences."

    def settings_to_kwargs(self, settings) -> dict:
        """All stored settings as operator keyword arguments."""
        kwargs = {}

        for name in self.prop_names:
            value = getattr(settings, name)
            if hasattr(value, "__len__") and not isinstance(value, (str, set)):
                value = tuple(value)  # bpy arrays
            kwargs[name] = value

        return kwargs

    def export(self, filepath: str, **kwargs):
        """Run the exporter on the selected objects. Unknown keys are dropped."""
        valid = self.operator_prop_names()
        call_kwargs = {k: v for k, v in kwargs.items() if k in valid}
        call_kwargs[self.selection_prop] = True

        dropped = set(kwargs) - valid
        if dropped:
            log.debug(f"{self.label}: ignoring settings this Blender does not have: {sorted(dropped)}")

        return self._operator()(filepath=filepath, **call_kwargs)

    # -----------------------------------------------------------------
    #   Paths
    # -----------------------------------------------------------------

    def extension(self, settings=None, path: str = "") -> str:
        """The extension to write. Keeps the path's own extension when it is a valid one."""
        if self.extension_from_settings and settings is not None:
            return self.extension_from_settings(settings)

        current = u.split_extension(path)[1].lower() if path else ""
        return current if current in self.extensions else self.extensions[0]

    def with_extension(self, path: str, settings=None) -> str:
        """Path with the right extension. Plain string handling keeps Blender's '//' prefix intact."""
        if not path:
            return path
        return u.split_extension(path)[0] + self.extension(settings, path)

    # -----------------------------------------------------------------
    #   UI
    # -----------------------------------------------------------------

    def iter_sections(self):
        """Yield (title, property names) for every section that has at least one property."""
        listed = set()
        available = set(self.prop_names)

        for title, names in self.sections:
            present = [n for n in names if n in available]
            listed.update(names)
            if present:
                yield title, present

        others = [n for n in self.prop_names if n not in listed]
        if others:
            yield OTHER_SECTION, others

    def draw_settings(self, layout, settings, panel_id: str):
        """Draw every setting, grouped in foldable sections."""
        if not self.prop_names:
            layout.label(text=self.unavailable_reason(), icon="ERROR")
            return

        for title, names in self.iter_sections():
            header, body = layout.panel(f"{panel_id}_{self.key}_{title.lower().replace(' ', '_')}", default_closed=True)
            header.label(text=title)

            if body is None:
                continue

            col = body.column()
            col.use_property_split = True
            col.use_property_decorate = False

            for name in names:
                col.prop(settings, name)
