"""Public pages: home, join (opt-in signup), lessons, and the AI question box."""
import time
from collections import defaultdict, deque
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Group, MeetingRecording, Member, QuestionLog
from ..security import (MEMBER_COOKIE, allow, check_member_code, is_member,
                        make_member_token, normalize_phone)
from ..services import ai, lessons, library, minutes, reference, sms
from ..services import recordings as recordings_svc
from ..services import email as mail
from ..web import render

router = APIRouter()

_hits: dict[str, deque] = defaultdict(deque)


def _rate_ok(ip: str) -> bool:
    now = time.time()
    q = _hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= settings.ask_limit_per_hour:
        return False
    q.append(now)
    return True


def _ip(request: Request) -> str:
    return request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0].strip()


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    m = library.manifest()
    return render(request, "index.html", {
        "lesson_count": len(library.lessons()),
        "principles": reference.principles_with_lessons(),
        "extra_lessons": reference.extra_lessons(),
        "steps": reference.STEP_TEXT,
        "full_pdf": m.get("full_pdf"),
        "resource_count": len(m.get("ministry", [])) + len(m.get("pamphlets", [])),
    })


@router.get("/principles", response_class=HTMLResponse)
def principles_page(request: Request):
    return render(request, "principles.html", {
        "principles": reference.principles_with_lessons(),
        "steps": reference.STEP_TEXT,
    })


@router.get("/meetings", response_class=HTMLResponse)
def meetings_page(request: Request):
    return render(request, "meetings.html", {})


@router.get("/join", response_class=HTMLResponse)
def join_form(request: Request, db: Session = Depends(get_db)):
    groups = db.query(Group).order_by(Group.name).all()
    return render(request, "join.html", {"groups": groups, "error": None})


@router.post("/join", response_class=HTMLResponse)
def join_submit(
    request: Request,
    first_name: str = Form(...),
    last_name: str = Form(""),
    phone: str = Form(...),
    group_id: str = Form(""),
    consent: str = Form(""),
    email: str = Form(""),
    email_consent: str = Form(""),
    db: Session = Depends(get_db),
):
    groups = db.query(Group).order_by(Group.name).all()
    phone_n = normalize_phone(phone)
    if not phone_n:
        return render(request, "join.html", {"groups": groups, "error": "Please enter a valid 10-digit US phone number."})
    if not consent:
        return render(request, "join.html", {"groups": groups, "error": "Please check the box to agree to receive texts."})

    member = db.query(Member).filter(Member.phone == phone_n).first()
    if not member:
        member = Member(first_name=first_name.strip()[:80], last_name=last_name.strip()[:80], phone=phone_n)
        db.add(member)
    member.group_id = int(group_id) if group_id.isdigit() else member.group_id
    member.sms_opt_in = True
    member.opted_in_at = datetime.utcnow()
    member.active = True
    email_n = email.strip().lower()[:200]
    if email_n and "@" in email_n and email_consent:
        member.email = email_n
        member.email_opt_in = True
    db.commit()
    sms.send_welcome(db, member)
    if member.email_opt_in:
        mail.send_welcome(db, member)
    return render(request, "join_done.html", {"name": member.first_name})


@router.get("/ask", response_class=HTMLResponse)
def ask_page(request: Request):
    return render(request, "ask.html", {})


@router.post("/api/ask")
def ask_api(request: Request, question: str = Form(...), db: Session = Depends(get_db)):
    question = question.strip()[:500]
    if len(question) < 3:
        return JSONResponse({"answer": "Please type a question.", "sources": []})
    ip = _ip(request)  # behind Render's proxy, client.host is the proxy, shared by every visitor
    if not _rate_ok(ip):
        return JSONResponse({"answer": "You've asked a lot of questions this hour. Please try again later.",
                             "sources": []}, status_code=429)
    result = ai.answer_question(question)
    try:  # logging must never block an answer
        db.add(QuestionLog(question=question, flagged_sensitive=result["crisis"]))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return JSONResponse(result)


@router.get("/lessons", response_class=HTMLResponse)
def lesson_list(request: Request):
    return render(request, "lessons.html", {"groups": library.lessons_by_principle(),
                                            "full_pdf": library.manifest().get("full_pdf")})


