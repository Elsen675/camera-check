"""``telegram`` — send the annotated photo with a caption via the Telegram Bot API.

Token and chat id come from ``.env``: ``TELEGRAM_BOT_TOKEN`` and ``TELEGRAM_CHAT_ID``.
If they are missing the action is skipped with a warning (once)."""

import logging

import cv2
import requests

from .base import Action, register

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/{method}"


@register
class TelegramAction(Action):
    name = "telegram"

    def __init__(self, ctx):
        super().__init__(ctx)
        self._warned = False

    def run(self, event, params):
        token = self.ctx.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = str(params.get("chat_id") or self.ctx.getenv("TELEGRAM_CHAT_ID"))
        if not token or not chat_id:
            if not self._warned:
                log.warning("telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set in .env — skipping")
                self._warned = True
            return {"skipped": True}
        ok, buf = cv2.imencode(".jpg", event.frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        timeout = self.ctx.get_config().telegram.timeout
        try:
            resp = requests.post(
                API.format(token=token, method="sendPhoto"),
                data={"chat_id": chat_id, "caption": event.caption()[:1024]},
                files={"photo": ("event.jpg", buf.tobytes(), "image/jpeg")},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            # never log the URL: it contains the bot token
            log.error("telegram: request failed: %s", type(exc).__name__)
            return {"sent": False}
        if not resp.ok:
            desc = ""
            try:
                desc = resp.json().get("description", "")
            except ValueError:
                pass
            log.error("telegram: API error %s %s", resp.status_code, desc)
            return {"sent": False}
        return {"sent": True}
