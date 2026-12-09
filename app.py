"""KaPUP web edition, phase 1: accounts, grades, calendar, monitor.

Needs a Supabase database (see schema.sql) and these Streamlit secrets:
    SUPABASE_URL, SUPABASE_KEY (the service_role key), OWNER_STUDENT_NUMBER
"""
import datetime as dt
import uuid

import streamlit as st

import core

st.set_page_config(page_title="KaPUP", layout="centered")
S = st.session_state


# ---------------------------------------------------------------- database
def secret(name, default=""):
    try:
        return str(st.secrets.get(name, default)).strip()
    except Exception:
        return default


@st.cache_resource
def get_store():
    from store import SupabaseStore
    return SupabaseStore(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


try:
    store = get_store()
except Exception:
    st.title("KaPUP")
    st.error("The database is not connected yet. Add SUPABASE_URL and SUPABASE_KEY "
             "in this app's Secrets settings, then reboot the app.")
    st.stop()


def persist(*fields):
    store.update(S.me["id"], {f: S.me[f] for f in fields})


def flash(message):
    S["flash"] = message


def load_shared():
    """Public events of classmates. Names only, never grades."""
    found = []
    for row in store.all("id,name,events"):
        if row["id"] == S.me["id"]:
            continue
        for ev in core.clean_events(row.get("events")):
            if ev["public"] and not ev["source"]:
                found.append({**ev, "done": False, "_owner": row.get("name") or "Classmate",
                              "_key": f"{row['id']}:{ev['id']}"})
    S["shared"] = found


def start_session(rec):
    core.ensure_owner(store, secret("OWNER_STUDENT_NUMBER"))
    store.update(rec["id"], {"last_login": dt.datetime.now(dt.timezone.utc).isoformat()})
    me = store.get(rec["id"])
    me["subjects"] = core.clean_subjects(me.get("subjects"))
    me["events"] = core.clean_events(me.get("events"))
    S["me"] = me
    S["rev"] = 0
    load_shared()


def sign_out():
    for key in list(S.keys()):
        del S[key]


# ---------------------------------------------------------------- sign in
def login_view():
    st.title("KaPUP")
    st.caption("Student Productivity Companion")
    with st.form("login"):
        name = st.text_input("Full name")
        number = st.text_input("Student number")
        password = st.text_input("Password", type="password")
        go = st.form_submit_button("Open KaPUP")
    st.caption(f"New student? Type your details and pick a password "
               f"(at least {core.MIN_PASSWORD_LEN} characters) to create your account.")
    if go:
        try:
            rec, err = core.sign_in(store, name, number, password)
        except Exception as e:
            rec, err = None, f"Could not reach the database: {type(e).__name__}: {str(e)[:300]}"
        if err:
            st.error(err)
            return
        start_session(rec)
        st.rerun()


# ---------------------------------------------------------------- grades
def semesters():
    return S.me["subjects"]["semesters"]


def find_semester(name):
    return next((s for s in semesters() if s["name"] == name), None)


def add_semester():
    name = " ".join(str(S.get("new_sem", "")).split())
    if not name:
        return
    if name in [s["name"] for s in semesters()]:
        flash("That semester already exists.")
        return
    semesters().append({"name": name, "subjects": []})
    S["sem_sel"] = name
    persist("subjects")


def add_subject():
    name = " ".join(str(S.get("new_sub", "")).split())
    sem = find_semester(S.get("sem_sel"))
    if not name or sem is None:
        return
    if name.casefold() in [x["name"].casefold() for x in sem["subjects"]]:
        flash("That subject is already in this semester.")
        return
    subject = core.new_subject(name, S.get("new_sub_kind", "Major"))
    sem["subjects"].append(subject)
    S["sub_sel"] = subject["id"]
    persist("subjects")


def clear_scores(sub_id):
    sem = find_semester(S.get("sem_sel"))
    for sub in sem["subjects"]:
        if sub["id"] == sub_id:
            fresh = core.new_subject(sub["name"], sub["kind"])
            sub["scores"], sub["target"] = fresh["scores"], None
    S["rev"] = S.get("rev", 0) + 1
    persist("subjects")


def remove_subject(sub_id):
    sem = find_semester(S.get("sem_sel"))
    sem["subjects"] = [x for x in sem["subjects"] if x["id"] != sub_id]
    S["sure_sub"] = False
    persist("subjects")


def remove_semester():
    S.me["subjects"]["semesters"] = [s for s in semesters() if s["name"] != S.get("sem_sel")]
    S["sure_sem"] = False
    persist("subjects")


def grades_view():
    with st.expander("Add a semester"):
        with st.form("add_sem", clear_on_submit=True):
            st.text_input("Semester name", key="new_sem", placeholder="2nd Semester 2026-2027")
            st.form_submit_button("Add semester", on_click=add_semester)

    names = [s["name"] for s in semesters()]
    if not names:
        st.info("No semester yet. Open 'Add a semester' above and type its name.")
        return
    if S.get("sem_sel") not in names:
        S["sem_sel"] = names[0]
    st.selectbox("Semester", names, key="sem_sel")
    sem = find_semester(S["sem_sel"])

    with st.expander("Add a subject"):
        with st.form("add_sub", clear_on_submit=True):
            st.text_input("Subject name", key="new_sub")
            st.radio("Type", ["Major", "Minor"], horizontal=True, key="new_sub_kind")
            st.form_submit_button("Add subject", on_click=add_subject)

    ids = [x["id"] for x in sem["subjects"]]
    if not ids:
        st.info("No subjects in this semester yet. Open 'Add a subject' above.")
        st.checkbox("I am sure I want to remove this semester", key="sure_sem")
        if S.get("sure_sem"):
            st.button("Remove semester", on_click=remove_semester, type="primary")
        return
    labels = {x["id"]: f"{x['name']}  ({x['kind']})" for x in sem["subjects"]}
    if S.get("sub_sel") not in ids:
        S["sub_sel"] = ids[0]
    st.selectbox("Subject", ids, format_func=lambda i: labels[i], key="sub_sel")
    sub = next(x for x in sem["subjects"] if x["id"] == S["sub_sel"])

    rev = S.get("rev", 0)
    new_scores = {p: {} for p in core.PERIODS}
    grades = {}
    columns = st.columns(2)
    for col, period in zip(columns, core.PERIODS):
        with col:
            st.markdown(f"### {period}")
            for key, label, weight, example in core.COMPONENTS:
                text = st.text_area(
                    f"{label} ({weight}%)", value=sub["scores"][period].get(key, ""),
                    key=f"txt|{sub['id']}|{period}|{key}|{rev}", height=95,
                    placeholder=f"One per line, like {example}")
                new_scores[period][key] = text
            grade, per_comp = core.period_result(new_scores[period])
            grades[period] = grade
            for key, label, _, _ in core.COMPONENTS:
                pct, err = per_comp[key]
                if err:
                    st.caption(f":red[{label}: {err}]")
                elif pct is None:
                    st.caption(f"{label}: no scores yet")
                else:
                    st.caption(f"{label}: {pct:.2f}%")
    if new_scores != sub["scores"]:
        sub["scores"] = new_scores
        persist("subjects")

    midterm, finals = grades["Midterm"], grades["Finals"]
    overall = (midterm + finals) / 2 if midterm is not None and finals is not None else None

    st.divider()
    st.subheader("Computed grades")
    c1, c2, c3 = st.columns(3)
    for col, label, value, period in ((c1, "Midterm", midterm, "Midterm"),
                                      (c2, "Finals", finals, "Finals"),
                                      (c3, "Overall average", overall, "Overall")):
        with col:
            st.metric(label, "-" if value is None else f"{value:.2f}")
            if value is not None:
                eq, remark = core.equivalent(value, period)
                st.markdown(f":{core.tone(eq)}[**{eq}**  {remark}]")
    if overall is None:
        st.markdown(":orange[**IN PROGRESS**]  Fill in both periods to see your overall grade.")
    else:
        eq, _ = core.equivalent(overall, "Overall")
        passed = round(overall, 2) >= core.PASSING
        st.markdown(f":{'green' if passed else 'red'}[**{'PASSED' if passed else 'FAILED'}**  ({eq})]"
                    f"   Midterm + Finals = {midterm + finals:.2f} / 200")

    target = st.number_input(
        "Target average grade (0 to 100)", min_value=0.0, max_value=100.0, step=1.0,
        value=sub.get("target"), key=f"tgt|{sub['id']}|{rev}", placeholder="Example: 90")
    if target != sub.get("target"):
        sub["target"] = target
        persist("subjects")
    if target is not None and midterm is not None:
        need = target * 2 - midterm
        eq = core.equivalent(target, "Overall")[0]
        if need <= 0:
            st.success(f"Target of {target:g} ({eq}) is already secured.")
        elif need > 100:
            st.error(f"You would need {need:.2f} in the Finals, which is more than the 100 maximum.")
        else:
            st.info(f"To average {target:g} ({eq}) you need **{need:.2f}** in the Finals period.")
    elif target is not None:
        st.caption("Enter your Midterm scores to see what you need in the Finals.")

    with st.expander("Grade equivalent scale"):
        st.table({"Equivalent": [r[0] for r in core.LEGEND], "Percent": [r[1] for r in core.LEGEND],
                  "Remark": [r[2] for r in core.LEGEND]})
    with st.expander("Subject options"):
        st.button("Clear scores of this subject", on_click=clear_scores, args=(sub["id"],))
        st.checkbox("I am sure I want to remove this subject", key="sure_sub")
        if S.get("sure_sub"):
            st.button("Remove subject", on_click=remove_subject, args=(sub["id"],), type="primary")
        st.checkbox("I am sure I want to remove this whole semester", key="sure_sem")
        if S.get("sure_sem"):
            st.button("Remove semester", on_click=remove_semester, type="primary")


# ---------------------------------------------------------------- calendar
def add_event():
    title = " ".join(str(S.get("ev_title", "")).split())
    day = S.get("ev_date")
    if not title or not day:
        flash("Please type a title.")
        return
    S.me["events"].append({
        "id": uuid.uuid4().hex[:8], "title": title, "subject": S.get("ev_subject", "General"),
        "type": S.get("ev_type", "Deadline"), "date": day.isoformat(),
        "time": str(S.get("ev_time") or "").strip(),
        "note": " ".join(str(S.get("ev_note") or "").split()),
        "done": False, "public": bool(S.get("ev_public")), "source": ""})
    persist("events")
    flash("Added to your calendar.")


def toggle_done(ev_id):
    for ev in S.me["events"]:
        if ev["id"] == ev_id:
            ev["done"] = not ev["done"]
    persist("events")


def delete_event(ev_id):
    S.me["events"] = [e for e in S.me["events"] if e["id"] != ev_id]
    persist("events")


def add_shared(key):
    for ev in S.get("shared", []):
        if ev["_key"] == key:
            S.me["events"].append({
                "id": uuid.uuid4().hex[:8], "title": ev["title"], "subject": ev["subject"],
                "type": ev["type"], "date": ev["date"], "time": ev["time"], "note": ev["note"],
                "done": False, "public": False, "source": key})
    persist("events")
    flash("Added to your own calendar.")


def refresh_shared():
    load_shared()


def event_card(ev, scope):
    shared = core.is_shared(ev)
    with st.container(border=True):
        status = "Done" if ev["done"] else core.when_text(ev)
        st.markdown(f"**{ev['type']}**: {ev['title']}   |   **{status}**")
        meta = [core.pretty_date(ev["date"])]
        meta += [x for x in (ev["time"], ev["subject"] if ev["subject"] != "General" else "", ev["note"]) if x]
        if shared:
            meta.append(f"shared by {ev['_owner']}")
        elif ev.get("public"):
            meta.append("shared with classmates")
        st.caption("  •  ".join(meta))
        if shared:
            st.button("Add to my calendar", key=f"add|{scope}|{ev['_key']}",
                      on_click=add_shared, args=(ev["_key"],))
        else:
            b1, b2 = st.columns(2)
            b1.button("Undo" if ev["done"] else "Mark done", key=f"done|{scope}|{ev['id']}",
                      on_click=toggle_done, args=(ev["id"],))
            b2.button("Delete", key=f"del|{scope}|{ev['id']}",
                      on_click=delete_event, args=(ev["id"],))


def calendar_view():
    top1, top2 = st.columns([3, 1])
    mode = top1.radio("Show", core.FILTER_MODES, horizontal=True, key="cal_mode",
                      label_visibility="collapsed")
    top2.button("Refresh", on_click=refresh_shared)
    events = core.visible_events(S.me["events"], S.get("shared", []), mode)

    subjects = ["General"] + [x["name"] for s in semesters() for x in s["subjects"]]
    with st.expander("Add a deadline, quiz or exam", expanded=not S.me["events"]):
        with st.form("add_event", clear_on_submit=True):
            st.text_input("Title", key="ev_title", placeholder="Quiz 2, Lab report 3")
            c1, c2 = st.columns(2)
            c1.selectbox("Type", core.EVENT_TYPES, key="ev_type")
            c2.selectbox("Subject", subjects, key="ev_subject")
            c3, c4 = st.columns(2)
            c3.date_input("Date", value=core.today(), key="ev_date")
            c4.text_input("Time (optional)", key="ev_time", placeholder="2:30 PM")
            st.text_input("Note (optional)", key="ev_note")
            st.checkbox("Share with classmates (they get the 2-day warning too)", key="ev_public")
            st.form_submit_button("Add to calendar", on_click=add_event)

    st.subheader("Coming up")
    upcoming = core.upcoming_events(events)
    if not upcoming:
        st.caption(f"Nothing due in the next {core.UPCOMING_DAYS} days.")
    for ev in upcoming:
        event_card(ev, "up")

    st.subheader("Look at a date")
    day = st.date_input("Date", value=core.today(), key="cal_date", label_visibility="collapsed")
    on_day = sorted((e for e in events if e["date"] == day.isoformat()), key=core.event_key)
    if not on_day:
        st.caption("No events on this date.")
    for ev in on_day:
        event_card(ev, "day")


# ---------------------------------------------------------------- monitor
def remove_account(sid):
    store.delete(sid)
    S["sure_rm"] = False
    flash("Account removed.")


def monitor_view():
    st.info("Privacy protected: the monitor cannot see anyone's grades or private notes. "
            "You only see names, student numbers and sign-in times.")
    rows = sorted(store.all("id,name,role,last_login"), key=lambda r: str(r.get("name", "")).casefold())
    st.table({
        "Name": [r["name"] for r in rows],
        "Student No.": [r["id"] for r in rows],
        "Role": ["Monitor" if r.get("role") == "owner" else "Student" for r in rows],
        "Last sign-in": [str(r.get("last_login") or "-")[:16].replace("T", " ") for r in rows],
    })
    st.caption(f"{len(rows)} members")
    others = {r["id"]: f"{r['name']}  ({r['id']})" for r in rows if r["id"] != S.me["id"]}
    if others:
        st.subheader("Remove an account")
        st.caption("Use this for a student who forgot the password. Their grades and calendar are deleted. "
                   "They can register again with a new password.")
        sid = st.selectbox("Member", list(others), format_func=lambda i: others[i], key="rm_sel")
        st.checkbox("I am sure", key="sure_rm")
        if S.get("sure_rm"):
            st.button("Remove account", on_click=remove_account, args=(sid,), type="primary")


# ---------------------------------------------------------------- page
if "me" not in S:
    login_view()
    st.stop()

if S.get("flash"):
    st.toast(S.pop("flash"))

head1, head2 = st.columns([3, 1])
head1.title("KaPUP")
head1.caption(f"{S.me['name']}  •  Student No. {S.me['id']}"
              + ("  •  Monitor" if S.me.get("role") == "owner" else ""))
head2.button("Sign out", on_click=sign_out)

soon = core.warning_events(core.visible_events(S.me["events"], S.get("shared", []), "All events"))
if soon:
    st.warning(f"**Due within {core.WARN_DAYS} days**\n\n" + "\n".join(
        f"- {core.when_text(e)}: {e['type']}, {e['title']}" for e in soon))

tab_names = ["Grades", "Calendar"] + (["Monitor"] if S.me.get("role") == "owner" else [])
tabs = st.tabs(tab_names)
with tabs[0]:
    grades_view()
with tabs[1]:
    calendar_view()
if len(tabs) > 2:
    with tabs[2]:
        monitor_view()
