"""GoHighLevel (LeadConnector API v2) contact upsert with retries and a dry-run mode."""
import json
import time
import urllib.error
import urllib.request

BASE = "https://services.leadconnectorhq.com"
RETRY_STATUS = {429, 500, 502, 503, 504}


class GHLError(Exception):
    pass


class GHLClient:
    def __init__(self, token, location_id, dry_run=False, opener=urllib.request.urlopen, sleep=time.sleep, retries=3):
        self.token, self.location_id, self.dry_run = token, location_id, dry_run
        self.opener, self.sleep, self.retries = opener, sleep, retries

    def upsert_contact(self, lead, tags, score):
        body = {
            "locationId": self.location_id,
            "firstName": lead["firstName"], "lastName": lead["lastName"],
            "email": lead["email"], "phone": lead["phone"],
            "companyName": lead["company"], "source": lead["source"],
            "tags": tags,
        }
        if self.dry_run:
            return {"dry_run": True, "would_send": body, "score": score}
        req = urllib.request.Request(
            f"{BASE}/contacts/upsert", data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Version": "2021-07-28",
                     "Content-Type": "application/json", "Accept": "application/json"})
        for attempt in range(self.retries):
            try:
                with self.opener(req, timeout=15) as r:
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code in RETRY_STATUS and attempt < self.retries - 1:
                    self.sleep(2 ** attempt)  # exponential backoff: 1s, 2s
                    continue
                raise GHLError(f"GHL returned {e.code}") from e
            except urllib.error.URLError as e:
                if attempt < self.retries - 1:
                    self.sleep(2 ** attempt)
                    continue
                raise GHLError(f"network error: {e.reason}") from e
