const form = document.getElementById("askForm");
const out = document.getElementById("out");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = form.querySelector("button");
  btn.disabled = true;
  out.hidden = false;
  out.textContent = "Looking through the lessons...";
  try {
    const res = await fetch("/api/ask", { method: "POST", body: new FormData(form) });
    let data;
    try { data = await res.json(); }
    catch (e) { data = { answer: "The server had a problem (error " + res.status + "). Please try again in a minute, and tell a leader if it keeps happening.", sources: [] }; }
    out.textContent = data.answer;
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
  } finally {
    btn.disabled = false;
  }
});
