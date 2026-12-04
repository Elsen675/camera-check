"""``webhook`` — POST the event as JSON to a URL (smart relays, lights, Home Assistant …).

URL from the rule (``- webhook: {url: http://...}``) or ``webhook.url`` in config."""

import logging

import requests

from .base import Action, register

log = logging.getLogger(__name__)


@register
class WebhookAction(Action):
    name = "webhook"

    def run(self, event, params):
        cfg = self.ctx.get_config().webhook
        url = str(params.get("url") or cfg.url or "").strip()
        if not url:
            log.warning("webhook: no URL configured (webhook.url in config.yaml) — skipping")
            return {"skipped": True}
        try:
            resp = requests.post(url, json=event.to_json(), timeout=float(params.get("timeout", cfg.timeout)))
        except requests.RequestException as exc:
            log.error("webhook: POST to %s failed: %s", url, exc)
            return {"sent": False}
        if resp.status_code >= 400:
            log.error("webhook: %s answered HTTP %s", url, resp.status_code)
            return {"sent": False}
        return {"sent": True}
