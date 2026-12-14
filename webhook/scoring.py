"""Normalise an inbound lead payload and score it 0-100."""
import re

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FREE_MAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com"}


def normalize(payload):
    """Accept the field names common lead forms use and return one clean shape."""
    full = (payload.get("full_name") or payload.get("name") or "").strip()
    first = (payload.get("first_name") or (full.split(" ")[0] if full else "")).strip()
    last = (payload.get("last_name") or " ".join(full.split(" ")[1:])).strip()
    email = (payload.get("email") or "").strip().lower()
    phone = re.sub(r"[^\d+]", "", payload.get("phone") or "")
    if not EMAIL.match(email):
        raise ValueError("invalid or missing email")
    return {
        "firstName": first, "lastName": last, "email": email, "phone": phone,
        "company": (payload.get("company") or "").strip(),
        "budget": _num(payload.get("budget")),
        "source": payload.get("source") or "webhook",
        "message": (payload.get("message") or "").strip(),
    }


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return 0.0


def score(lead):
    pts = 0
    if lead["phone"]:
        pts += 20
    if lead["company"]:
        pts += 15
    if lead["email"].split("@")[1] not in FREE_MAIL:
        pts += 20  # business domain
    if lead["budget"] >= 5000:
        pts += 30
    elif lead["budget"] >= 1000:
        pts += 15
    if len(lead["message"].split()) >= 10:
        pts += 15
    return min(pts, 100)


def tags_for(points):
    return ["lead:hot"] if points >= 70 else ["lead:warm"] if points >= 40 else ["lead:cold"]