@router.get("/lessons/search", response_class=HTMLResponse)
def lesson_search(request: Request, q: str = ""):
    hits = lessons.search(q, k=8) if q else []
    return render(request, "search.html", {"q": q, "hits": hits})


@router.get("/lessons/{num}", response_class=HTMLResponse)
def lesson_page(request: Request, num: int):
    lsn = library.get_lesson(num)
    if not lsn:
        raise HTTPException(status_code=404, detail="Lesson not found")
    prev_l, next_l = library.neighbors(num)
    return render(request, "lesson.html", {"lsn": lsn, "html": library.lesson_html(lsn),
                                           "prev_l": prev_l, "next_l": next_l})


@router.get("/resources", response_class=HTMLResponse)
def resources(request: Request):
    m = library.manifest()
    return render(request, "resources.html", {"ministry": m["ministry"], "pamphlets": m["pamphlets"],
                                              "full_pdf": m.get("full_pdf"), "lesson_count": len(m["lessons"])})


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/church", response_class=HTMLResponse)
def church_page(request: Request):
    """Church info copied from newcovenantcog.com and churchofgod.org (src/content/church/new-covenant.md)."""
    import markdown as md
    text = ai.church_text()
    text = text.split("\n", 1)[1] if text.startswith("# ") else text  # page supplies its own title
    return render(request, "church.html", {"body": md.markdown(text, extensions=["extra", "sane_lists"])})


@router.get("/community-notes", response_class=HTMLResponse)
def community_notes(request: Request, db: Session = Depends(get_db)):
    """Leader-approved meeting summaries. Only the summary is ever public, never transcript or audio."""
    notes = (db.query(MeetingRecording).filter(MeetingRecording.published.is_(True))
             .order_by(MeetingRecording.recorded_on.desc(), MeetingRecording.id.desc()).limit(100).all())
    return render(request, "community_notes.html", {"notes": notes})


# ---------- Member recording (shared code; recordings post like a leader's, leaders can fix or remove) ----------
@router.get("/record", response_class=HTMLResponse)
def member_record(request: Request, error: str = ""):
    return render(request, "record_member.html", {
        "enabled": bool(settings.member_record_code),
        "allowed": is_member(request), "error": error,
        "today": datetime.now().date().isoformat()})


@router.post("/record/login")
def member_record_login(request: Request, code: str = Form("")):
    if not allow(f"mcode:{_ip(request)}", 10, 3600):
        return render(request, "record_member.html", {"enabled": True, "allowed": False,
                      "error": "Too many tries. Please wait an hour or ask a leader.", "today": ""}, status=429)
    if not check_member_code(code):
        return render(request, "record_member.html", {"enabled": bool(settings.member_record_code),
                      "allowed": False, "error": "That code is not right.", "today": ""})
    resp = RedirectResponse("/record", status_code=303)
    resp.set_cookie(MEMBER_COOKIE, make_member_token(), httponly=True, samesite="lax",
                    secure=request.url.scheme == "https", max_age=60 * 60 * 12)
    return resp


@router.post("/record/save")
def member_record_save(request: Request, title: str = Form(""), recorded_on: str = Form(""),
                       duration: int = Form(0), transcript: str = Form(""),
                       audio_mime: str = Form(""), audio: UploadFile | None = File(None),
                       db: Session = Depends(get_db)):
    if not is_member(request):
        return JSONResponse({"error": "Your session expired. Reload the page and enter the code again."},
                            status_code=401)
    if not allow(f"msave:{_ip(request)}", 6, 3600):
        return JSONResponse({"error": "Too many recordings from this device this hour."}, status_code=429)
    rec, err = recordings_svc.store(db, title=title, recorded_on=recorded_on, duration=duration,
                                    transcript=transcript, audio=audio, audio_mime=audio_mime,
                                    source="member")
    if err:
        return JSONResponse({"error": err}, status_code=413)
    posted = False
    if settings.community_notes_auto_post:
        try:
            rec.summary, rec.draft_note = minutes.summarize(rec.transcript)
            if rec.summary:
                rec.published, rec.published_at = True, datetime.utcnow()
                posted = True
            db.commit()
        except RuntimeError:
            pass  # saved anyway; a leader can generate the summary
    return {"id": rec.id, "posted": posted}
