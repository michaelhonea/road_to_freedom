# Setup (run it on your PC first)

## 1. Install
```
cd road_to_freedom
python -m venv .venv
.venv\Scripts\activate          # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # Mac/Linux: cp .env.example .env
```
Edit `.env`: set `ADMIN_PASSWORD` and `SECRET_KEY`. Add `OPENR_API_KEY` (an OpenRouter key) to turn on the AI answers (default model is `anthropic/claude-haiku-4.5`, cheap; override with `OPNR_MODEL`). Leave `SMS_DRY_RUN=true`.

## 2. Run
```
python main.py
```
Open http://127.0.0.1:8000. Leader login is at `/admin/login`.

## 3. First-time tasks
1. Admin > Members: add a group (e.g. "Thursday Night") and yourself as a member.
2. Admin > Daily Notes: add a note for today, then Admin > Send Text to test. In dry-run mode nothing is actually texted; check Admin > Message Log.
3. Admin > Meetings: add a meeting with a reminder time.
4. Visit `/ask` and try a question about the sample lessons.

## 4. The resource library (already imported)
The free Celebrate Recovery downloads are already built into this site:
- `/lessons`: all 25 lessons as web pages (text from the Leader's Guide) plus each lesson's notes PDF
- `/resources`: the 8 Principles, 12 Steps, inventory sheets, group guidelines, pamphlets, and one combined PDF of all lesson notes
- The AI question box answers from these lessons, the 8 Principles, 12 Steps, and Step Study Assignments

Files live in `src/static/resources/`, lesson text in `src/content/lessons/`, and the index in `src/content/resources.json`.

### Updating when Celebrate Recovery posts new versions
Download and unzip the new files from https://celebraterecovery.com/free-resources/, then:
```
pip install pypdf reportlab
python -m src.tools.import_resources --leader "<Lessons-from-Leaders-Guide folder>" --inserts "<Bulletin-Inserts folder>" --ministry "<MinistryDocs folder>" --pamphlets "<Issue-Pamphlets folder>"
```
This needs `pandoc` and `pdftotext` (poppler) installed. It replaces the imported lessons and files. Then commit and push to GitHub. (The admin "Reload lesson files" button reloads the lesson text and search index without restarting.)

### Adding your own Road to Freedom lessons
Add Markdown files to `src/content/lessons/` (one `# Title`, sections as `## Heading`). They are searchable by the AI box right away. Note: the importer clears that folder, so keep your own lessons in `src/content/lessons/` only after running an import, or back them up first.

## 5. Optional: your own PDF workbook
`python -m src.tools.build_pdf` (needs `pip install weasyprint`) builds one PDF from all Markdown lessons in `src/content/lessons/`. Output: `build/Road_to_Freedom_Workbook.pdf`.

## Credit and permission
These materials come from Celebrate Recovery's free resources page, which asks ministries to use only its approved versions. The files are shown unmodified with credit on each page. The page states no license terms, so email Celebrate Recovery to confirm you may host them on your ministry's site.

## Troubleshooting
- Port busy: change the port in `main.py`.
- No AI answers: confirm `OPENR_API_KEY` is set and the server log does not show an OpenRouter error; without it the box shows the closest lesson text only.
- Texts not sending: check `SMS_DRY_RUN`, the Message Log status column, and that the member is opted in.

## Email (Gmail)
1. On the Gmail account that will send, turn on 2-Step Verification, then create an App Password at myaccount.google.com/apppasswords (name it "Road to Freedom").
2. In Render, open the service, then Environment, and set `SMTP_USER` (the Gmail address), `SMTP_PASSWORD` (the 16-character app password, no spaces) and optionally `EMAIL_FROM` and `EMAIL_REPLY_TO`.
3. Leave `EMAIL_DRY_RUN=true` first. Add a member with an email and check, then watch Logs for `[EMAIL DRY RUN]` lines. When it looks right, set `EMAIL_DRY_RUN=false` and use Admin, Broadcast to send a test.
4. Only members who tick the email consent box get email. Gmail allows roughly 500 messages per day, far more than needed.

## Recording a meeting (leaders only)

Admin > **Record Meeting**. Press Start, let the screen stay awake, press Stop, fix the transcript, then **Save and summarize**.

- While recording, the words appear on screen as people speak, with a mic level bar so you can see it is hearing the room. **Full screen captions** shows large text you can put on a projector or TV (connect the laptop and press the button).
- The live transcript uses the browser's built-in speech recognition. Chrome or Edge work best; Chrome sends the audio to Google to transcribe it. It is free but rough, so read it before saving. The audio keeps recording even if the live transcript drops out.
- The AI summary uses the same `OPENR_API_KEY` as the question box. It is told to leave out names and anything shared during open share. It also drafts a short daily text you can edit and schedule.
- Transcripts and summaries are stored in the database. Audio files go in `RECORDINGS_DIR` (default `data/recordings`, capped by `MAX_RECORDING_MB`, default 200). A host with no persistent disk erases that folder on every redeploy or restart, so use the **Download a copy of the audio** link after each meeting, or attach a Render disk and point `RECORDINGS_DIR` at its mount path.

### Community Notes

When a recording is saved from the recorder, its AI summary is posted automatically to the public `/community-notes` page (linked in the site menu). Only the summary is public, never the transcript or audio. Right after saving, read the summary on the recording page; you can edit it (**Update Community Notes**) or take it down any time. Regenerating a summary later never re-posts a note you took down.

To require a manual **Post** press instead, set `COMMUNITY_NOTES_AUTO_POST=false` in Render.

### Member recording

Members can record too at `/record`, behind a shared code. Set `MEMBER_RECORD_CODE` in Render (Environment), then give members the code in person (do not text it). Their recordings are summarized and posted to Community Notes the same way as a leader's, and show as "member" in **Admin > Record Meeting**, where a leader can edit the summary, take it down, or delete the recording. If `MEMBER_RECORD_CODE` is empty, member recording is off. To limit abuse, each device gets 10 code tries and 6 saved recordings per hour.

## If the question box does not work

Log in as a leader and open **Admin > AI Check**. It makes one tiny live request and tells you why it failed: no API key, key rejected, out of OpenRouter credits, or an unknown model name. The site uses `ANTHROPIC_API_KEY` (and optional `ANTHROPIC_MODEL`, default `claude-haiku-4-5`) from Render > Environment. If there is no Anthropic key it falls back to OpenRouter (`OPENR_API_KEY`, `OPNR_MODEL`).

## Church information in the question box

`src/content/church/new-covenant.md` holds facts copied from newcovenantcog.com (service times, address, staff, social links). When a question looks like it is about the church, the box adds this file to what the AI reads and links to the church site. To update it, edit that file (or ask Claude to re-scrape the site) and push.
