"""``log`` — always on. The SQLite row is written by the pipeline before any
action runs (so other actions can attach media to it); this plugin only adds a
line to the application log."""

import logging

from .base import Action, register

log = logging.getLogger("app.events")


@register
class LogAction(Action):
    name = "log"

    def run(self, event, params):
        log.info("Rule '%s': %s #%s conf=%.2f zone=%s", event.rule, event.label, event.track_id,
                 event.confidence, event.zone or "-")
        return None
