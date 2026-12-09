"""KaPUP rules that need neither Streamlit nor the database."""
import datetime as dt
import hashlib
import re
import secrets
import uuid
from zoneinfo import ZoneInfo

MIN_PASSWORD_LEN = 6
PERIODS = ["Midterm", "Finals"]
COMPONENTS = [  # key, label, weight %, example line
    ("Activities", "Activities", 20, "18/20"),
    ("Quiz", "Quizzes", 30, "27/30"),
    ("Exam", "Examination", 50, "82/100"),
]
PASSING = 75
WARN_DAYS = 2
UPCOMING_DAYS = 30
EVENT_TYPES = ["Deadline", "Quiz", "Exam", "Other"]
FILTER_MODES = ["All events", "My events only", "Class calendar (shared)"]

SCALE = [
    (97, "1.00", "Excellent"), (94, "1.25", "Excellent"),
    (91, "1.50", "Very Good"), (88, "1.75", "Very Good"),
    (85, "2.00", "Good"), (82, "2.25", "Good"),
    (79, "2.50", "Satisfactory"), (76, "2.75", "Satisfactory"),
    (75, "3.00", "Passing"),
]
LEGEND = [
    ("1.00", "97 - 100%", "Excellent"), ("1.25", "94 - 96%", "Excellent"),
    ("1.50", "91 - 93%", "Very Good"), ("1.75", "88 - 90%", "Very Good"),
    ("2.00", "85 - 87%", "Good"), ("2.25", "82 - 84%", "Good"),
    ("2.50", "79 - 81%", "Satisfactory"), ("2.75", "76 - 78%", "Satisfactory"),
    ("3.00", "75%", "Passing"), ("4.00", "Midterm below 75%", "Conditional (midterm only)"),
    ("5.00", "Below 75%", "Failure"),
]
LINE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*$")

MAJOR_SUBJECTS = [
    "Calculus 1", "Chemistry for Engineers",
    "Computer Fundamentals and Programming", "Introduction to Industrial Engineering",
]
MINOR_SUBJECTS = [
    "Civic Welfare Training Service 1", "Filipinolohiya at Pambansang Kaunlaran",
    "Mathematics in the Modern World/Matematika sa Makabagong Daigdig",
    "Physical Activity Towards Health and Fitness 1",
]


def today():
    """Today's date in the Philippines (the server runs on UTC)."""
    return dt.datetime.now(ZoneInfo("Asia/Manila")).date()


