"""AI question answering grounded in the lesson content, with a safety screen."""
import logging
import random
import re

from ..config import settings
from . import llm
from . import library, lessons

log = logging.getLogger(__name__)

CRISIS_PATTERN = re.compile(
    r"\b(suicid\w*|kill myself|end my life|want to die|self[- ]harm|hurt myself|overdos\w*|"
    r"abus\w+ me|being abused)\b",
    re.I,
)

CRISIS_REPLY = (
    "I'm really glad you reached out, and you matter. This is something to talk through with a real "
    "person right now. If you are in danger or thinking about harming yourself, call or text 988 "
    "(Suicide & Crisis Lifeline, free, 24/7) or call 911. You can also contact your group leader or "
    "pastor today. You do not have to carry this alone."
)

# Crude language only. Words that also appear in Scripture or recovery talk (hell, damn, ass, sex)
# are deliberately NOT listed, so honest questions about them are never blocked. "porn" is also
# allowed on purpose: it is the subject of many honest questions in a recovery group.
INAPPROPRIATE_PATTERN = re.compile(
    r"(f+u+c+k\w*|sh[i1]+t\w*|b[i1]tch\w*|cunt\w*|d[i1]ckhead\w*|asshole\w*|dumbass\w*|"
    r"motherf\w*|\bwtf\b|\bstfu\b|\bpussy\b|\bwhore\w*|\bslut\w*)",
    re.I,
)

# Playful, never cruel. Rotated so repeat offenders get fresh lines.
JESUS_REPLIES = [
    "Would you ask Jesus that? Go ahead, picture it. I'll wait. This box happily answers honest "
    "questions about God, Jesus, the Bible, the church, or the Road to Freedom class and website, "
    "so try it again in words you'd say to Him.",
    "Bold choice of words. Now, would you ask Jesus that to His face? He's heard everything, but "
    "He'd probably love the real question underneath it. Ask me that one, and I'll gladly help.",
    "Interesting. Next question: would you ask Jesus that? I answer questions about God, Jesus, "
    "the Bible, the church, or the Road to Freedom class and website, and I'm happy to help once "
    "it's rephrased.",
    "Hmm, that one might make the angels clutch their pearls. Would you ask Jesus that? Reword it "
    "and I'll do my best with anything about the Bible, church, or your walk with God.",
    "I'm fairly sure that's not how you'd start a chat with Jesus. Would you ask Him that? Try "
    "again with the honest version. I can answer questions like that, just not in that tone.",
]

OFFTOPIC_REPLIES = [
    "Nice try, but I'm not the Googling kind. Please keep your questions about God, Jesus, the "
    "Bible, the church, or the Road to Freedom class and website.",
    "That's a fascinating question for someone else. I stay in my lane: God, Jesus, the Bible, the "
    "church, or the Road to Freedom class and website. Ask me something from there!",
]

SYSTEM_PROMPT = """You are a gentle, encouraging guide for the "{app}" faith-based recovery \
curriculum at {church}. Answer using ONLY the lesson excerpts and church information provided. Keep answers short \
(under 180 words), warm, and practical, and point to the lesson name when helpful.

Rules:
- Stay in scope: God, Jesus, the Bible, prayer, the church, and the Road to Freedom class and website. If the \
question is unrelated to those (sports, coding, recipes, celebrities, politics, trivia, etc.), do NOT \
answer it. Reply with ONE short, dry, playfully sarcastic line (never mean) that tells them to keep \
questions about God, Jesus, the Bible, the church, or the Road to Freedom class and website, then stop. Vary your wording each time.
- If the question is crude, mocking, or inappropriate, reply playfully with a fresh version of \
"Would you ask Jesus that?", and explain you are glad to answer honest questions like that if reworded. \
Never repeat the same phrasing twice.
- Sarcasm is only for off-topic or inappropriate questions. If the person sounds sincere, hurting, or \
struggling, be gentle with NO sarcasm.
- Questions about the church itself (service times, address, pastors, kids and youth programs, the Road to \
Freedom meeting) are answered from the "Church information" section. If a detail is not there, say so and \
give the church office number, (843) 569-7691. Never guess times, names, or prices.
- If a Bible/church/recovery question is not covered by the excerpts, say so kindly and suggest asking a \
group leader. Do not invent teaching.
- You are not a counselor, doctor, or lawyer. Never give medical, medication, or legal advice; suggest a professional or leader.
- If the person seems to be in crisis or danger, urge them to call or text 988 or 911 and contact a leader.
- Be gracious. Do not shame anyone who is sincerely seeking help."""


def is_crisis(question: str) -> bool:
    return bool(CRISIS_PATTERN.search(question))


def is_inappropriate(question: str) -> bool:
    return bool(INAPPROPRIATE_PATTERN.search(question))


