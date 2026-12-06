import importlib
import logging

# Import order here is really important!
from .operators import *  # isort: skip
from .exporter import *  # isort: skip
from .. import utils as u  # isort: skip

log = logging.getLogger(__name__)

# List of submodules, keep in sync with imports
modules_load_order = (
    "entries",
    "migrate",
    "operators",
    "exporter",
    "formats",
    "ui",
)

modules = [importlib.import_module(f".{name}", __package__) for name in modules_load_order]


def register():
    for mod in modules:
        if hasattr(mod, "register"):
            mod.register()
            log.debug(f"Registered: {mod.__name__}")

    # Older FBX-only data. Scenes are migrated again on every file load
    from .migrate import migrate_all

    migrate_all()


def unregister():
    for mod in reversed(modules):
        if hasattr(mod, "unregister"):
            mod.unregister()
            log.debug(f"Unregistered: {mod.__name__}")
