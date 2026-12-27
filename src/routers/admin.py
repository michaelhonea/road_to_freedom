"""Leader admin: members, groups, meetings, daily notes, broadcast, message log."""
import logging
import uuid
from datetime import date, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import (DailyNote, Group, Meeting, MeetingRecording, Member, MessageLog,
                      QuestionLog)
from ..security import (COOKIE_NAME, check_credentials, is_admin, make_session_token,
                        normalize_phone, require_admin)
from ..services import email as mail
from ..services import lessons, library, minutes, sms
from ..web import render

log = logging.getLogger(__name__)

router = APIRouter(prefix="/admin")


def _guard(request: Request):
    if not is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)
    return None


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return render(request, "admin/login.html", {"error": None})


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    if not check_credentials(username, password):
        return render(request, "admin/login.html", {"error": "Wrong username or password."})
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(COOKIE_NAME, make_session_token(), httponly=True, samesite="lax",
                    secure=request.url.scheme == "https", max_age=60 * 60 * 12)
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(COOKIE_NAME)
    return resp


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    stats = {
        "members": db.query(func.count(Member.id)).filter(Member.active.is_(True)).scalar(),
        "opted_in": db.query(func.count(Member.id)).filter(Member.sms_opt_in.is_(True)).scalar(),
        "upcoming": db.query(func.count(Meeting.id)).filter(Meeting.starts_at > datetime.now()).scalar(),
        "questions": db.query(func.count(QuestionLog.id)).scalar(),
    }
    recent_q = db.query(QuestionLog).order_by(QuestionLog.id.desc()).limit(10).all()
    return render(request, "admin/dashboard.html", {"stats": stats, "recent_q": recent_q})


