const form = document.getElementById("askForm");
const out = document.getElementById("out");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = form.querySelector("button");
  const box = form.querySelector("textarea");
  const asked = box.value.trim();
  if (!asked) return;
  const body = new FormData(form);  // copy the question first, then clear the box
  form.reset();
  box.focus();
  btn.disabled = true;
  out.hidden = false;
  out.textContent = "Looking through the lessons...";
  try {
    const res = await fetch("/api/ask", { method: "POST", body });
    let data;
    try { data = await res.json(); }
    catch (e) { data = { answer: "The server had a problem (error " + res.status + "). Please try again in a minute, and tell a leader if it keeps happening.", sources: [] }; }
    out.textContent = "";
    const q = document.createElement("div");
    q.className = "small";
    q.textContent = "You asked: " + asked;
    const a = document.createElement("div");
    a.textContent = data.answer;
    out.append(q, a);
    if (data.sources && data.sources.length) {
      const src = document.createElement("div");
      src.className = "small sources";
      src.append("From: ");
      data.sources.forEach((s, i) => {
        const label = typeof s === "string" ? s : s.label;
        const url = typeof s === "string" ? null : s.url;
        if (i) src.append(" | ");
        if (url) {
          const a = document.createElement("a");
          a.href = url;
          a.textContent = label;
          src.append(a);
        } else {
          src.append(label);
        }
      });
      out.appendChild(src);
    }
  } catch (err) {
    out.textContent = "Could not reach the site. Check your connection and try again.";
    box.value = asked;  // put the question back so it is not lost
  } finally {
    btn.disabled = false;
  }
});
