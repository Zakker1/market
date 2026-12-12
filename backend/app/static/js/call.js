/* Calls in a chat without phone numbers (modules/calls.py): WebRTC audio between the two browsers.
   The server only relays the connection messages; it polls every 1.5 s while the chat is open. */
(() => {
  const btn = document.querySelector("[data-call]");
  const bar = document.querySelector("[data-callbar]");
  if (!btn || !bar || !window.RTCPeerConnection) return;
  const id = btn.dataset.call;
  const state = bar.querySelector("[data-call-state]");
  const accept = bar.querySelector("[data-call-accept]");
  const hangup = bar.querySelector("[data-call-hangup]");
  const audio = bar.querySelector("[data-call-audio]");
  const t = (k) => bar.dataset["t" + k];
  let pc = null, mic = null, after = 0, ice = null, pendingOffer = null, queued = [];

  const send = (kind, data) => fetch(`/chats/${id}/call`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, data }),
  });
  const show = (text, incoming) => { bar.hidden = false; state.textContent = text; accept.hidden = !incoming; };

  const cleanup = (text) => {
    if (pc) pc.close();
    if (mic) mic.getTracks().forEach((tr) => tr.stop());
    pc = mic = pendingOffer = null;
    queued = [];
    accept.hidden = true;
    state.textContent = text || t("Ended");
    setTimeout(() => { if (!pc) bar.hidden = true; }, 2500);
  };

  const connect = async () => {
    try {
      mic = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      show(t("Nomic"));
      return false;
    }
    pc = new RTCPeerConnection({ iceServers: (ice && ice.iceServers) || [], iceTransportPolicy: ice && ice.relay_only ? "relay" : "all" });
    mic.getTracks().forEach((tr) => pc.addTrack(tr, mic));
    pc.onicecandidate = (e) => { if (e.candidate) send("candidate", e.candidate.toJSON()); };
    pc.ontrack = (e) => { audio.srcObject = e.streams[0]; };
    pc.onconnectionstatechange = () => {
      if (pc && pc.connectionState === "connected") show(t("Talk"));
      if (pc && ["failed", "closed"].includes(pc.connectionState)) cleanup();
    };
    return true;
  };

  const flush = async () => {
    for (const c of queued) await pc.addIceCandidate(c).catch(() => {});
    queued = [];
  };

  btn.addEventListener("click", async () => {
    if (pc) return;
    show(t("Calling"));
    if (!(await connect())) return;
    await pc.setLocalDescription(await pc.createOffer());
    send("offer", pc.localDescription.toJSON());
  });

  accept.addEventListener("click", async () => {
    if (!pendingOffer || pc) return;
    const offer = pendingOffer;
    pendingOffer = null;
    if (!(await connect())) { send("hangup"); return; }
    await pc.setRemoteDescription(offer);
    await flush();
    await pc.setLocalDescription(await pc.createAnswer());
    send("answer", pc.localDescription.toJSON());
    show(t("Talk"));
  });

  hangup.addEventListener("click", () => { send("hangup"); cleanup(); });

  const poll = async () => {
    try {
      const r = await fetch(`/chats/${id}/call?after=${after}`, { headers: { Accept: "application/json" } });
      if (r.ok) {
        const body = await r.json();
        ice = body.ice;
        for (const s of body.signals) {
          after = Math.max(after, s.id);
          if (s.kind === "offer") {
            if (pc) { send("busy"); continue; }
            pendingOffer = s.data;
            show(t("Incoming"), true);
          } else if (s.kind === "answer" && pc) {
            await pc.setRemoteDescription(s.data);
            await flush();
          } else if (s.kind === "candidate") {
            if (pc && pc.remoteDescription) await pc.addIceCandidate(s.data).catch(() => {});
            else queued.push(s.data);
          } else if (s.kind === "busy") {
            cleanup(t("Busy"));
          } else if (s.kind === "hangup") {
            cleanup();
          }
        }
      }
    } catch (e) { /* offline for a moment: try again */ }
    setTimeout(poll, document.hidden && !pc ? 5000 : 1500);
  };
  // Skip signals older than this page; an offer still waiting is shown.
  fetch(`/chats/${id}/call?after=0`).then((r) => r.json()).then((b) => {
    ice = b.ice;
    const last = b.signals[b.signals.length - 1];
    if (last && last.kind === "offer") after = last.id - 1;
    else if (last) after = last.id;
  }).finally(poll);
})();
