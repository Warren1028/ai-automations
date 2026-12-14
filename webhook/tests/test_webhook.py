import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import process, sign  # noqa: E402
from ghl import GHLClient, GHLError  # noqa: E402
from scoring import normalize, score  # noqa: E402

SECRET = "s3cret"


def post(payload, ghl, secret=SECRET, signature=None):
    raw = json.dumps(payload).encode()
    return process(raw, sign(secret, raw) if signature is None else signature, SECRET, ghl)


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass


def http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))


class ScoringTests(unittest.TestCase):
    def test_normalize_splits_full_name_and_cleans_phone(self):
        lead = normalize({"name": "Ana Reyes", "email": " ANA@Acme.com ", "phone": "+63 (960) 616-8153"})
        self.assertEqual((lead["firstName"], lead["lastName"]), ("Ana", "Reyes"))
        self.assertEqual(lead["email"], "ana@acme.com")
        self.assertEqual(lead["phone"], "+639606168153")

    def test_invalid_email_rejected(self):
        with self.assertRaises(ValueError):
            normalize({"email": "nope"})

    def test_hot_vs_cold(self):
        hot = normalize({"name": "A B", "email": "a@acme.com", "phone": "123", "company": "Acme", "budget": "$10,000",
                         "message": "we need a full automation of intake and CRM follow up this quarter"})
        cold = normalize({"email": "a@gmail.com"})
        self.assertEqual(score(hot), 100)
        self.assertEqual(score(cold), 0)


class WebhookTests(unittest.TestCase):
    def dry(self):
        return GHLClient("t", "loc", dry_run=True)

    def test_bad_signature_is_401(self):
        self.assertEqual(post({"email": "a@b.com"}, self.dry(), signature="deadbeef")[0], 401)

    def test_missing_signature_is_401(self):
        raw = b"{}"
        self.assertEqual(process(raw, "", SECRET, self.dry())[0], 401)

    def test_invalid_payload_is_422(self):
        self.assertEqual(post({"email": "bad"}, self.dry())[0], 422)

    def test_dry_run_success_returns_score_and_payload(self):
        status, body = post({"name": "Ana Reyes", "email": "ana@acme.com", "phone": "1", "budget": 6000}, self.dry())
        self.assertEqual(status, 200)
        self.assertEqual(body["crm"]["would_send"]["email"], "ana@acme.com")
        self.assertIn("tags", body)


class GHLRetryTests(unittest.TestCase):
    LEAD = {"firstName": "A", "lastName": "B", "email": "a@b.com", "phone": "", "company": "", "source": "x"}

    def test_retries_on_503_then_succeeds(self):
        calls, sleeps = [], []

        def opener(req, timeout):
            calls.append(req)
            if len(calls) < 3:
                raise http_error(503)
            return Resp(b'{"contact": {"id": "c1"}}')

        out = GHLClient("tok", "loc", opener=opener, sleep=sleeps.append).upsert_contact(self.LEAD, ["lead:warm"], 50)
        self.assertEqual(out["contact"]["id"], "c1")
        self.assertEqual(sleeps, [1, 2])
        self.assertEqual(calls[0].get_header("Authorization"), "Bearer tok")
        self.assertEqual(calls[0].get_header("Version"), "2021-07-28")

    def test_no_retry_on_400(self):
        calls = []

        def opener(req, timeout):
            calls.append(1)
            raise http_error(400)

        with self.assertRaises(GHLError):
            GHLClient("t", "l", opener=opener, sleep=lambda s: None).upsert_contact(self.LEAD, [], 0)
        self.assertEqual(len(calls), 1)

    def test_crm_outage_returns_502(self):
        def opener(req, timeout):
            raise http_error(500)

        ghl = GHLClient("t", "l", opener=opener, sleep=lambda s: None)
        status, _ = post({"email": "a@acme.com"}, ghl)
        self.assertEqual(status, 502)


if __name__ == "__main__":
    unittest.main()
