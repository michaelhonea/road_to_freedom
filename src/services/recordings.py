"""Store an uploaded meeting recording (audio file on disk, text in the database)."""
import uuid
from datetime import date

from fastapi import UploadFile
from sqlalchemy.orm import Session

from ..config import settings
from ..models import MeetingRecording

AUDIO_EXT = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg",
             "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-m4a": "m4a"}


def store(db: Session, *, title: str, recorded_on: str, duration: int, transcript: str,
          audio: UploadFile | None, audio_mime: str, source: str) -> tuple[MeetingRecording | None, str | None]:
    """Returns (recording, None) or (None, error message)."""
    try:
        day = date.fromisoformat(recorded_on)
    except ValueError:
        day = date.today()
    rec = MeetingRecording(
        title=(title.strip() or f"Meeting {day.strftime('%b %d, %Y')}")[:200],
        recorded_on=day, duration_seconds=max(0, min(duration, 24 * 3600)),
        transcript=transcript.strip()[:300_000], source=source, published=False)

    if audio is not None and audio.filename:
        base_mime = audio_mime.split(";")[0].strip().lower()
        name = f"{day.isoformat()}-{uuid.uuid4().hex[:10]}.{AUDIO_EXT.get(base_mime, 'webm')}"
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
                    return None, f"Audio is over {settings.max_recording_mb} MB."
                out.write(chunk)
        rec.audio_path, rec.audio_mime = name, base_mime or "audio/webm"

    db.add(rec)
    db.commit()
    return rec, None
