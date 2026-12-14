import json

def node(id, name, type, tv, pos, params, **kw):
    n = {"id": id, "name": name, "type": type, "typeVersion": tv, "position": pos, "parameters": params}
    n.update(kw)
    return n

def cond_bool(expr, cid):
    return {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict"},
            "conditions": [{"id": cid, "leftValue": expr, "rightValue": "", "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
            "combinator": "and"}, "options": {}}

def IF(id, name, pos, expr):
    return node(id, name, "n8n-nodes-base.if", 2.2, pos, cond_bool(expr, "c" + id))

CFG = "$('Config').first().json"
GHL_AUTH = {"name": "Authorization", "value": "=Bearer {{ " + CFG + ".ghlToken }}"}

def ghl(id, name, pos, method, url, body, version="2021-07-28", **kw):
    p = {"method": method, "url": url, "sendHeaders": True,
         "headerParameters": {"parameters": [GHL_AUTH, {"name": "Version", "value": version}, {"name": "Accept", "value": "application/json"}]},
         "sendBody": True, "specifyBody": "json", "jsonBody": "={{ JSON.stringify(" + body + ") }}", "options": {}}
    n = node(id, name, "n8n-nodes-base.httpRequest", 4.2, pos, p)
    n.update({"retryOnFail": True, "maxTries": 3, "waitBetweenTries": 1000})
    n.update(kw)
    return n

def sticky(id, pos, w, h, text, color=4):
    return node(id, "Note " + id, "n8n-nodes-base.stickyNote", 1, pos, {"content": text, "height": h, "width": w, "color": color})

# ---------- Code ----------
SPLIT = r"""// Two sources feed this node:
//  - Gmail Trigger: one item per new email (the loop is automatic)
//  - Webhook: ONE email, an array of emails, or {emails:[...]}
// Output: one clean item per email, so every node after this runs once per email.
const cfg = $('Config').first().json;
const own = String(cfg.sdrMailbox || '').trim().toLowerCase();
const isBot = (addr, h) =>
  /(^|[.\-_])(no-?reply|do-?not-?reply|mailer-daemon|postmaster|bounce)/i.test(addr) ||
  (h['auto-submitted'] && h['auto-submitted'] !== 'no') ||
  /^(bulk|list|junk)$/i.test(h['precedence'] || '') ||
  !!h['list-unsubscribe'];
const out = [];
for (const item of $input.all()) {
  const j = item.json;
  if (j.threadId && j.from) {                                   // ---- Gmail email
    const f = (j.from.value || [])[0] || {};
    const email = String(f.address || '').trim().toLowerCase();
    const h = {}; Object.entries(j.headers || {}).forEach(([k, v]) => h[k.toLowerCase()] = v);
    if (!email || email === own || isBot(email, h)) continue;   // never answer ourselves, bots or newsletters
    const name = String(f.name || '').trim();
    out.push({ json: { source: 'gmail', gmailMessageId: j.id, email, name,
      firstName: name.split(' ')[0] || '', lastName: name.split(' ').slice(1).join(' '),
      subject: String(j.subject || '').trim(), message: String(j.text || j.snippet || '').trim().slice(0, 4000) } });
    continue;
  }
  const headers = j.headers || {};                              // ---- Webhook
  if (headers['x-webhook-token'] !== cfg.webhookToken) continue;
  const raw = j.body;
  const list = Array.isArray(raw) ? raw : Array.isArray(raw && raw.emails) ? raw.emails : [raw];
  for (const e of list) {
    if (!e) continue;
    const email = String(e.email || e.from || '').trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || email === own) continue;
    const name = String(e.name || e.full_name || '').trim();
    out.push({ json: { source: 'webhook', gmailMessageId: '', email, name,
      firstName: e.first_name || name.split(' ')[0] || '',
      lastName: e.last_name || name.split(' ').slice(1).join(' '),
      subject: String(e.subject || '').trim(), message: String(e.body || e.message || e.text || '').trim().slice(0, 4000) } });
  }
}
return out;"""

SYSTEM_JS = r"""const system = `You are ${cfg.senderName}, a sales development rep at ${cfg.companyName}. ${cfg.productPitch}
Write short, warm emails under 120 words. Never invent prices, features, customers or promises.
If you cannot answer from the pitch above, say a teammate will follow up. Offer this booking link when the person shows interest: ${cfg.bookingLink}
Reply with ONLY a JSON object: {"subject": string, "body": string (simple HTML using <p> tags), "intent": one of "interested","question","meeting_request","not_interested","other"}.`;"""

RECORD_INBOUND = r"""// Record every inbound email in the lead store and decide: first time or returning?
const cfg = $('Config').first().json;
const originals = $('Split and clean').all();
const sd = $getWorkflowStaticData('global');
sd.leads = sd.leads || {};
const now = Date.now();
const out = [];
$input.all().forEach((it, i) => {
  const up = it.json;
  const o = originals[i].json;
  if (!up.contact || !up.contact.id) return;            // CRM upsert failed for this one: skip it, keep the batch going
  const prev = sd.leads[o.email];
  const firstTime = !prev;
  const unsubscribed = /\b(unsubscribe|stop (emailing|contacting)|remove me|do not contact)\b/i.test(o.subject + ' ' + o.message);
  sd.leads[o.email] = {
    contactId: up.contact.id, name: o.name, firstSeen: prev ? prev.firstSeen : now,
    lastInboundAt: now, lastInboundSnippet: o.message.slice(0, 1500), gmailMessageId: o.gmailMessageId || '', offeredSlots: prev ? (prev.offeredSlots || []) : [],
    lastOutboundAt: prev ? prev.lastOutboundAt : null, lastOutboundSnippet: prev ? prev.lastOutboundSnippet : '',
    followUpsSent: 0,                                    // they wrote to us, so the follow-up ladder restarts
    pendingReply: !unsubscribed,
    status: unsubscribed ? 'unsubscribed' : 'awaiting_reply',
  };
  """ + SYSTEM_JS + r"""
  const prompt = `${firstTime ? 'FIRST-TIME contact: introduce yourself in one line, then answer them.' : 'RETURNING contact: continue the conversation, do not re-introduce yourself.'}
Contact name: ${o.name || 'unknown'}
Their subject: ${o.subject}
Their message:
${o.message}

Our previous message to them (may be empty):
${sd.leads[o.email].lastOutboundSnippet}`;
  out.push({ json: { kind: 'reply', email: o.email, name: o.name, contactId: up.contact.id, firstTime, unsubscribed, subject: o.subject, gmailMessageId: o.gmailMessageId || '', prevOffered: sd.leads[o.email].offeredSlots, system, prompt } });
});
return out;"""

FIND_DUE = r"""// Runs every hour. Finds leads who have not replied for long enough and queues one follow-up each.
const cfg = $('Config').first().json;
const days = String(cfg.followUpDays).split(',').map(s => Number(s.trim())).filter(Boolean);  // 3,7,15,28 -> then 28 forever
const maxFollowUps = Number(cfg.maxFollowUps) || 0;      // 0 = unlimited
const maxPerRun = Number(cfg.maxPerRun) || 50;
const sd = $getWorkflowStaticData('global');
sd.leads = sd.leads || {};
const now = Date.now();
const due = [];
for (const [email, l] of Object.entries(sd.leads)) {
  if (l.status !== 'awaiting_reply' || l.pendingReply || !l.lastOutboundAt) continue;
  if (maxFollowUps && l.followUpsSent >= maxFollowUps) { l.status = 'done'; continue; }
  const wait = days[Math.min(l.followUpsSent, days.length - 1)];
  if (now - l.lastOutboundAt >= wait * 86400000) due.push([email, l, wait]);
}
due.sort((a, b) => a[1].lastOutboundAt - b[1].lastOutboundAt);
return due.slice(0, maxPerRun).map(([email, l, wait]) => {
  const n = l.followUpsSent + 1;
  """ + SYSTEM_JS + r"""
  const prompt = `Write follow-up #${n}. They have not replied for ${wait} days since our last email.
Be brief. Add one new angle or a light question. No guilt-tripping. Use intent "other".
Contact name: ${l.name || 'unknown'}
Our last message to them:
${l.lastOutboundSnippet}
Their last message to us:
${l.lastInboundSnippet}`;
  return { json: { kind: 'followup', email, name: l.name, contactId: l.contactId, followUpNumber: n, subject: '', gmailMessageId: l.gmailMessageId || '', prevOffered: l.offeredSlots || [], system, prompt } };
});"""

PARSE = r"""// Turn Claude's answer into a sendable email. If it is not valid JSON, do NOT send anything.
const q = $('Queue for AI draft').item.json;
const text = (($json.content || [])[0] || {}).text || '';
let d = null;
try { d = JSON.parse(text.replace(/^```(json)?|```$/gm, '').trim()); } catch (e) {}
if (!d || !d.subject || !d.body) return { json: { ...q, ok: false, reason: 'AI output was not valid JSON' } };
const offeredNow = q.slots || [], before = q.prevOffered || [];
const offeredSlots = (Array.isArray(d.offered_slots) ? d.offered_slots : []).filter(x => offeredNow.includes(x));   // never trust invented times
const bookSlot = q.kind === 'reply' && before.concat(offeredNow).includes(d.book_slot) ? d.book_slot : null;
const intents = ['interested', 'question', 'meeting_request', 'not_interested', 'other'];
const footer = '<p style="font-size:12px;color:#777">Reply "stop" and I will not email you again.</p>';
const subject = q.kind === 'followup' ? d.subject : (/^re:/i.test(q.subject) ? q.subject : 'Re: ' + (q.subject || d.subject));
return { json: { ...q, ok: true, subject, html: d.body + footer, offeredSlots, bookSlot, intent: intents.includes(d.intent) ? d.intent : 'other' } };"""

RECORD_SENT = r"""// Only reached when GHL confirmed the email was sent.
const p = $('Parse draft').item.json;
const sd = $getWorkflowStaticData('global');
const l = sd.leads[p.email];
const plain = p.html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 1500);
l.lastOutboundAt = Date.now();
l.lastOutboundSnippet = plain;
l.pendingReply = false;
if (p.kind === 'followup') l.followUpsSent += 1;
else l.status = p.intent === 'not_interested' ? 'done' : 'awaiting_reply';
l.offeredSlots = p.offeredSlots || [];
if (p.bookSlot) { l.status = 'booked'; l.bookedSlot = p.bookSlot; l.offeredSlots = []; }   // booked leads leave the follow-up ladder
return { json: { ...p, status: l.status, followUpsSent: l.followUpsSent } };"""

BUILD = r"""// Find open times (GHL calendar or Google Calendar) and add them to the AI prompt.
const cfg = $('Config').first().json;
const q = $('Queue for AI draft').item.json;
const N = Number(cfg.slotsToOffer) || 3, mins = Number(cfg.slotMinutes) || 30, ahead = Number(cfg.daysAhead) || 7;
const minStart = Date.now() + 2 * 3600000;               // nothing in the next 2 hours
let all = [];
try {
  if (cfg.bookingProvider === 'ghl') {
    for (const v of Object.values($json || {})) if (v && Array.isArray(v.slots)) all.push(...v.slots);
  } else if ($json.calendars) {                          // Google: if the busy-times call failed we offer nothing
    const m = /^([+-])(\d\d):(\d\d)$/.exec(cfg.tzOffset || '+00:00');
    const off = (m[1] === '-' ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3]));
    const busy = ((($json.calendars[cfg.googleCalendarId] || {}).busy) || []).map(b => [Date.parse(b.start), Date.parse(b.end)]);
    const pad = n => String(n).padStart(2, '0');
    const local = new Date(Date.now() + off * 60000);
    for (let d = 0; d <= ahead; d++) {
      const day = new Date(Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate() + d));
      if ([0, 6].includes(day.getUTCDay())) continue;    // weekdays only
      for (let t = Number(cfg.workStart) * 60; t + mins <= Number(cfg.workEnd) * 60; t += mins) {
        const iso = `${day.getUTCFullYear()}-${pad(day.getUTCMonth() + 1)}-${pad(day.getUTCDate())}T${pad(Math.floor(t / 60))}:${pad(t % 60)}:00${cfg.tzOffset}`;
        const st = Date.parse(iso), en = st + mins * 60000;
        if (st < minStart || busy.some(([bs, be]) => st < be && en > bs)) continue;
        all.push(iso);
      }
    }
  }
} catch (e) { all = []; }
const byDay = {};
all.filter(x => Date.parse(x) >= minStart).forEach(x => (byDay[x.slice(0, 10)] = byDay[x.slice(0, 10)] || []).push(x));
const slots = Object.keys(byDay).sort().slice(0, N).map(d => byDay[d][Math.floor(byDay[d].length / 2)]);   // one mid-day slot per day
const extra = `
Also include "offered_slots" (array: the times you offered in this email, copied EXACTLY from the available list below, or []) and "book_slot" (the exact time from the previously offered list that the person accepted, or null). Only offer times from the available list. Write times readably and say the timezone is ${cfg.timezone}.`;
const prompt = q.prompt + `

Available times (ISO): ${JSON.stringify(slots)}
Times we previously offered (ISO): ${JSON.stringify(q.prevOffered || [])}
If there are no available times, give the booking link instead.`;
return { json: { ...q, slots, system: q.system + extra, prompt } };"""

BACK = r"""return { json: $('Parse draft').item.json };"""

MARK_FAILED = r"""const p = $('Parse draft').item.json;
const sd = $getWorkflowStaticData('global');
if (sd.leads && sd.leads[p.email]) { sd.leads[p.email].pendingReply = false; sd.leads[p.email].status = 'send_failed'; }
return { json: p };"""

C = lambda: None
nodes = [
 node("1", "Inbound email webhook", "n8n-nodes-base.webhook", 2, [0, 0], {"httpMethod": "POST", "path": "sdr-inbound", "options": {}}, webhookId="ai-sdr-inbound"),
 node("26", "Gmail Trigger", "n8n-nodes-base.gmailTrigger", 1.2, [0, 180], {"pollTimes": {"item": [{"mode": "everyMinute"}]}, "simple": False, "filters": {"labelIds": ["INBOX"], "readStatus": "unread"}, "options": {}}),
 node("2", "Every hour", "n8n-nodes-base.scheduleTrigger", 1.2, [0, 700], {"rule": {"interval": [{"field": "hours", "hoursInterval": 1}]}}),
 node("3", "Config", "n8n-nodes-base.set", 3.4, [300, 350], {"assignments": {"assignments": [
    {"id": "k1", "name": "webhookToken", "value": "CHANGE_ME_SHARED_SECRET", "type": "string"},
    {"id": "k2", "name": "ghlToken", "value": "PASTE_GHL_PRIVATE_INTEGRATION_TOKEN", "type": "string"},
    {"id": "k3", "name": "ghlLocationId", "value": "PASTE_GHL_LOCATION_ID", "type": "string"},
    {"id": "k4", "name": "anthropicKey", "value": "PASTE_ANTHROPIC_API_KEY", "type": "string"},
    {"id": "k5", "name": "model", "value": "claude-sonnet-5-5", "type": "string"},
    {"id": "k6", "name": "senderName", "value": "Alex", "type": "string"},
    {"id": "k7", "name": "companyName", "value": "Your Company", "type": "string"},
    {"id": "k8", "name": "productPitch", "value": "We build AI automations that answer leads in minutes and book meetings automatically.", "type": "string"},
    {"id": "k9", "name": "bookingLink", "value": "https://example.com/book", "type": "string"},
    {"id": "k10", "name": "fromEmail", "value": "alex@example.com", "type": "string"},
    {"id": "k11", "name": "followUpDays", "value": "3,7,15,28", "type": "string"},
    {"id": "k12", "name": "maxFollowUps", "value": "12", "type": "string"},
    {"id": "k13", "name": "maxPerRun", "value": "50", "type": "string"},
    {"id": "k14", "name": "pipelineId", "value": "PASTE_GHL_PIPELINE_ID", "type": "string"},
    {"id": "k15", "name": "pipelineStageId", "value": "PASTE_GHL_STAGE_ID", "type": "string"},
    {"id": "k16", "name": "sdrMailbox", "value": "sdr@yourcompany.com", "type": "string"},
    {"id": "k17", "name": "bookingProvider", "value": "ghl", "type": "string"},
    {"id": "k18", "name": "ghlCalendarId", "value": "PASTE_GHL_CALENDAR_ID", "type": "string"},
    {"id": "k19", "name": "googleCalendarId", "value": "primary", "type": "string"},
    {"id": "k20", "name": "timezone", "value": "Asia/Manila", "type": "string"},
    {"id": "k21", "name": "tzOffset", "value": "+08:00", "type": "string"},
    {"id": "k22", "name": "workStart", "value": "9", "type": "string"},
    {"id": "k23", "name": "workEnd", "value": "17", "type": "string"},
    {"id": "k24", "name": "slotMinutes", "value": "30", "type": "string"},
    {"id": "k25", "name": "slotsToOffer", "value": "3", "type": "string"},
    {"id": "k26", "name": "daysAhead", "value": "7", "type": "string"}]},
    "includeOtherFields": True, "options": {}}),
 IF("4", "Scheduled run?", [540, 350], "={{ $json.timestamp !== undefined }}"),
 node("5", "Split and clean", "n8n-nodes-base.code", 2, [780, 150], {"jsCode": SPLIT}),
 ghl("6", "Upsert contact in GHL", [1000, 150], "POST", "https://services.leadconnectorhq.com/contacts/upsert",
     "{ locationId: " + CFG + ".ghlLocationId, firstName: $json.firstName, lastName: $json.lastName, email: $json.email, source: 'AI SDR inbound email', tags: ['sdr:active'] }",
     onError="continueRegularOutput"),
 node("7", "Record inbound", "n8n-nodes-base.code", 2, [1220, 150], {"jsCode": RECORD_INBOUND}),
 IF("8", "Unsubscribed?", [1440, 150], "={{ $json.unsubscribed }}"),
 ghl("9", "Tag unsubscribed", [1660, 50], "POST", "https://services.leadconnectorhq.com/contacts/' + $json.contactId + '/tags".replace("'", "") if False else "https://services.leadconnectorhq.com/contacts/{{ $json.contactId }}/tags",
     "{ tags: ['sdr:unsubscribed'] }"),
 node("10", "Queue for AI draft", "n8n-nodes-base.noOp", 1, [1900, 350], {}),
 node("11", "Find due follow-ups", "n8n-nodes-base.code", 2, [780, 700], {"jsCode": FIND_DUE}),
 node("12", "AI draft (Claude)", "n8n-nodes-base.httpRequest", 4.2, [2560, 350], {
    "method": "POST", "url": "https://api.anthropic.com/v1/messages", "sendHeaders": True,
    "headerParameters": {"parameters": [{"name": "x-api-key", "value": "={{ " + CFG + ".anthropicKey }}"},
        {"name": "anthropic-version", "value": "2023-06-01"}, {"name": "content-type", "value": "application/json"}]},
    "sendBody": True, "specifyBody": "json",
    "jsonBody": "={{ JSON.stringify({ model: " + CFG + ".model, max_tokens: 800, system: $json.system, messages: [{ role: 'user', content: $json.prompt }] }) }}",
    "options": {}}, retryOnFail=True, maxTries=3, waitBetweenTries=2000),
 node("13", "Parse draft", "n8n-nodes-base.code", 2, [2780, 350], {"jsCode": PARSE, "mode": "runOnceForEachItem"}),
 IF("14", "Draft ok?", [3000, 350], "={{ $json.ok }}"),
 IF("29", "Is GHL calendar?", [1900, 520], "={{ $('Config').first().json.bookingProvider === 'ghl' }}"),
 node("30", "GHL free slots", "n8n-nodes-base.httpRequest", 4.2, [2120, 460], {
    "method": "GET", "url": "=https://services.leadconnectorhq.com/calendars/{{ " + CFG + ".ghlCalendarId }}/free-slots?startDate={{ Date.now() }}&endDate={{ Date.now() + Number(" + CFG + ".daysAhead) * 86400000 }}&timezone={{ encodeURIComponent(" + CFG + ".timezone) }}",
    "sendHeaders": True, "headerParameters": {"parameters": [GHL_AUTH, {"name": "Version", "value": "2021-04-15"}, {"name": "Accept", "value": "application/json"}]}, "options": {}},
    retryOnFail=True, maxTries=2, waitBetweenTries=1000, onError="continueRegularOutput"),
 node("31", "Google busy times", "n8n-nodes-base.httpRequest", 4.2, [2120, 600], {
    "method": "POST", "url": "https://www.googleapis.com/calendar/v3/freeBusy", "authentication": "predefinedCredentialType", "nodeCredentialType": "googleCalendarOAuth2Api",
    "sendBody": True, "specifyBody": "json",
    "jsonBody": "={{ JSON.stringify({ timeMin: new Date().toISOString(), timeMax: new Date(Date.now() + (Number(" + CFG + ".daysAhead) + 1) * 86400000).toISOString(), items: [{ id: " + CFG + ".googleCalendarId }] }) }}", "options": {}},
    retryOnFail=True, maxTries=2, waitBetweenTries=1000, onError="continueRegularOutput"),
 node("32", "Build slot offers", "n8n-nodes-base.code", 2, [2340, 520], {"jsCode": BUILD, "mode": "runOnceForEachItem"}),
 IF("33", "Book slot?", [3220, 420], "={{ !!$json.bookSlot }}"),
 IF("34", "Booking in GHL?", [3440, 520], "={{ $('Config').first().json.bookingProvider === 'ghl' }}"),
 ghl("35", "Create GHL appointment", [3660, 480], "POST", "https://services.leadconnectorhq.com/calendars/events/appointments",
     "{ calendarId: " + CFG + ".ghlCalendarId, locationId: " + CFG + ".ghlLocationId, contactId: $json.contactId, startTime: $json.bookSlot, endTime: new Date(new Date($json.bookSlot).getTime() + Number(" + CFG + ".slotMinutes) * 60000).toISOString(), title: 'Intro call: ' + ($json.name || $json.email), appointmentStatus: 'confirmed', ignoreDateRange: false, toNotify: true }",
     version="2021-04-15", onError="continueErrorOutput"),
 node("36", "Create Google event", "n8n-nodes-base.httpRequest", 4.2, [3660, 640], {
    "method": "POST", "url": "=https://www.googleapis.com/calendar/v3/calendars/{{ encodeURIComponent(" + CFG + ".googleCalendarId) }}/events?sendUpdates=all", "authentication": "predefinedCredentialType", "nodeCredentialType": "googleCalendarOAuth2Api",
    "sendBody": True, "specifyBody": "json",
    "jsonBody": "={{ JSON.stringify({ summary: 'Intro call: ' + ($json.name || $json.email), description: 'Booked by the AI SDR.', start: { dateTime: $json.bookSlot }, end: { dateTime: new Date(new Date($json.bookSlot).getTime() + Number(" + CFG + ".slotMinutes) * 60000).toISOString() }, attendees: [{ email: $json.email }] }) }}", "options": {}},
    retryOnFail=True, maxTries=2, waitBetweenTries=1000, onError="continueErrorOutput"),
 node("37", "Back to draft", "n8n-nodes-base.code", 2, [3880, 560], {"jsCode": BACK, "mode": "runOnceForEachItem"}),
 IF("27", "Via Gmail?", [4100, 380], "={{ !!$json.gmailMessageId }}"),
 node("28", "Reply via Gmail", "n8n-nodes-base.gmail", 2.1, [4320, 420], {"resource": "message", "operation": "reply", "messageId": "={{ $json.gmailMessageId }}", "emailType": "html", "message": "={{ $json.html }}", "options": {}}, onError="continueErrorOutput"),
 ghl("15", "Send email via GHL", [4320, 250], "POST", "https://services.leadconnectorhq.com/conversations/messages",
     "{ type: 'Email', contactId: $json.contactId, subject: $json.subject, html: $json.html, emailFrom: " + CFG + ".fromEmail }",
     version="2021-04-15", onError="continueErrorOutput"),
 node("16", "Record sent", "n8n-nodes-base.code", 2, [4540, 300], {"jsCode": RECORD_SENT, "mode": "runOnceForEachItem"}),
 ghl("17", "Log note in GHL", [4760, 300], "POST", "https://services.leadconnectorhq.com/contacts/{{ $json.contactId }}/notes",
     "{ body: 'AI SDR ' + ($json.kind === 'followup' ? 'follow-up #' + $json.followUpNumber : 'reply (' + $json.intent + ')') + ' sent.\\nSubject: ' + $json.subject + ($json.bookSlot ? '\\nBOOKED: ' + $json.bookSlot : '') }"),
 IF("18", "Reply to a lead?", [4980, 300], "={{ $('Record sent').item.json.kind === 'reply' }}"),
 ghl("19", "Tag by intent", [5200, 250], "POST", "https://services.leadconnectorhq.com/contacts/{{ $('Record sent').item.json.contactId }}/tags",
     "{ tags: ['sdr:' + $('Record sent').item.json.intent.replace('_', '-')].concat($('Record sent').item.json.bookSlot ? ['sdr:booked'] : []) }"),
 IF("20", "Hot lead?", [5420, 250], "={{ ['interested', 'meeting_request'].includes($('Record sent').item.json.intent) || !!$('Record sent').item.json.bookSlot }}"),
 ghl("21", "Create opportunity", [5640, 200], "POST", "https://services.leadconnectorhq.com/opportunities/",
     "{ pipelineId: " + CFG + ".pipelineId, locationId: " + CFG + ".ghlLocationId, name: 'AI SDR: ' + ($('Record sent').item.json.name || $('Record sent').item.json.email), pipelineStageId: " + CFG + ".pipelineStageId, status: 'open', contactId: $('Record sent').item.json.contactId }"),
 IF("22", "Meeting requested?", [5860, 200], "={{ $('Record sent').item.json.intent === 'meeting_request' || !!$('Record sent').item.json.bookSlot }}"),
 ghl("23", "Create task for human", [6080, 150], "POST", "https://services.leadconnectorhq.com/contacts/{{ $('Record sent').item.json.contactId }}/tasks",
     "{ title: ($('Record sent').item.json.bookSlot ? 'Meeting booked with ' : 'Confirm meeting with ') + ($('Record sent').item.json.name || $('Record sent').item.json.email), body: $('Record sent').item.json.bookSlot ? 'Booked by the AI SDR for ' + $('Record sent').item.json.bookSlot + '. Prepare for the call.' : 'The AI SDR offered the booking link. Check the calendar and follow up personally.', dueDate: new Date(Date.now() + 86400000).toISOString(), completed: false }"),
 node("24", "Mark send failed", "n8n-nodes-base.code", 2, [4320, 800], {"jsCode": MARK_FAILED, "mode": "runOnceForEachItem"}),
 ghl("25", "Note send failed", [4540, 800], "POST", "https://services.leadconnectorhq.com/contacts/{{ $('Parse draft').item.json.contactId }}/notes",
     "{ body: 'AI SDR could not send or book. Reason: ' + ($('Parse draft').item.json.reason || 'send or booking error') + '. Needs a human.' }"),
 sticky("s1", [-40, -120], 1500, 520, "## Lane A: inbound email loop\nGmail Trigger (or webhook) -> one item per email -> upsert in GHL -> record (first time?) -> Claude drafts -> send -> record again", 4),
 sticky("s2", [-40, 560], 1500, 360, "## Lane B: follow-ups (runs hourly)\nNo reply for 3, then 7, then 15, then every 28 days. Any inbound email resets the ladder.", 5),
 sticky("s3", [1880, 100], 4400, 800, "## Shared: draft, send, record, CRM automations\nBoth lanes meet at 'Queue for AI draft'. Hot leads get an opportunity; meeting requests also get a task for a human.", 6),
]
# fix node 9 url (expression in URL)
for n in nodes:
    if n["id"] == "9":
        n["parameters"]["url"] = "=https://services.leadconnectorhq.com/contacts/{{ $json.contactId }}/tags"
# expression URLs need leading '='
for n in nodes:
    u = n["parameters"].get("url", "")
    if "{{" in u and not u.startswith("="):
        n["parameters"]["url"] = "=" + u

def main(*outs):
    return {"main": [[{"node": t, "type": "main", "index": 0} for t in o] for o in outs]}

conn = {
 "Inbound email webhook": main(["Config"]),
 "Gmail Trigger": main(["Config"]),
 "Every hour": main(["Config"]),
 "Config": main(["Scheduled run?"]),
 "Scheduled run?": main(["Find due follow-ups"], ["Split and clean"]),
 "Split and clean": main(["Upsert contact in GHL"]),
 "Upsert contact in GHL": main(["Record inbound"]),
 "Record inbound": main(["Unsubscribed?"]),
 "Unsubscribed?": main(["Tag unsubscribed"], ["Queue for AI draft"]),
 "Find due follow-ups": main(["Queue for AI draft"]),
 "Queue for AI draft": main(["Is GHL calendar?"]),
 "Is GHL calendar?": main(["GHL free slots"], ["Google busy times"]),
 "GHL free slots": main(["Build slot offers"]),
 "Google busy times": main(["Build slot offers"]),
 "Build slot offers": main(["AI draft (Claude)"]),
 "AI draft (Claude)": main(["Parse draft"]),
 "Parse draft": main(["Draft ok?"]),
 "Draft ok?": main(["Book slot?"], ["Mark send failed"]),
 "Book slot?": main(["Booking in GHL?"], ["Via Gmail?"]),
 "Booking in GHL?": main(["Create GHL appointment"], ["Create Google event"]),
 "Create GHL appointment": main(["Back to draft"], ["Mark send failed"]),
 "Create Google event": main(["Back to draft"], ["Mark send failed"]),
 "Back to draft": main(["Via Gmail?"]),
 "Via Gmail?": main(["Reply via Gmail"], ["Send email via GHL"]),
 "Reply via Gmail": main(["Record sent"], ["Mark send failed"]),
 "Send email via GHL": main(["Record sent"], ["Mark send failed"]),
 "Record sent": main(["Log note in GHL"]),
 "Log note in GHL": main(["Reply to a lead?"]),
 "Reply to a lead?": main(["Tag by intent"], []),
 "Tag by intent": main(["Hot lead?"]),
 "Hot lead?": main(["Create opportunity"], []),
 "Create opportunity": main(["Meeting requested?"]),
 "Meeting requested?": main(["Create task for human"], []),
 "Mark send failed": main(["Note send failed"]),
}
wf = {"name": "AI SDR (inbound loop and follow-ups)", "nodes": nodes, "pinData": {}, "connections": conn,
      "active": False, "settings": {"executionOrder": "v1", "errorWorkflow": ""}, "tags": []}
json.dump(wf, open("../ai-sdr.json", "w"), indent=2)
print("written", len(nodes), "nodes")