# ---------- Members ----------
@router.get("/members", response_class=HTMLResponse)
def members(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    return render(request, "admin/members.html", {
        "members": db.query(Member).order_by(Member.first_name).all(),
        "groups": db.query(Group).order_by(Group.name).all(),
        "error": request.query_params.get("error"),
    })


@router.post("/members/add")
def member_add(request: Request, first_name: str = Form(...), last_name: str = Form(""),
               phone: str = Form(...), group_id: str = Form(""),
               consented: str = Form(""), email: str = Form(""),
               email_consented: str = Form(""), db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    p = normalize_phone(phone)
    if not p:
        return RedirectResponse("/admin/members?error=Invalid+phone", status_code=303)
    if db.query(Member).filter(Member.phone == p).first():
        return RedirectResponse("/admin/members?error=Phone+already+exists", status_code=303)
    m = Member(first_name=first_name.strip(), last_name=last_name.strip(), phone=p,
               group_id=int(group_id) if group_id.isdigit() else None)
    # Only mark opted in if the leader confirms the person gave consent.
    if consented:
        m.sms_opt_in = True
        m.opted_in_at = datetime.utcnow()
    e = email.strip().lower()[:200]
    if e and "@" in e:
        m.email = e
        m.email_opt_in = bool(email_consented)
    db.add(m)
    db.commit()
    return RedirectResponse("/admin/members", status_code=303)


@router.post("/members/{member_id}/update")
def member_update(member_id: int, request: Request, group_id: str = Form(""),
                  private_note: str = Form(""), active: str = Form(""),
                  db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    m = db.get(Member, member_id)
    if m:
        m.group_id = int(group_id) if group_id.isdigit() else None
        m.private_note = private_note[:2000]
        m.active = bool(active)
        db.commit()
    return RedirectResponse("/admin/members", status_code=303)


@router.post("/members/{member_id}/delete")
def member_delete(member_id: int, request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    m = db.get(Member, member_id)
    if m:
        db.query(MessageLog).filter(MessageLog.member_id == m.id).delete()
        db.delete(m)
        db.commit()
    return RedirectResponse("/admin/members", status_code=303)


@router.post("/groups/add")
def group_add(request: Request, name: str = Form(...), description: str = Form(""),
              db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    if name.strip() and not db.query(Group).filter(Group.name == name.strip()).first():
        db.add(Group(name=name.strip(), description=description.strip()))
        db.commit()
    return RedirectResponse("/admin/members", status_code=303)


# ---------- Meetings ----------
@router.get("/meetings", response_class=HTMLResponse)
def meetings(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    return render(request, "admin/meetings.html", {
        "meetings": db.query(Meeting).order_by(Meeting.starts_at.desc()).limit(50).all(),
        "groups": db.query(Group).order_by(Group.name).all(),
    })


@router.post("/meetings/add")
def meeting_add(request: Request, title: str = Form(...), starts_at: str = Form(...),
                location: str = Form(""), group_id: str = Form(""),
                reminder_hours_before: int = Form(24), custom_message: str = Form(""),
                db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    db.add(Meeting(title=title.strip(), starts_at=datetime.fromisoformat(starts_at),
                   location=location.strip(), group_id=int(group_id) if group_id.isdigit() else None,
                   reminder_hours_before=reminder_hours_before, custom_message=custom_message[:300]))
    db.commit()
    return RedirectResponse("/admin/meetings", status_code=303)


@router.post("/meetings/{meeting_id}/delete")
def meeting_delete(meeting_id: int, request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    m = db.get(Meeting, meeting_id)
    if m:
        db.delete(m)
        db.commit()
    return RedirectResponse("/admin/meetings", status_code=303)


# ---------- Daily notes ----------
@router.get("/notes", response_class=HTMLResponse)
def notes(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    return render(request, "admin/notes.html", {
        "notes": db.query(DailyNote).filter(DailyNote.send_date >= date.today())
                   .order_by(DailyNote.send_date).limit(60).all(),
        "today": date.today().isoformat(),
    })


@router.post("/notes/add")
def note_add(request: Request, send_date: str = Form(...), body: str = Form(...),
             db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    d = date.fromisoformat(send_date)
    existing = db.query(DailyNote).filter(DailyNote.send_date == d).first()
    if existing:
        existing.body, existing.sent = body[:600], False
    else:
        db.add(DailyNote(send_date=d, body=body[:600]))
    db.commit()
    return RedirectResponse("/admin/notes", status_code=303)


@router.post("/notes/{note_id}/delete")
def note_delete(note_id: int, request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    n = db.get(DailyNote, note_id)
    if n:
        db.delete(n)
        db.commit()
    return RedirectResponse("/admin/notes", status_code=303)


# ---------- Meeting recordings ----------
_AUDIO_EXT = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg",
              "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-m4a": "m4a"}


def _json_guard(request: Request):
    if not is_admin(request):
        return JSONResponse({"error": "Your login expired. Log in again, then save."}, status_code=401)
    return None


def _audio_file(rec: MeetingRecording):
    """Path to the stored audio, or None if there is none (or the host wiped it)."""
    if not rec.audio_path:
        return None
    path = settings.recordings_dir / rec.audio_path
    return path if path.is_file() else None


@router.get("/recordings", response_class=HTMLResponse)
def recordings(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    return render(request, "admin/recordings.html", {
        "recs": db.query(MeetingRecording).order_by(MeetingRecording.id.desc()).limit(100).all(),
        "today": date.today().isoformat(),
        "audio_ok": {rc.id: _audio_file(rc) is not None for rc in
                     db.query(MeetingRecording).filter(MeetingRecording.audio_path.isnot(None)).all()},
    })


@router.post("/recordings/save")
def recording_save(request: Request, title: str = Form(""), recorded_on: str = Form(""),
                   duration: int = Form(0), transcript: str = Form(""),
                   audio_mime: str = Form(""), audio: UploadFile | None = File(None),
                   db: Session = Depends(get_db)):
    if (r := _json_guard(request)):
        return r
    try:
        day = date.fromisoformat(recorded_on)
    except ValueError:
        day = date.today()
    rec = MeetingRecording(
        title=(title.strip() or f"Meeting {day.strftime('%b %d, %Y')}")[:200],
        recorded_on=day, duration_seconds=max(0, min(duration, 24 * 3600)),
        transcript=transcript.strip())

    if audio is not None and audio.filename:
        base_mime = audio_mime.split(";")[0].strip().lower()
        ext = _AUDIO_EXT.get(base_mime, "webm")
        name = f"{day.isoformat()}-{uuid.uuid4().hex[:10]}.{ext}"
        settings.recordings_dir.mkdir(parents=True, exist_ok=True)
        dest = settings.recordings_dir / name
        limit = settings.max_recording_mb * 1024 * 1024
        size = 0
        with open(dest, "wb") as out:
            while chunk := audio.file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    out.close()
                    dest.unlink(missing_ok=True)
                    return JSONResponse({"error": f"Audio is over {settings.max_recording_mb} MB."},
                                        status_code=413)
                out.write(chunk)
        rec.audio_path, rec.audio_mime = name, base_mime or "audio/webm"

    db.add(rec)
    db.commit()
    return {"id": rec.id, "url": f"/admin/recordings/{rec.id}"}


@router.get("/recordings/{rec_id}", response_class=HTMLResponse)
def recording_view(rec_id: int, request: Request, db: Session = Depends(get_db),
                   msg: str = "", err: str = ""):
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    if not rec:
        return RedirectResponse("/admin/recordings", status_code=303)
    return render(request, "admin/recording.html", {
        "rec": rec, "has_audio": _audio_file(rec) is not None, "msg": msg, "err": err,
        "today": date.today().isoformat()})


@router.get("/recordings/{rec_id}/audio")
def recording_audio(rec_id: int, request: Request, db: Session = Depends(get_db),
                    download: int = 0):
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    path = _audio_file(rec) if rec else None
    if not path:
        return Response("Audio not found (the host may have cleared it).", status_code=404)
    ext = path.suffix
    return FileResponse(path, media_type=rec.audio_mime or "audio/webm",
                        filename=f"{rec.recorded_on.isoformat()}-meeting{ext}" if download else None)


@router.post("/recordings/{rec_id}/update")
def recording_update(rec_id: int, request: Request, title: str = Form(...),
                     transcript: str = Form(""), db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    if rec:
        rec.title, rec.transcript = title.strip()[:200] or rec.title, transcript.strip()
        db.commit()
    return RedirectResponse(f"/admin/recordings/{rec_id}?msg=Saved.", status_code=303)


@router.post("/recordings/{rec_id}/summarize")
def recording_summarize(rec_id: int, request: Request, db: Session = Depends(get_db),
                        wants_json: int = Form(0), auto_publish: int = Form(0)):
    if (r := _guard(request) if not wants_json else _json_guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    if not rec:
        return RedirectResponse("/admin/recordings", status_code=303)
    try:
        rec.summary, rec.draft_note = minutes.summarize(rec.transcript)
        # Only the first summary made right after recording posts itself; regenerating later
        # never re-posts a note a leader took down.
        auto = bool(auto_publish and settings.community_notes_auto_post and rec.summary)
        if auto:
            rec.published, rec.published_at = True, datetime.utcnow()
        db.commit()
    except RuntimeError as exc:
        if wants_json:
            return JSONResponse({"error": str(exc)}, status_code=502)
        return RedirectResponse(f"/admin/recordings/{rec_id}?err={quote(str(exc))}", status_code=303)
    if wants_json:
        return {"ok": True, "published": rec.published}
    return RedirectResponse(f"/admin/recordings/{rec_id}?msg=Summary%20updated.", status_code=303)


@router.post("/recordings/{rec_id}/to-note")
def recording_to_note(rec_id: int, request: Request, send_date: str = Form(...),
                      body: str = Form(...), db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    body = body.strip()[:300]
    if rec and body:
        rec.draft_note = body
        d = date.fromisoformat(send_date)
        existing = db.query(DailyNote).filter(DailyNote.send_date == d).first()
        if existing:
            existing.body, existing.sent = body, False
        else:
            db.add(DailyNote(send_date=d, body=body))
        db.commit()
        return RedirectResponse("/admin/notes", status_code=303)
    return RedirectResponse(f"/admin/recordings/{rec_id}?err=Write%20the%20text%20first.", status_code=303)


@router.post("/recordings/{rec_id}/publish")
def recording_publish(rec_id: int, request: Request, summary: str = Form(...),
                      db: Session = Depends(get_db)):
    """Post the (leader-edited) summary on the public Community Notes page. Never the transcript or audio."""
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    summary = summary.strip()
    if not rec or not summary:
        return RedirectResponse(f"/admin/recordings/{rec_id}?err=Write%20or%20generate%20a%20summary%20first.",
                                status_code=303)
    rec.summary, rec.published, rec.published_at = summary, True, datetime.utcnow()
    db.commit()
    return RedirectResponse(f"/admin/recordings/{rec_id}?msg=Posted%20to%20Community%20Notes.", status_code=303)


@router.post("/recordings/{rec_id}/unpublish")
def recording_unpublish(rec_id: int, request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    if rec:
        rec.published = False
        db.commit()
    return RedirectResponse(f"/admin/recordings/{rec_id}?msg=Removed%20from%20Community%20Notes.", status_code=303)


@router.post("/recordings/{rec_id}/delete")
def recording_delete(rec_id: int, request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    rec = db.get(MeetingRecording, rec_id)
    if rec:
        path = _audio_file(rec)
        if path:
            path.unlink(missing_ok=True)
        db.delete(rec)
        db.commit()
    return RedirectResponse("/admin/recordings", status_code=303)


# ---------- Broadcast + log ----------
@router.get("/broadcast", response_class=HTMLResponse)
def broadcast_form(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    return render(request, "admin/broadcast.html", {
        "groups": db.query(Group).order_by(Group.name).all(),
        "sent": request.query_params.get("sent"),
    })


@router.post("/broadcast")
def broadcast(request: Request, body: str = Form(...), group_id: str = Form(""),
              db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    q = db.query(Member).filter(Member.sms_opt_in.is_(True), Member.active.is_(True))
    if group_id.isdigit():
        q = q.filter(Member.group_id == int(group_id))
    count = 0
    for m in q.all():
        if sms.send_sms(db, m, body.strip()[:300] + sms.FOOTER, "broadcast"):
            count += 1
    eq = db.query(Member).filter(Member.email_opt_in.is_(True), Member.active.is_(True))
    if group_id.isdigit():
        eq = eq.filter(Member.group_id == int(group_id))
    for m in eq.all():
        if mail.send_email(db, m, f"{settings.app_name}: message from your leaders",
                           body.strip()[:300], "broadcast"):
            count += 1
    return RedirectResponse(f"/admin/broadcast?sent={count}", status_code=303)


@router.get("/log", response_class=HTMLResponse)
def log_view(request: Request, db: Session = Depends(get_db)):
    if (r := _guard(request)):
        return r
    rows = (db.query(MessageLog, Member).outerjoin(Member, MessageLog.member_id == Member.id)
              .order_by(MessageLog.id.desc()).limit(200).all())
    return render(request, "admin/log.html", {"rows": rows})


@router.post("/lessons/reload")
def reload_lessons(request: Request):
    if (r := _guard(request)):
        return r
    lessons.reload()
    library.reload()
    return RedirectResponse("/admin", status_code=303)
