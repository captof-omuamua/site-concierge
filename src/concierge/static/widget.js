/*! site-concierge widget. One script tag, no dependencies, Shadow DOM isolated.
 *  <script src="https://your-host/widget.js" data-site="demo" defer></script>
 *  Optional attributes: data-position="left|right", data-accent="#1E3C6E", data-label="Ask us",
 *                       data-open="true", data-stream="false" (plain JSON instead of streaming),
 *                       data-deeplink="ask"  (reads ?ask=... from the page URL and asks it on load)
 */
(function () {
  "use strict";
  var script = document.currentScript || document.querySelector("script[data-site][src*='widget.js']");
  if (!script || window.__siteConcierge) return;
  var site = script.getAttribute("data-site");
  if (!site) { console.warn("[site-concierge] data-site is required"); return; }
  var host = new URL(script.src, location.href).origin;
  var accent = script.getAttribute("data-accent") || "#1E3C6E";
  var side = script.getAttribute("data-position") === "left" ? "left" : "right";
  var label = script.getAttribute("data-label") || "Ask a question";
  var storeKey = "site-concierge:" + site;

  // Register the fonts on the host page (@font-face does not work from inside a shadow root).
  if (!document.querySelector("link[data-sc-fonts]")) {
    var fl = document.createElement("link");
    fl.rel = "stylesheet"; fl.href = host + "/static/fonts.css"; fl.setAttribute("data-sc-fonts", "");
    document.head.appendChild(fl);
  }

  var CSS = [
    ":host{all:initial}",
    "*,*::before,*::after{box-sizing:border-box}",
    ".w{--ink:#0B1634;--navy:" + accent + ";--slate:#8294A8;--sand:#EBAE7F;--ember:#E76C28;--paper:#F6F3EE;--line:#E1D8C7;--ok:#5E765E;",
    "  position:fixed;" + side + ":20px;bottom:20px;z-index:2147483000;font:400 15px/1.5 Inter,system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:var(--ink);color-scheme:light;-webkit-font-smoothing:antialiased}",
    "button{font:inherit;color:inherit;cursor:pointer}",
    ".fab{display:flex;align-items:center;gap:10px;height:48px;padding:0 20px 0 16px;border:1px solid var(--navy);background:var(--navy);color:#fff;border-radius:24px;font-weight:550;font-size:15px;box-shadow:0 1px 2px rgba(11,22,52,.18),0 8px 24px rgba(11,22,52,.14)}",
    ".fab:hover{background:var(--ink);border-color:var(--ink)}",
    ".fab svg{width:20px;height:20px;flex:none}",
    ".panel{position:absolute;" + side + ":0;bottom:60px;width:392px;max-width:calc(100vw - 24px);height:min(640px,calc(100vh - 110px));display:none;flex-direction:column;background:var(--paper);border:1px solid var(--line);box-shadow:0 2px 4px rgba(11,22,52,.08),0 16px 48px rgba(11,22,52,.18);border-radius:6px;overflow:hidden}",
    ".w.open .panel{display:flex}",
    ".w.open .fab{display:none}",
    ".hd{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;padding:16px 16px 14px 20px;border-bottom:1px solid var(--line);background:#FFFDF9}",
    ".eyebrow{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--slate);font-weight:600}",
    ".title{font-size:16px;font-weight:620;letter-spacing:-.01em;margin-top:2px}",
    ".x{width:32px;height:32px;border:1px solid transparent;background:none;border-radius:4px;display:grid;place-items:center;color:var(--ink)}",
    ".x:hover{border-color:var(--line);background:var(--paper)}",
    ".x svg{width:16px;height:16px}",
    ".log{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:16px}",
    ".m{max-width:92%;font-size:14.5px;line-height:1.55}",
    ".m.u{align-self:flex-end;background:var(--navy);color:#fff;padding:10px 14px;border-radius:6px 6px 2px 6px}",
    ".m.a{align-self:flex-start;background:#FFFDF9;border:1px solid var(--line);padding:12px 14px;border-radius:6px 6px 6px 2px}",
    ".m.a p{margin:0}",
    ".m.a.pending{color:var(--slate)}",
    ".dots{display:inline-block;animation:p 1.4s ease-in-out infinite}",
    "@keyframes p{0%,100%{opacity:.35}50%{opacity:1}}",
    "@media (prefers-reduced-motion:reduce){.dots{animation:none}}",
    "a.cite{display:inline-block;min-width:16px;padding:0 4px;margin:0 1px;font:600 11px/16px 'JetBrains Mono',ui-monospace,Consolas,monospace;color:var(--navy);background:#EEE8DD;border-radius:2px;text-decoration:none;vertical-align:1px}",
    "a.cite:hover,a.cite:focus-visible{background:var(--navy);color:#fff}",
    ".src{margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}",
    ".src .eyebrow{margin-bottom:6px;display:block}",
    ".src a.row{display:flex;gap:8px;align-items:baseline;padding:4px 0;color:var(--navy);text-decoration:none;font-size:13.5px;line-height:1.4}",
    ".src a.row:hover .t{text-decoration:underline}",
    ".src .n{font:600 11px 'JetBrains Mono',ui-monospace,Consolas,monospace;color:var(--slate);flex:none}",
    ".src .h{color:var(--slate)}",
    ".chips{display:flex;flex-wrap:wrap;gap:8px;padding:0 20px 16px}",
    ".chip{border:1px solid var(--line);background:#FFFDF9;border-radius:16px;padding:6px 12px;font-size:13px;color:var(--navy)}",
    ".chip:hover{border-color:var(--navy)}",
    "form.lead{margin-top:12px;padding-top:12px;border-top:1px solid var(--line);display:grid;gap:8px}",
    "form.lead label{font-size:12px;font-weight:600;color:var(--ink);display:grid;gap:4px}",
    "form.lead input{font:inherit;font-size:14px;padding:8px 10px;border:1px solid var(--line);background:#fff;border-radius:3px;color:var(--ink)}",
    "form.lead .hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}",
    "form.lead .row{display:flex;gap:8px;align-items:center}",
    ".btn{border:1px solid var(--navy);background:var(--navy);color:#fff;border-radius:3px;padding:8px 14px;font-weight:550;font-size:14px}",
    ".btn:hover{background:var(--ink)}",
    ".btn[disabled]{opacity:.55;cursor:default}",
    ".fine{font-size:12px;color:var(--slate)}",
    ".err{font-size:12.5px;color:var(--ember)}",
    ".ok{color:var(--ok);font-weight:550}",
    ".ft{border-top:1px solid var(--line);background:#FFFDF9;padding:12px 16px 10px 20px}",
    ".in{display:flex;gap:8px;align-items:flex-end}",
    "textarea{flex:1;resize:none;border:1px solid var(--line);border-radius:4px;background:#fff;padding:9px 12px;font:inherit;font-size:14.5px;line-height:1.4;color:var(--ink);max-height:96px;min-height:40px}",
    "textarea::placeholder{color:var(--slate)}",
    ".send{height:40px;padding:0 16px}",
    ".by{margin-top:8px;font-size:11.5px;color:var(--slate)}",
    "button:focus-visible,a:focus-visible,textarea:focus-visible,input:focus-visible{outline:2px solid var(--ember);outline-offset:2px}",
    "@media (max-width:520px){.w{" + side + ":12px;bottom:12px}.panel{position:fixed;inset:0;width:auto;max-width:none;height:auto;border-radius:0;border:0}textarea,form.lead input{font-size:16px}}"
  ].join("\n");

  var ICON_CHAT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5.5h16v10.5H9.5L5 19.5V16H4z"/></svg>';
  var ICON_X = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13"/></svg>';

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  var state = { cfg: null, conv: null, busy: false, last: "" };
  try { state.conv = sessionStorage.getItem(storeKey); } catch (e) {}

  var rootHost = document.createElement("div");
  rootHost.setAttribute("data-site-concierge", site);
  var shadow = rootHost.attachShadow({ mode: "open" });
  var style = document.createElement("style");
  style.textContent = CSS;
  shadow.appendChild(style);

  var w = el("div", "w");
  var fab = el("button", "fab");
  fab.type = "button";
  fab.setAttribute("aria-haspopup", "dialog");
  fab.setAttribute("aria-expanded", "false");
  fab.innerHTML = ICON_CHAT;
  fab.appendChild(el("span", null, label));

  var panel = el("section", "panel");
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "false");
  panel.setAttribute("aria-label", "Site assistant");
  var hd = el("div", "hd");
  var hdText = el("div");
  hdText.appendChild(el("div", "eyebrow", "Site assistant"));
  var title = el("div", "title", "Ask a question");
  hdText.appendChild(title);
  var closeBtn = el("button", "x");
  closeBtn.type = "button";
  closeBtn.setAttribute("aria-label", "Close assistant");
  closeBtn.innerHTML = ICON_X;
  hd.appendChild(hdText); hd.appendChild(closeBtn);

  var log = el("div", "log");
  log.setAttribute("role", "log");
  log.setAttribute("aria-live", "polite");
  log.setAttribute("aria-label", "Conversation");
  log.tabIndex = 0;
  var chips = el("div", "chips");

  var ft = el("div", "ft");
  var form = el("form", "in");
  var ta = el("textarea");
  ta.rows = 1; ta.maxLength = 500; ta.placeholder = "Type your question";
  ta.setAttribute("aria-label", "Your question");
  var send = el("button", "btn send", "Send");
  send.type = "submit";
  form.appendChild(ta); form.appendChild(send);
  ft.appendChild(form);
  ft.appendChild(el("div", "by", "Answers come from this website only. Check the linked sources."));

  panel.appendChild(hd); panel.appendChild(log); panel.appendChild(chips); panel.appendChild(ft);
  w.appendChild(panel); w.appendChild(fab);
  shadow.appendChild(w);

  // ---------- rendering helpers
  function scrollDown() { log.scrollTop = log.scrollHeight; }

  function renderText(target, text, sources) {
    target.textContent = "";
    var byN = {};
    (sources || []).forEach(function (s) { byN[s.n] = s; });
    var p = el("p");
    text.split(/(\[\d+\])/).forEach(function (part) {
      var m = /^\[(\d+)\]$/.exec(part);
      if (m && byN[m[1]]) {
        var a = el("a", "cite", m[1]);
        a.href = byN[m[1]].url; a.target = "_blank"; a.rel = "noopener";
        a.setAttribute("aria-label", "Source " + m[1] + ": " + byN[m[1]].title);
        p.appendChild(a);
      } else if (part) {
        p.appendChild(document.createTextNode(part));
      }
    });
    target.appendChild(p);
  }

  function renderSources(target, sources) {
    if (!sources || !sources.length) return;
    var box = el("div", "src");
    box.appendChild(el("span", "eyebrow", "Sources"));
    sources.forEach(function (s) {
      var a = el("a", "row");
      a.href = s.url; a.target = "_blank"; a.rel = "noopener";
      a.appendChild(el("span", "n", String(s.n)));
      var t = el("span");
      t.appendChild(el("span", "t", s.title.replace(/\s*\|\s*.*$/, "")));
      var tail = (s.heading || "").split(" > ").pop();
      if (tail) { t.appendChild(el("span", "h", " — " + tail)); }
      a.appendChild(t);
      box.appendChild(a);
    });
    target.appendChild(box);
  }

  function addUser(text) {
    var m = el("div", "m u", text);
    log.appendChild(m); scrollDown();
  }

  function addAssistantShell() {
    var m = el("div", "m a pending");
    var d = el("span", "dots", "Looking through the site…");
    m.appendChild(d);
    log.appendChild(m); scrollDown();
    return m;
  }

  function leadForm(msgEl, question) {
    var f = el("form", "lead");
    f.setAttribute("aria-label", "Leave your contact details");
    var l1 = el("label", null, "Your name"); var n = el("input"); n.type = "text"; n.required = true; n.maxLength = 120; n.autocomplete = "name"; l1.appendChild(n);
    var l2 = el("label", null, "Email"); var em = el("input"); em.type = "email"; em.required = true; em.maxLength = 254; em.autocomplete = "email"; l2.appendChild(em);
    var l3 = el("label", "hp", "Website"); var hp = el("input"); hp.type = "text"; hp.tabIndex = -1; hp.autocomplete = "off"; l3.appendChild(hp);
    var row = el("div", "row");
    var b = el("button", "btn", "Send to the team"); b.type = "submit";
    row.appendChild(b);
    var msg = el("div", "err"); msg.setAttribute("role", "alert");
    f.appendChild(l1); f.appendChild(l2); f.appendChild(l3); f.appendChild(row); f.appendChild(msg);
    f.appendChild(el("div", "fine", "Used only to reply to your question."));
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      b.disabled = true; msg.textContent = "";
      fetch(host + "/api/lead", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site: site, name: n.value, email: em.value, question: question, conversation_id: state.conv, website: hp.value })
      }).then(function (r) {
        if (r.ok) {
          f.textContent = "";
          var ok = el("div", "ok", "Thank you. The team will reply by email.");
          ok.setAttribute("role", "status");
          f.appendChild(ok);
        } else {
          return r.json().then(function (j) { throw new Error(j.detail || "Something went wrong"); });
        }
      }).catch(function (e) {
        b.disabled = false;
        msg.textContent = typeof e.message === "string" && e.message.length < 120 ? e.message : "Could not send. Please try again.";
      });
    });
    msgEl.appendChild(f);
    scrollDown();
    n.focus({ preventScroll: true });
  }

  // ---------- chat
  function parseSSE(buf, onEvent) {
    var idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      var block = buf.slice(0, idx); buf = buf.slice(idx + 2);
      var ev = "message", data = "";
      block.split("\n").forEach(function (line) {
        if (line.indexOf("event:") === 0) ev = line.slice(6).trim();
        else if (line.indexOf("data:") === 0) data += line.slice(5).trim();
      });
      if (data) { try { onEvent(ev, JSON.parse(data)); } catch (e) {} }
    }
    return buf;
  }

  function ask(question, opts) {
    question = (question || "").trim();
    var streaming = !(opts && opts.stream === false) && script.getAttribute("data-stream") !== "false";
    if (!question || state.busy) return Promise.resolve();
    state.busy = true; send.disabled = true; chips.style.display = "none";
    addUser(question);
    var shell = addAssistantShell();
    var text = "", sources = [], started = false;

    function finish(final) {
      shell.classList.remove("pending");
      renderText(shell, final.text || text, final.sources || sources);
      renderSources(shell, final.sources || sources);
      if (final.offer_lead) leadForm(shell, question);
      state.busy = false; send.disabled = false;
      scrollDown();
    }
    function fail() {
      shell.classList.remove("pending");
      shell.textContent = "Sorry, I could not reach the assistant. Please try again, or contact the business directly.";
      state.busy = false; send.disabled = false;
    }

    if (!streaming) {
      return fetch(host + "/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site: site, message: question, conversation_id: state.conv })
      }).then(function (r) {
        if (!r.ok) throw new Error(r.status === 429 ? "rate" : "http " + r.status);
        return r.json();
      }).then(function (d) {
        state.conv = d.conversation_id; try { sessionStorage.setItem(storeKey, state.conv); } catch (e) {}
        finish(d);
      }).catch(function (e) {
        if (e && e.message === "rate") { shell.classList.remove("pending"); shell.textContent = "You are sending messages quickly. Please wait a moment and try again."; state.busy = false; send.disabled = false; }
        else fail();
      });
    }

    return fetch(host + "/api/chat/stream", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ site: site, message: question, conversation_id: state.conv })
    }).then(function (r) {
      if (r.status === 429) { throw new Error("rate"); }
      if (!r.ok || !r.body) throw new Error("http " + r.status);
      var reader = r.body.getReader(), dec = new TextDecoder(), buf = "", done = false;
      function pump() {
        return reader.read().then(function (chunk) {
          if (chunk.done) { if (!done) fail(); return; }
          buf = parseSSE(buf + dec.decode(chunk.value, { stream: true }).replace(/\r\n/g, "\n"), function (ev, d) {
            if (ev === "start") { state.conv = d.conversation_id; try { sessionStorage.setItem(storeKey, state.conv); } catch (e) {} }
            else if (ev === "meta") { sources = d.sources || []; }
            else if (ev === "reset") { text = ""; started = false; }
            else if (ev === "token") {
              text += d.text;
              if (!started) { started = true; shell.classList.remove("pending"); }
              renderText(shell, text, sources);
              scrollDown();
            }
            else if (ev === "done") { done = true; finish(d); }
          });
          return pump();
        });
      }
      return pump();
    }).catch(function (e) {
      if (e && e.message === "rate") {
        shell.classList.remove("pending");
        shell.textContent = "You are sending messages quickly. Please wait a moment and try again.";
        state.busy = false; send.disabled = false;
      } else { fail(); }
    });
  }

  // ---------- open / close
  var lastFocus = null;
  function open() {
    if (w.classList.contains("open")) return;
    lastFocus = document.activeElement;
    w.classList.add("open"); fab.setAttribute("aria-expanded", "true");
    ta.focus({ preventScroll: true });
  }
  function close() {
    w.classList.remove("open"); fab.setAttribute("aria-expanded", "false");
    fab.focus({ preventScroll: true });
  }
  fab.addEventListener("click", open);
  closeBtn.addEventListener("click", close);
  panel.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { e.preventDefault(); close(); return; }
    if (e.key === "Tab") {  // keep focus inside the open panel
      var f = Array.prototype.slice.call(panel.querySelectorAll("button,a[href],textarea,input:not([tabindex='-1'])")).filter(function (x) { return !x.disabled && x.offsetParent !== null; });
      if (!f.length) return;
      var first = f[0], lastEl = f[f.length - 1], active = shadow.activeElement;
      if (e.shiftKey && active === first) { e.preventDefault(); lastEl.focus(); }
      else if (!e.shiftKey && active === lastEl) { e.preventDefault(); first.focus(); }
    }
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var q = ta.value; ta.value = ""; ta.style.height = "";
    ask(q);
  });
  ta.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });
  ta.addEventListener("input", function () {
    ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 96) + "px";
  });

  // ---------- boot
  function boot(cfg) {
    state.cfg = cfg;
    title.textContent = cfg.name;
    panel.setAttribute("aria-label", cfg.name + " assistant");
    var g = el("div", "m a");
    renderText(g, cfg.greeting || ("Hi, ask me anything about " + cfg.name + "."), []);
    log.appendChild(g);
    (cfg.suggestions || []).slice(0, 4).forEach(function (q) {
      var c = el("button", "chip", q); c.type = "button";
      c.addEventListener("click", function () { ask(q); });
      chips.appendChild(c);
    });
    document.body.appendChild(rootHost);
    window.__siteConcierge = { open: open, close: close, ask: function (q) { open(); return ask(q); } };

    var deeplink = script.getAttribute("data-deeplink");
    if (deeplink) {
      var qs = new URLSearchParams(location.search).getAll(deeplink).slice(0, 3);
      if (qs.length) {
        open();
        qs.reduce(function (p, q) { return p.then(function () { return ask(q, { stream: false }); }); }, Promise.resolve());
      }
    }
    if (script.getAttribute("data-open") === "true") open();
  }

  fetch(host + "/api/config?site=" + encodeURIComponent(site))
    .then(function (r) { if (!r.ok) throw new Error("config " + r.status); return r.json(); })
    .then(boot)
    .catch(function (e) { console.warn("[site-concierge] not started:", e.message); });
})();