# ---------------------------------------------------------------- passwords
def hash_password(password, salt_hex=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return salt.hex(), digest.hex()


def verify_password(password, salt_hex, hash_hex):
    try:
        _, digest = hash_password(password, salt_hex)
    except ValueError:
        return False
    return secrets.compare_digest(digest, hash_hex)


# ---------------------------------------------------------------- grading
def equivalent(percent, period=None):
    p = round(percent, 2)
    for low, eq, remark in SCALE:
        if p >= low:
            return eq, remark
    if period == "Midterm":
        return "4.00", "Conditional"
    return "5.00", "Failure"


def tone(eq):
    return {"5.00": "red", "4.00": "orange"}.get(eq, "green")


def component_percent(text):
    """Lines like 18/20. Returns (percent, error). (None, None) = no scores yet."""
    got = possible = 0.0
    used = 0
    for line in str(text or "").splitlines():
        if not line.strip():
            continue
        m = LINE.match(line)
        if not m:
            return None, f"'{line.strip()}': write it as score/total, like 18/20"
        score, total = float(m.group(1)), float(m.group(2))
        if total <= 0 or score > total:
            return None, f"'{line.strip()}': the score cannot be more than the total"
        got += score
        possible += total
        used += 1
    if not used:
        return None, None
    return got / possible * 100, None


def period_result(scores):
    """scores = {component: text}. Returns (grade or None, {component: (pct, err)})."""
    per_comp, pcts, blocked = {}, {}, False
    for key, *_ in COMPONENTS:
        pct, err = component_percent(scores.get(key, ""))
        per_comp[key] = (pct, err)
        if err or pct is None:
            blocked = True
        else:
            pcts[key] = pct
    if blocked:
        return None, per_comp
    return sum(pcts[k] * w / 100 for k, _, w, _ in COMPONENTS), per_comp


# ---------------------------------------------------------------- subjects
def new_subject(name, kind):
    return {
        "id": uuid.uuid4().hex[:8], "name": name, "kind": kind,
        "scores": {p: {c[0]: "" for c in COMPONENTS} for p in PERIODS},
        "target": None,
    }


def default_subjects():
    subjects = [new_subject(n, "Major") for n in MAJOR_SUBJECTS]
    subjects += [new_subject(n, "Minor") for n in MINOR_SUBJECTS]
    return {"semesters": [{"name": "1st Semester", "subjects": subjects}]}


def clean_subjects(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("semesters"), list):
        return default_subjects()
    return raw


# ---------------------------------------------------------------- calendar
def clean_events(raw):
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            day = dt.date.fromisoformat(str(item.get("date", "")).strip())
        except ValueError:
            continue
        title = " ".join(str(item.get("title", "")).split())
        if not title:
            continue
        etype = item.get("type") if item.get("type") in EVENT_TYPES else "Other"
        out.append({
            "id": str(item.get("id") or uuid.uuid4().hex[:8]),
            "title": title,
            "subject": str(item.get("subject") or "General"),
            "type": etype,
            "date": day.isoformat(),
            "time": str(item.get("time", "")).strip(),
            "note": str(item.get("note", "")),
            "done": item.get("done") is True,
            "public": item.get("public") is True,
            "source": str(item.get("source") or ""),
        })
    return out


def days_left(ev, now=None):
    return (dt.date.fromisoformat(ev["date"]) - (now or today())).days


def when_text(ev, now=None):
    n = days_left(ev, now)
    if n == 0:
        return "TODAY"
    if n == 1:
        return "Tomorrow"
    if n > 1:
        return f"in {n} days"
    if ev["type"] == "Deadline" and not ev["done"]:
        return f"OVERDUE {-n}d"
    return "Passed"


def pretty_date(iso):
    day = dt.date.fromisoformat(iso)
    return f"{day.strftime('%a, %b')} {day.day}, {day.year}"


def event_key(ev):
    return (ev["date"], ev["time"] or "99:99", ev["title"].casefold())


def is_shared(ev):
    return "_owner" in ev


def visible_events(mine, shared, mode="All events"):
    copied = {e["source"] for e in mine if e.get("source")}
    others = [e for e in shared if e["_key"] not in copied]
    if mode == "My events only":
        return list(mine)
    if mode == "Class calendar (shared)":
        return others + [e for e in mine if e.get("public")]
    return list(mine) + others


def warning_events(events, now=None):
    out = [e for e in events if not e["done"] and 0 <= days_left(e, now) <= WARN_DAYS]
    return sorted(out, key=event_key)


def upcoming_events(events, days=UPCOMING_DAYS, now=None):
    out = []
    for e in events:
        if e["done"]:
            continue
        n = days_left(e, now)
        overdue_mine = n < 0 and e["type"] == "Deadline" and not is_shared(e)
        if 0 <= n <= days or overdue_mine:
            out.append(e)
    return sorted(out, key=event_key)


# ---------------------------------------------------------------- accounts
def normalize_name(name):
    return " ".join(str(name).split()).casefold()


def sign_in(store, name, student_number, password):
    """Opens an existing account or creates a new one. Returns (record, error)."""
    name = " ".join(str(name).split())
    sid = str(student_number).strip()
    if not name or not sid or not password:
        return None, "Please enter your full name, student number and password."
    rec = store.get(sid)
    if rec:
        ok = (normalize_name(rec.get("name", "")) == normalize_name(name)
              and verify_password(password, rec.get("pw_salt", ""), rec.get("pw_hash", "")))
        if not ok:
            return None, "Incorrect name, student number, or password."
        return rec, None
    if len(password) < MIN_PASSWORD_LEN:
        return None, f"New account: choose a password with at least {MIN_PASSWORD_LEN} characters."
    salt, digest = hash_password(password)
    store.insert({
        "id": sid, "name": name, "pw_salt": salt, "pw_hash": digest, "role": "student",
        "subjects": default_subjects(), "events": [], "extras": {},
    })
    return store.get(sid), None


def ensure_owner(store, wanted):
    """Exactly one monitor. If a number is configured, only that student can be it."""
    rows = store.all("id,role,created_at")
    ids = {r["id"] for r in rows}
    current = [r["id"] for r in rows if r.get("role") == "owner"]
    wanted = (wanted or "").strip()
    if wanted:
        if wanted not in ids:
            for sid in current:
                store.update(sid, {"role": "student"})
            return None
        for sid in current:
            if sid != wanted:
                store.update(sid, {"role": "student"})
        if wanted not in current:
            store.update(wanted, {"role": "owner"})
        return wanted
    if current:
        return current[0]
    if rows:
        first = sorted(rows, key=lambda r: str(r.get("created_at", "")))[0]["id"]
        store.update(first, {"role": "owner"})
        return first
    return None
