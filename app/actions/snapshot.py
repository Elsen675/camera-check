"""``snapshot`` — save the annotated frame as a JPG in ``data/snapshots/``."""

import cv2

from .base import Action, media_filename, register


@register
class SnapshotAction(Action):
    name = "snapshot"

    def run(self, event, params):
        folder = self.ctx.storage.media_dir("snapshots")
        name = media_filename(event, "jpg")
        quality = int(params.get("quality", 90))
        ok, buf = cv2.imencode(".jpg", event.frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        (folder / name).write_bytes(buf.tobytes())  # imwrite can't handle non-ASCII paths on Windows
        return {"snapshot": f"snapshots/{name}"}
