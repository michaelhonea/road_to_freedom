/* Meeting recorder: MediaRecorder for audio + the browser's speech recognition for a live transcript.
   The audio is the safety net: it keeps recording even if live transcription drops out. */
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var root = $("rec");
  if (!root) return;

  var MEMBER = root.dataset.mode === "member";
  var SAVE_URL = root.dataset.saveUrl || "/admin/recordings/save";
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var canRecord = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);

  var startBtn = $("rec-start"), pauseBtn = $("rec-pause"), stopBtn = $("rec-stop");
  var statusEl = $("rec-status"), timeEl = $("rec-time"), dot = $("rec-dot");
  var liveBox = $("rec-live"), finalEl = $("rec-final"), interimEl = $("rec-interim");
  var review = $("rec-review");
  var meter = $("rec-meter"), level = $("rec-level"), fullBtn = $("rec-full"), audioCtx = null, meterRaf = 0;

  var stream, recorder, recognition, chunks = [], mime = "";
  var finalText = "", state = "idle";           // idle | recording | paused | stopped
  var elapsedMs = 0, tickStart = 0, timer = null, wakeLock = null;
  var srFailures = 0, blob = null, blobUrl = null;

  if (!canRecord) {
    var u = $("rec-unsupported");
    u.textContent = "This browser cannot record audio here. Use Chrome, Edge, or Safari over https.";
    u.hidden = false; startBtn.disabled = true; return;
  }
  var NO_SR = "Live transcript is not available in this browser. Audio is still being recorded; use Chrome or Edge on a laptop or Android phone to see words appear here.";
  if (!SR) setStatus(NO_SR);

  function setStatus(t) { statusEl.textContent = t; }
  function fmt(ms) {
    var s = Math.floor(ms / 1000), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    return (h ? h + ":" : "") + pad(m) + ":" + pad(s % 60);
  }
  function elapsed() { return elapsedMs + (state === "recording" ? Date.now() - tickStart : 0); }
  function tick() { timeEl.textContent = fmt(elapsed()); }

  function pickMime() {
    var opts = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    for (var i = 0; i < opts.length; i++) if (MediaRecorder.isTypeSupported(opts[i])) return opts[i];
    return "";
  }

  // ----- live transcript -----
  function startRecognition() {
    if (!SR || state !== "recording") return;
    recognition = new SR();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = "en-US";
    recognition.onresult = function (e) {
      var interim = "";
      for (var i = e.resultIndex; i < e.results.length; i++) {
        var t = e.results[i][0].transcript;
        if (e.results[i].isFinal) { finalText += (finalText && !/\s$/.test(finalText) ? " " : "") + t.trim() + "\n"; srFailures = 0; }
        else interim += t;
      }
      finalEl.textContent = finalText;
      interimEl.textContent = interim;
      liveBox.scrollTop = liveBox.scrollHeight;
    };
    recognition.onerror = function (e) {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        srFailures = 99; setStatus("Live transcript blocked by the browser. Audio is still recording.");
      } else if (e.error === "network") {
        srFailures++; setStatus("Live transcript lost its connection. Audio is still recording.");
      }
    };
    recognition.onend = function () {
      interimEl.textContent = "";
      // Chrome ends recognition every minute or so; restart while still recording.
      if (state === "recording" && srFailures < 6) setTimeout(startRecognition, 300 + srFailures * 700);
    };
    try { recognition.start(); } catch (err) { /* already started */ }
  }
  function stopRecognition() {
    if (recognition) { recognition.onend = null; try { recognition.stop(); } catch (e) {} recognition = null; }
    interimEl.textContent = "";
  }

  async function keepAwake() {
    try { if ("wakeLock" in navigator) wakeLock = await navigator.wakeLock.request("screen"); } catch (e) {}
  }
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && state === "recording") keepAwake();
  });
  window.addEventListener("beforeunload", function (e) {
    if (state === "recording" || state === "paused" || (state === "stopped" && !$("rec-review").dataset.saved)) {
      e.preventDefault(); e.returnValue = "";
    }
  });

  // ----- mic level meter (shows the mic is really hearing the room) -----
  function startMeter() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AC();
      var an = audioCtx.createAnalyser(); an.fftSize = 512;
      audioCtx.createMediaStreamSource(stream).connect(an);
      var buf = new Uint8Array(an.fftSize);
      (function loop() {
        an.getByteTimeDomainData(buf);
        var peak = 0; for (var i = 0; i < buf.length; i++) peak = Math.max(peak, Math.abs(buf[i] - 128));
        level.style.width = Math.min(100, Math.round(peak / 64 * 100)) + "%";
        meterRaf = requestAnimationFrame(loop);
      })();
    } catch (e) { meter.hidden = true; }
  }
  function stopMeter() {
    cancelAnimationFrame(meterRaf);
    if (audioCtx) { try { audioCtx.close(); } catch (e) {} audioCtx = null; }
    level.style.width = "0";
  }
  fullBtn.onclick = function () {
    if (document.fullscreenElement) { document.exitFullscreen(); return; }
    if (liveBox.requestFullscreen) liveBox.requestFullscreen();
  };
  document.addEventListener("fullscreenchange", function () {
    fullBtn.textContent = document.fullscreenElement ? "Exit full screen" : "Full screen captions";
    liveBox.scrollTop = liveBox.scrollHeight;
  });

  // ----- controls -----
  startBtn.onclick = async function () {
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (err) {
      setStatus("Microphone blocked. Allow microphone access for this site, then try again."); return;
    }
    mime = pickMime();
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : undefined);
    mime = recorder.mimeType || mime || "audio/webm";
    chunks = []; finalText = ""; elapsedMs = 0; srFailures = 0; blob = null;
    recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
    recorder.onstop = onRecorderStopped;
    recorder.start(10000);                       // a chunk every 10 s keeps memory steady
    state = "recording"; tickStart = Date.now();
    timer = setInterval(tick, 500);
    startBtn.hidden = true; pauseBtn.hidden = false; stopBtn.hidden = false; pauseBtn.textContent = "Pause";
    review.hidden = true; liveBox.hidden = false; meter.hidden = false;
    finalEl.textContent = SR ? "" : NO_SR; interimEl.textContent = "";
    startMeter();
    dot.classList.add("on"); setStatus("Recording…");
    keepAwake(); startRecognition();
  };

  pauseBtn.onclick = function () {
    if (state === "recording") {
      elapsedMs += Date.now() - tickStart; state = "paused";
      recorder.pause(); stopRecognition(); dot.classList.remove("on");
      pauseBtn.textContent = "Resume"; setStatus("Paused.");
    } else if (state === "paused") {
      state = "recording"; tickStart = Date.now();
      recorder.resume(); dot.classList.add("on"); startRecognition();
      pauseBtn.textContent = "Pause"; setStatus("Recording…");
    }
  };

  stopBtn.onclick = function () {
    if (state !== "recording" && state !== "paused") return;
    if (state === "recording") elapsedMs += Date.now() - tickStart;
    state = "stopped";
    clearInterval(timer); tick();
    stopRecognition();
    if (recorder.state !== "inactive") recorder.stop();
    stream.getTracks().forEach(function (t) { t.stop(); });
    if (wakeLock) { try { wakeLock.release(); } catch (e) {} wakeLock = null; }
    dot.classList.remove("on"); stopMeter(); meter.hidden = true;
    if (document.fullscreenElement) document.exitFullscreen();
    pauseBtn.hidden = true; stopBtn.hidden = true; startBtn.hidden = false; startBtn.textContent = "Record another";
    setStatus("Stopped. Review below, then save.");
  };

  function onRecorderStopped() {
    blob = new Blob(chunks, { type: mime });
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    blobUrl = URL.createObjectURL(blob);
    var d = new Date(), today = root.dataset.today;
    $("rec-audio").src = blobUrl;
    var dl = $("rec-download");
    dl.href = blobUrl; dl.download = today + "-meeting." + (/mp4/.test(mime) ? "m4a" : /ogg/.test(mime) ? "ogg" : "webm");
    $("rec-title").value = "Sunday meeting, " + d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
    $("rec-date").value = today;
    $("rec-text").value = finalText.trim();
    $("rec-save-status").textContent = "";
    $("rec-save").disabled = false;
    delete review.dataset.saved;
    review.hidden = false; liveBox.hidden = true;
    review.scrollIntoView({ behavior: "smooth" });
  }

  review.onsubmit = async function (ev) {
    ev.preventDefault();
    var btn = $("rec-save"), st = $("rec-save-status");
    btn.disabled = true; st.textContent = "Uploading…";
    var fd = new FormData();
    fd.append("title", $("rec-title").value);
    fd.append("recorded_on", $("rec-date").value);
    fd.append("duration", String(Math.round(elapsedMs / 1000)));
    fd.append("transcript", $("rec-text").value);
    fd.append("audio_mime", mime);
    if (blob && blob.size) fd.append("audio", blob, "meeting." + (/mp4/.test(mime) ? "m4a" : "webm"));
    try {
      var r = await fetch(SAVE_URL, { method: "POST", body: fd, credentials: "same-origin" });
      var data = await r.json().catch(function () { return {}; });
      if (!r.ok) throw new Error(data.error || ("Upload failed (" + r.status + ")."));
      review.dataset.saved = "1";
      if (MEMBER) {
        review.hidden = true;
        setStatus(data.posted ? "Saved and posted to Community Notes. Thank you! A leader can fix or remove it."
                              : "Saved. Thank you! A leader will finish the summary.");
        return;
      }
      if ($("rec-text").value.trim().length >= 80) {
        st.textContent = "Saved. Writing the summary…";
        var f2 = new FormData(); f2.append("wants_json", "1"); f2.append("auto_publish", "1");
        var sr = await fetch("/admin/recordings/" + data.id + "/summarize", { method: "POST", body: f2, credentials: "same-origin" });
        var sd = await sr.json().catch(function () { return {}; });
        if (sr.ok && sd.published) { window.location.href = data.url + "?msg=" + encodeURIComponent("Summary posted to Community Notes. Read it over; edit or take it down below if needed."); return; }
        if (!sr.ok) { window.location.href = data.url + "?err=" + encodeURIComponent(sd.error || "The summary could not be made."); return; }
      }
      window.location.href = data.url;
    } catch (err) {
      st.textContent = err.message + " Your recording is still on this screen. Download the audio above, then try Save again.";
      btn.disabled = false;
    }
  };
})();
