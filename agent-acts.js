// Shared by the panel, the screenshot strip and the Reply window (agent-panel.pyw puts it into the first two, the
// Reply window loads it with a <script src>): what "Report a Bug" needs from each page.
//  1. The last actions: which control was pressed, which key, which error was shown, handed to agent-panel.pyw
//     (api.act), which keeps the last 50 in a ring (agent-panel-report.py). Never typed text: a key is noted only
//     when it is a named key (Enter, Escape, an arrow...) or a shortcut with Ctrl, Alt or the Windows key; a
//     control's label goes along only for agent-panel-report.py to keep it when it is one of our own fixed strings.
//  2. __cpMask(): where the page draws anything that may be the user's data, for the report's picture of this
//     window: every text with its rectangles (agent-panel-report.py keeps readable only our own fixed strings, so a
//     forgotten element is covered, not shown), and the boxes always covered (fields, pictures, canvases, frames,
//     any background picture that is not the mascot). It only reads the page: nothing on screen changes.
(() => {
  if (window.__cpActs) return;
  window.__cpActs = true;
  const api = () => window.pywebview && window.pywebview.api;
  const send = (kind, what) => {
    try { const a = api(); if (a && a.act) a.act(kind, what); } catch (e) {}
  };
  const label = el => {
    const l = el.getAttribute("aria-label") || el.dataset.full || el.getAttribute("title") || "";
    return (l || (el.children.length <= 2 ? el.textContent : "") || "").replace(/\s+/g, " ").trim().slice(0, 80);
  };
  // the control: tag, id, its own data key and first two classes; never the text of what it shows
  const control = t => {
    const el = t && t.closest && (t.closest("button, a, [role=button], [role=tab], [role=switch], [role=menuitem], input, textarea, select, summary, label, [data-a], [data-k], [data-key]") || t.closest("[id], [class]"));
    if (!el) return null;
    const cls = [...el.classList].filter(c => /^[\w-]{1,24}$/.test(c)).slice(0, 2);
    const key = el.dataset.a || el.dataset.k || el.dataset.key || "";
    return {tag: el.tagName.toLowerCase(), id: el.id || "", cls, key: /^[\w:.-]{1,32}$/.test(key) ? key : "",
            label: label(el)};
  };
  addEventListener("click", e => { const c = control(e.target); if (c) send("click", c); }, true);
  addEventListener("contextmenu", e => { const c = control(e.target); if (c) send("right-click", c); }, true);
  const NAMED = /^(Enter|Escape|Tab|Backspace|Delete|Insert|Home|End|PageUp|PageDown|Arrow(Up|Down|Left|Right)|F\d{1,2})$/;
  addEventListener("keydown", e => {
    if (e.repeat || ["Control", "Alt", "Shift", "Meta"].includes(e.key)) return;
    const mod = e.ctrlKey || e.altKey || e.metaKey;
    if (!NAMED.test(e.key) && !mod) return;  // a character typed is the user's text: never noted
    const k = NAMED.test(e.key) ? e.key : e.key.length === 1 ? e.key.toUpperCase() : "";
    if (!k) return;
    const name = (e.ctrlKey ? "Ctrl+" : "") + (e.altKey ? "Alt+" : "") + (e.metaKey ? "Win+" : "") + (e.shiftKey ? "Shift+" : "") + k;
    const c = control(e.target);
    send("key", {key: name, tag: c ? c.tag : "", id: c ? c.id : "", cls: c ? c.cls : [], key2: c ? c.key : "", label: ""});
  }, true);
  addEventListener("error", e => send("error", {message: String(e.message || "error").slice(0, 300), line: e.lineno || 0}));
  addEventListener("unhandledrejection", e => send("error", {message: String((e.reason && e.reason.message) || e.reason || "rejected").slice(0, 300), line: 0}));
  // an error line shown to the user (role="alert", or an element styled .err): its words, masked by the panel
  const seen = new WeakMap();
  const shownError = el => {
    const t = (el.textContent || "").replace(/\s+/g, " ").trim();
    if (!t || seen.get(el) === t) return;
    seen.set(el, t);
    send("shown", {message: t.slice(0, 300), id: el.id || "", cls: [...el.classList].slice(0, 2)});
  };
  const watch = () => new MutationObserver(ms => {
    for (const m of ms) {
      const el = m.target.nodeType === 1 ? m.target : m.target.parentElement;
      const a = el && el.closest && el.closest('[role="alert"], .err');
      if (a) shownError(a);
    }
  }).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["class"]});
  if (document.body) watch(); else addEventListener("DOMContentLoaded", watch);

  // ----- the mask: CSS pixels of the viewport, clipped to it -----
  const COVER = "input, textarea, select, [contenteditable]:not([contenteditable=false]), img, picture, canvas, video, iframe, object, embed";
  window.__cpMask = () => {
    const vw = innerWidth, vh = innerHeight;
    const clip = r => {
      const x = Math.max(0, r.left), y = Math.max(0, r.top), x2 = Math.min(vw, r.right), y2 = Math.min(vh, r.bottom);
      return x2 > x && y2 > y ? [x, y, x2 - x, y2 - y] : null;
    };
    const texts = [], boxes = [];
    const range = document.createRange();
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const t = n.nodeValue.replace(/\s+/g, " ").trim();
      const p = n.parentElement;
      if (!t || !p || p.closest("script, style, template, noscript")) continue;
      range.selectNodeContents(n);
      const rs = [...range.getClientRects()].map(clip).filter(Boolean);
      if (rs.length) texts.push([t, rs]);
    }
    for (const el of document.querySelectorAll(COVER)) {
      const r = clip(el.getBoundingClientRect());
      if (r) boxes.push(r);
    }
    // background pictures: the mascot's strips (window.MASCOT, our own) stay; any other is covered
    const ours = new Set(Object.values(window.MASCOT || {}).map(s => `url("${s}")`));
    for (const el of document.body.getElementsByTagName("*")) {
      const bg = getComputedStyle(el).backgroundImage;
      if (!bg || bg === "none" || !bg.includes("url(") || ours.has(bg)) continue;
      const r = clip(el.getBoundingClientRect());
      if (r) boxes.push(r);
    }
    return {iw: vw, ih: vh, dpr: devicePixelRatio, texts, boxes};
  };
})();
