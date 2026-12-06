import logging

from .panel import register_panels, unregister_panels  # noqa: F401

log = logging.getLogger(__name__)


def register():
    from . import panel

    panel.register()


def unregister():
    from . import panel

    panel.unregister()
