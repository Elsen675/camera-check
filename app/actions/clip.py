"""``clip`` — save a short MP4 (pre-buffer + a few seconds after) to ``data/clips/``."""

import logging

from .base import Action, media_filename, register

log = logging.getLogger(__name__)


@register
class ClipAction(Action):
    name = "clip"

    def run(self, event, params):
        manager = self.ctx.clip_manager
        if manager is None:
            log.warning("clip action: no clip manager available, skipping")
            return None
        name = media_filename(event, "mp4")
        path = self.ctx.storage.media_dir("clips") / name
        storage, event_id = self.ctx.storage, event.event_id

        def done(ok: bool) -> None:
            if ok:
                storage.update_event(event_id, clip=f"clips/{name}")

        manager.request(path, done)
        return None  # the clip is attached to the event once it has been written