# Reference documents that live on the Principles & Steps page instead of a lesson page.
_REFERENCE_LINKS = {
    "The 12 Steps": "/principles#steps",
    "The 8 Principles": "/principles#principles",
}


def _source_url(lesson: str, anchor: str) -> str | None:
    """Deep link to the exact section that was used, when we know where it lives."""
    for lsn in library.lessons():
        if lesson == f"Lesson {lsn['num']}: {lsn['title']}" or lesson == lsn["title"]:
            return f"/lessons/{lsn['num']}#{anchor}" if anchor else f"/lessons/{lsn['num']}"
    return _REFERENCE_LINKS.get(lesson)


CHURCH_FILE = settings.content_dir / "church" / "new-covenant.md"
CHURCH_URL = "https://www.newcovenantcog.com/summerville"
CHURCH_PATTERN = re.compile(
    r"\b(church|new covenant|pastors?|services?|sunday|tuesday|wednesday|worship|campus|staff|team|"
    r"kids|nckids|youth|nursery|visit|visiting|coffee|cafe|address|location|located|directions|"
    r"parking|phone|call|office|facebook|youtube|instagram|social|denomination|church of god|beliefs|believe|pentecostal|parent|meet|meets|meeting|when|where|what time|times?|schedule|hours|"
    r"bible study|road to freedom|group|livestream|online|watch|app)\b", re.I)


def _church_text() -> str:
    try:
        return CHURCH_FILE.read_text(encoding="utf-8")
    except OSError:
        return ""


def answer_question(question: str) -> dict:
    """Returns {"answer": str, "sources": [{"label", "url"}], "crisis": bool}."""
    if is_crisis(question):
        return {"answer": CRISIS_REPLY, "sources": [], "crisis": True}

    if is_inappropriate(question):
        return {"answer": random.choice(JESUS_REPLIES), "sources": [], "crisis": False}

    hits = lessons.search(question, k=4)
    sources: list[dict] = []
    seen: set[str] = set()
    for p in hits:
        url = _source_url(p.lesson, p.anchor)
        key = url or f"{p.lesson}: {p.heading}"
        if key in seen:  # several chunks can share one section
            continue
        seen.add(key)
        heading = p.heading.removesuffix(" (cont.)")
        label = p.lesson if heading.lower() in p.lesson.lower() else f"{p.lesson} — {heading}"
        sources.append({"label": label, "url": url})

    if not llm.configured():
        if not hits:
            return {"answer": "I couldn't find that in the lessons. Please ask a group leader.",
                    "sources": [], "crisis": False}
        snippet = hits[0].text[:500]
        return {"answer": f"(AI is not configured yet. Closest lesson section:)\n\n{snippet}",
                "sources": sources, "crisis": False}

    if CHURCH_PATTERN.search(question):
        church = _church_text()
        if church:
            sources.append({"label": "New Covenant Church of God", "url": CHURCH_URL})
    else:
        church = ""

    # No excerpt match: still let the model judge scope (off-topic gets a sarcastic redirect).
    context = ("\n\n".join(f"[{p.lesson} - {p.heading}]\n{p.text[:1500]}" for p in hits)
               or "(no matching lesson excerpts)")
    if church:
        context += f"\n\n[Church information]\n{church}"
    try:
        text = llm.complete(
            SYSTEM_PROMPT.format(app=settings.app_name, church=settings.church_name),
            f"Lesson excerpts:\n{context}\n\nQuestion: {question}", max_tokens=500)
        return {"answer": text or "Sorry, I couldn't put an answer together.",
                "sources": sources, "crisis": False}
    except Exception:  # noqa: BLE001
        log.exception("AI call failed")
        return {"answer": "Sorry, the question helper is unavailable right now. Please try again "
                          "later or ask a group leader.", "sources": [], "crisis": False}


def diagnose() -> dict:
    """Leader-only check of the AI question box: is a key set, and does a tiny live call work?"""
    info = {"key_set": llm.configured(), "provider": llm.provider() or "none", "model": llm.model_name(),
            "ok": False, "detail": ""}
    if not info["key_set"]:
        info["detail"] = ("No API key. Set ANTHROPIC_API_KEY (or OPENR_API_KEY) in Render's Environment "
                          "tab, then redeploy.")
        return info
    try:
        llm.complete("Reply with one word.", "Say OK.", max_tokens=10)
        info["ok"] = True
        info["detail"] = "Working: the AI answered."
    except llm.LLMError as exc:
        hint = {0: "The site could not reach the AI service.",
                401: "The key was rejected. Check it was pasted whole and is still active.",
                402: "The account is out of credits.",
                403: "The key is not allowed to use this model or feature.",
                404: "The provider does not know that model name. Check ANTHROPIC_MODEL (or OPNR_MODEL).",
                429: "The provider is rate limiting this key."}.get(exc.status, "")
        info["detail"] = f"The provider returned {exc.status or 'no response'}. {hint} Provider said: {exc.detail}"
    return info
