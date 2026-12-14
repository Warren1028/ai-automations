"""Webhook receiver: verify signature -> normalise -> score -> upsert into GoHighLevel.

Run:  WEBHOOK_SECRET=s3cret DRY_RUN=1 python app.py
Then: see README for a curl example. Set GHL_TOKEN, GHL_LOCATION_ID and DRY_RUN=0 to go live.
Standard library only.
"""
import hashlib
import hmac
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from ghl import GHLClient, GHLError
from scoring import normalize, score, tags_for

log = logging.getLogger("webhook")


def sign(secret, body):
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def alert(message):
    """Stand-in for an email/Slack alert. Swap for smtplib or a Slack webhook."""
    log.error("ALERT: %s", message)


def process(raw_body, signature, secret, ghl):
    """Pure function that returns (http_status, response_dict). Easy to test without a server."""
    if not signature or not hmac.compare_digest(signature, sign(secret, raw_body)):
        return 401, {"error": "bad signature"}
    try:
        lead = normalize(json.loads(raw_body))
    except (ValueError, json.JSONDecodeError) as e:
        return 422, {"error": str(e)}
    points = score(lead)
    tags = tags_for(points)
    try:
        result = ghl.upsert_contact(lead, tags, points)
    except GHLError as e:
        alert(f"GHL upsert failed for {lead['email']}: {e}")
        return 502, {"error": "crm unavailable, lead logged for retry"}
    return 200, {"score": points, "tags": tags, "crm": result}


class Handler(BaseHTTPRequestHandler):
    secret = ""
    ghl = None

    def do_POST(self):
        if self.path != "/lead":
            return self._reply(404, {"error": "not found"})
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        status, body = process(raw, self.headers.get("X-Signature", ""), self.secret, self.ghl)
        self._reply(status, body)

    def _reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    logging.basicConfig(level=logging.INFO)
    Handler.secret = os.environ["WEBHOOK_SECRET"]
    Handler.ghl = GHLClient(os.environ.get("GHL_TOKEN", ""), os.environ.get("GHL_LOCATION_ID", ""),
                            dry_run=os.environ.get("DRY_RUN", "1") == "1")
    port = int(os.environ.get("PORT", "8080"))
    log.info("listening on :%s (dry_run=%s)", port, Handler.ghl.dry_run)
    HTTPServer(("", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
