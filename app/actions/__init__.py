"""Rule actions. Each action is a small plugin class registered by name."""

from ..config import KNOWN_ACTIONS
from .base import REGISTRY, Action, ActionContext, ActionEvent, ActionRunner, register  # noqa: F401
from . import clip, log_action, snapshot, sound, telegram, webhook  # noqa: F401  (registers plugins)

assert set(REGISTRY) == KNOWN_ACTIONS, f"KNOWN_ACTIONS out of sync: {set(REGISTRY) ^ KNOWN_ACTIONS}"

__all__ = ["REGISTRY", "Action", "ActionContext", "ActionEvent", "ActionRunner", "register"]
