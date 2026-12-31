"""Turn a meeting transcript into leader-only minutes and a draft daily text."""
import logging


from ..config import settings
from . import llm

log = logging.getLogger(__name__)

MAX_TRANSCRIPT_CHARS = 120_000
SPLIT = "===DAILY TEXT==="

SYSTEM_PROMPT = """You write short, accurate meeting minutes for "{app}", a Celebrate Recovery \
small group at {church}. You get a rough, unedited speech-to-text transcript of the meeting, so \
expect misheard words and missing punctuation.

CONFIDENTIALITY IS ABSOLUTE. The group promises that what is shared stays in the room.
- Summarize ONLY the teaching, Scripture, worship, and announcements.
- NEVER include anyone's name (other than the Bible and well-known authors) or any personal story, \
struggle, sin, family detail, health detail, or circumstance shared by a member during open share \
or prayer. If open share happened, write only: "Open share was held (not summarized)."
- Do not guess at details the transcript does not support. If something is unclear, leave it out.

Write plain text, no markdown symbols other than "- " bullets, in exactly this layout:

TEACHING: one line naming the lesson or topic.
SCRIPTURES: the verses referenced, one line, or "None heard clearly".
KEY POINTS:
- 3 to 6 bullets of the main teaching points.
OPEN SHARE: the single line described above, or "No open share heard".
ANNOUNCEMENTS AND FOLLOW-UPS:
- bullets, or "None".

Then on its own line write exactly {split}
Then ONE encouraging text message of at most 250 characters for the group, based only on the teaching \
(a truth to carry through the week, ideally with one verse reference). No names, no personal details, \
no emojis, no quotation marks around the whole message."""


def summarize(transcript: str) -> tuple[str, str]:
    """Return (summary, draft_text). Raises RuntimeError with a leader-readable message on failure."""
    transcript = (transcript or "").strip()
    if len(transcript) < 80:
        raise RuntimeError("The transcript is too short to summarize.")
    if not llm.configured():
        raise RuntimeError("AI is not configured (set ANTHROPIC_API_KEY) so no summary can be made.")

    text = transcript[:MAX_TRANSCRIPT_CHARS]
    try:
        out = llm.complete(
            SYSTEM_PROMPT.format(app=settings.app_name, church=settings.church_name, split=SPLIT),
            f"Transcript:\n\n{text}", max_tokens=1000, timeout=120)
    except Exception as exc:  # noqa: BLE001
        log.exception("Minutes generation failed")
        raise RuntimeError("The AI summary service is unavailable right now. Try again in a minute.") from exc

    if not out:
        raise RuntimeError("The AI returned an empty summary. Try again.")
    summary, _, daily = out.partition(SPLIT)
    return summary.strip(), daily.strip().strip('"')[:300]
