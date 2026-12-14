# AI Automation Demos

Small, working reference projects by Warren Ocampo showing patterns I use in client automation work: Claude API agents with tool use, memory and retrieval, and CRM integration over REST and webhooks.

These are standalone demos with sample data. They are not client code. Client work is described at [portfolio.wkointelligence.com](https://portfolio.wkointelligence.com).

## 1. `agent/` Claude support agent (tool use, memory, RAG)

A support assistant built on the Claude API. It decides when to call tools, loops until it has an answer, and cites its source.

- **Tool use:** `search_docs`, `save_note`, `recall_notes`, with a bounded loop and tool errors passed back to the model instead of crashing.
- **Memory:** durable facts about the user are stored in a JSON file and survive between runs.
- **RAG:** documents are chunked and ranked with TF-IDF (standard library only). Swap `Index.search` for pgvector, Pinecone or Qdrant without touching the agent.
- **Testable:** the Anthropic client is injected, so the tests run offline with a scripted fake client.

```bash
cd agent
pip install anthropic
export ANTHROPIC_API_KEY=...
python agent.py "How long do refunds take?"
python -m unittest discover -s tests -v
```

## 2. `webhook/` Lead webhook to GoHighLevel

Receives a lead from any form or ad platform, cleans it, scores it and upserts the contact into GoHighLevel (LeadConnector API v2).

- **Signed webhooks:** HMAC-SHA256 check on every request, constant-time compare.
- **Normalise and score:** accepts common field names, validates email, scores 0 to 100, tags hot, warm or cold.
- **Reliable CRM calls:** retries 429 and 5xx with exponential backoff, no retry on 4xx, `502` plus an alert hook when the CRM is down.
- **Dry-run mode:** shows exactly what would be sent without touching the CRM.
- Standard library only.

```bash
cd webhook
WEBHOOK_SECRET=s3cret DRY_RUN=1 python app.py

# in another terminal
BODY='{"name":"Ana Reyes","email":"ana@acme.com","phone":"+63 960 616 8153","company":"Acme","budget":"6000"}'
SIG=$(python -c "import hmac,hashlib,sys;print(hmac.new(b's3cret',sys.argv[1].encode(),hashlib.sha256).hexdigest())" "$BODY")
curl -X POST localhost:8080/lead -H "X-Signature: $SIG" -d "$BODY"

python -m unittest discover -s tests -v
```

Go live with `DRY_RUN=0 GHL_TOKEN=... GHL_LOCATION_ID=...`.

## 3. `n8n/` The same lead flow as importable n8n workflows

- `lead-webhook-to-ghl.json`: Webhook (POST `/lead`) -> token check -> normalise and score -> validate -> GoHighLevel upsert with 3 retries -> JSON response (200, 401 or 422).
- `error-alert-email.json`: Error Trigger -> email with the workflow name, failing node and error message. Set it as the error workflow in the main workflow's settings.

- `ai-sdr.json`: **AI SDR** in one workflow with two lanes (n8n keeps stored data per workflow, so both lanes share one).
  - *Lane A, inbound emails:* **Gmail Trigger** (checks the inbox every minute, one item per new email) or webhook `POST /sdr-inbound` (one email, an array, or `{"emails":[...]}`) for website-form leads -> loops once per email -> upsert in GoHighLevel -> record it (first time or returning?) -> Claude drafts the reply -> send (as a threaded Gmail reply for Gmail emails, through GHL for webhook leads) -> record again once it is sent.
  - *Lane B, follow-ups:* runs hourly. No reply for 3 days, then 7, then 15, then every 28 days. Set the gaps in `followUpDays`. `maxFollowUps` defaults to 12 (0 = never stop). An inbound email resets the ladder.
  - *CRM automations:* note on every send, a tag by intent, an opportunity for interested leads, a task for a human on meeting requests, an unsubscribe tag, and a note when a send fails.
  - *Booking:* before drafting, the workflow looks up open times in the GHL calendar (`bookingProvider` = `ghl`) or Google Calendar (`google`: working hours minus busy times) and gives Claude up to 3. Claude offers them. When the lead picks one, the workflow creates the appointment (GHL appointment, or a Google Calendar event with the lead as attendee), confirms by email, tags `sdr:booked`, creates a task for a human and stops the follow-ups. Times Claude makes up are discarded, and if the calendar lookup fails it offers the booking link instead of guessing. Set `ghlCalendarId`, `timezone`, `tzOffset`, `workStart`, `workEnd` and `slotMinutes` in Config. Google needs a Google Calendar OAuth credential on the two Google nodes.
  - Guardrails: never answers its own address, noreply or mailer-daemon senders, newsletters or auto-replies; replies only after the CRM upsert succeeds, bad AI output is never sent, "stop" or "unsubscribe" ends all contact, every email carries a stop line, and `maxPerRun` caps follow-ups per hour.
  - Lead records live in n8n workflow static data, which only saves in **active** (production) runs. For real volume, move them to Airtable or Postgres. Logic test: `node tests/sdr-logic.test.js`.

Connect your Gmail account (OAuth) to the **Gmail Trigger** and **Reply via Gmail** nodes, and set `sdrMailbox` in Config to the inbox's address. Use a dedicated inbox or label, not a personal one.

Import with Workflows -> Import from File. Then open the **Config** node and set the shared token, GHL token and GHL location ID (the SDR also needs the Anthropic key, sender details and GHL pipeline and stage IDs), and attach your email credentials to the **Send email** node. Send the shared token in an `x-webhook-token` header.

## Stack

Python 3.10+, Claude API, GoHighLevel API v2, REST, webhooks, HMAC. The same patterns are what I wire together in n8n, Make and Zapier for clients.

## Contact

Warren Ocampo | warrren10.ocampo@gmail.com | [wkointelligence.com](https://wkointelligence.com)
