/* Page Notes (claude-plus-fa trial, memory/page-notes.md): on a page you are building on this computer, click an
   element, write a note, and Copy hands Claude one text with the page, each element's selector and your note; Send to
   Session pastes the same text into the prompt of the session Field Agents opened it for (the person presses Enter).
   Opened from Field Agents, it keeps a quiet connection to the server that served it (agent-panel-notes.py: /hello,
   /live, /bye, /send), so the panel knows it is open and can close it.
   Started by the bookmark (agent-panel-notes.py bookmark()), or pasted into the DevTools console on a page whose
   security rules block the bookmark's script. Plain JavaScript, no framework, no build step. Everything it draws lives
   in one shadow root, so the page's CSS cannot reach it and its CSS cannot reach the page; it never uses innerHTML
   (pages with Trusted Types refuse it) and styles itself through a constructed style sheet where the browser has one
   (a strict style-src refuses a <style> element). Notes are kept in sessionStorage for this address until Clear. */
(function () {
  "use strict";
  var w = window, d = document, VERSION = 2;
  // the server that served this script (the console's way has none: Copy only)
  var SERVER = (function () { try { return new URL(d.currentScript.src).origin; } catch (e) { return null; } })();
  var LOCAL = /^(localhost|127\.0\.0\.1|\[::1\])$/;
  var KEY = "claude-page-notes:" + location.href.split("#")[0];

  // one plain sentence in the page's corner, for a start that does nothing (the bookmark has the same one)
  function notice(t) {
    var e = d.createElement("div");
    e.textContent = t;
    e.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483647;max-width:360px;padding:10px 14px;" +
      "border-radius:10px;background:rgba(17,24,39,.9);color:#fff;font:13px/1.4 Segoe UI,system-ui,sans-serif;" +
      "box-shadow:0 6px 24px rgba(0,0,0,.25);cursor:pointer";
    e.setAttribute("data-claude-page-notes-notice", "");
    e.onclick = function () { e.remove(); };
    (d.body || d.documentElement).appendChild(e);
    setTimeout(function () { e.remove(); }, 9000);
    return e;
  }

  if (!LOCAL.test(location.hostname)) {
    notice("Page Notes works only on pages served from this computer (localhost).");
    return;
  }
  if (w.__claudePageNotes) { w.__claudePageNotes.show(); return; }
  if (d.querySelector("[data-claude-page-notes]")) {
    notice("Page Notes is already on this page.");
    return;
  }
  // Agentation, which this was inspired by, marks its toolbar with these (its own host element and attributes)
  if (d.querySelector("agentation-toolbar, [data-agentation-root], [data-agentation-toolbar], [data-agentation-portal]")) {
    notice("This page already has the Agentation toolbar, so Page Notes does not start here.");
    return;
  }

  // ----- small helpers -----
  function h(tag, props, kids) {
    var e = d.createElement(tag);
    if (props) for (var k in props) {
      if (k === "text") e.textContent = props[k];
      else if (k === "cls") e.className = props[k];
      else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), props[k]);
      else e.setAttribute(k, props[k]);
    }
    (kids || []).forEach(function (c) { if (c) e.appendChild(c); });
    return e;
  }
  var reduced = w.matchMedia && w.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  // ----- the stable selector: an id, a test id, an aria-label, a name, unique classes, else a short path -----
  var ESC = (w.CSS && CSS.escape) || function (s) { return String(s).replace(/[^\w-]/g, "\\$&"); };
  function unique(sel, el) {
    try { var all = d.querySelectorAll(sel); return all.length === 1 && all[0] === el; } catch (e) { return false; }
  }
  // generated names change on the next build or render (React's :r1:, hashes, long numbers), so they are left out
  function madeUp(s) { return /[:]|^\d|\d{4,}|[0-9a-f]{8,}|^(css|sc|jsx|emotion|svelte|tw)-/i.test(s); }
  function anchor(el) {
    var tag = el.tagName.toLowerCase(), v;
    if (el.id && !madeUp(el.id) && unique("#" + ESC(el.id), el)) return "#" + ESC(el.id);
    var attrs = ["data-testid", "data-test", "data-cy", "data-qa"];
    for (var i = 0; i < attrs.length; i++) {
      v = el.getAttribute(attrs[i]);
      if (v && unique("[" + attrs[i] + '="' + v.replace(/"/g, '\\"') + '"]', el))
        return "[" + attrs[i] + '="' + v.replace(/"/g, '\\"') + '"]';
    }
    v = el.getAttribute("aria-label");
    if (v && unique(tag + '[aria-label="' + v.replace(/"/g, '\\"') + '"]', el))
      return tag + '[aria-label="' + v.replace(/"/g, '\\"') + '"]';
    v = el.getAttribute("name");
    if (v && unique(tag + '[name="' + v.replace(/"/g, '\\"') + '"]', el)) return tag + '[name="' + v.replace(/"/g, '\\"') + '"]';
    var cls = [].slice.call(el.classList).filter(function (c) { return !madeUp(c); }).slice(0, 6);
    for (i = 0; i < cls.length; i++) if (unique(tag + "." + ESC(cls[i]), el)) return tag + "." + ESC(cls[i]);
    for (i = 0; i < cls.length; i++) for (var j = i + 1; j < cls.length; j++)
      if (unique(tag + "." + ESC(cls[i]) + "." + ESC(cls[j]), el)) return tag + "." + ESC(cls[i]) + "." + ESC(cls[j]);
    return null;
  }
  function step(el) {
    var tag = el.tagName.toLowerCase(), p = el.parentElement;
    if (!p) return tag;
    var same = [].filter.call(p.children, function (c) { return c.tagName === el.tagName; });
    return same.length > 1 ? tag + ":nth-of-type(" + (same.indexOf(el) + 1) + ")" : tag;
  }
  function selectorOf(el) {
    var own = anchor(el);
    if (own) return own;
    // else the shortest path up to the nearest ancestor that has an anchor of its own, or to body
    var path = [step(el)];
    if (unique(path[0], el)) return path[0];
    for (var cur = el.parentElement, depth = 0; cur && cur !== d.documentElement && depth < 8;
         cur = cur.parentElement, depth++) {
      var a = cur === d.body ? "body" : anchor(cur);
      path.unshift(a || step(cur));
      var sel = path.join(" > ");
      if (unique(sel, el) || a) return sel;
    }
    return path.join(" > ");
  }
  function textOf(el) {
    var t = "";
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) t = el.value || el.getAttribute("placeholder") || "";
    else if (el.tagName === "IMG") t = el.getAttribute("alt") || "";
    else t = (el.innerText || el.textContent || "").slice(0, 400);
    t = t.replace(/\s+/g, " ").trim();
    return t.length > 80 ? t.slice(0, 79) + "…" : t;
  }
  function boxOf(el) {
    var r = el.getBoundingClientRect();
    return {w: Math.round(r.width), h: Math.round(r.height), x: Math.round(r.left + w.scrollX), y: Math.round(r.top + w.scrollY)};
  }

  // ----- the notes, kept for this address -----
  var notes = [];
  function save() {
    try {
      if (notes.length) sessionStorage.setItem(KEY, JSON.stringify(notes.map(function (n) {
        return {selector: n.selector, note: n.note, tag: n.tag, text: n.text, w: n.w, h: n.h, x: n.x, y: n.y};
      })));
      else sessionStorage.removeItem(KEY);
    } catch (e) { /* storage refused: the notes live as long as the page */ }
  }
  function load() {
    try {
      var got = JSON.parse(sessionStorage.getItem(KEY) || "[]");
      if (Array.isArray(got)) notes = got.filter(function (n) { return n && n.selector && typeof n.note === "string"; });
    } catch (e) { notes = []; }
    notes.forEach(function (n) { n.el = find(n.selector); });
  }
  function find(sel) { try { return d.querySelector(sel); } catch (e) { return null; } }

  // ----- the text for Claude -----
  function text() {
    var out = ["Page notes for Claude (" + notes.length + ")", "Page: " + location.href,
      "Viewport: " + w.innerWidth + " × " + w.innerHeight + " px", ""];
    notes.forEach(function (n, i) {
      var el = n.el && n.el.isConnected ? n.el : find(n.selector);
      if (el) { var b = boxOf(el); n.w = b.w; n.h = b.h; n.x = b.x; n.y = b.y; n.text = textOf(el); }
      out.push((i + 1) + ". Selector: " + n.selector);
      out.push("   Element: <" + n.tag + ">" + (n.text ? ' "' + n.text + '"' : "") + (el ? "" : " (not on the page now)"));
      out.push("   Size and position: " + n.w + " × " + n.h + " px at x " + n.x + ", y " + n.y + " (page)");
      out.push("   Note: " + n.note.replace(/\n/g, "\n         "));
      out.push("");
    });
    return out.join("\n").replace(/\n+$/, "\n");
  }

  // ----- the shadow root and its look -----
  var host = d.createElement("claude-page-notes");
  host.setAttribute("data-claude-page-notes", "");
  host.style.cssText = "all:initial;position:fixed;left:0;top:0;width:0;height:0;z-index:2147483647";
  var root = host.attachShadow({mode: "open"});
  var CSS_TEXT = [
    ":host{all:initial}",
    "*{box-sizing:border-box}",
    ".ui{font:12px/1.35 'Segoe UI',system-ui,-apple-system,sans-serif;color:#1b2233;-webkit-font-smoothing:antialiased}",
    ".bar{position:fixed;right:16px;bottom:16px;display:flex;align-items:center;gap:2px;padding:4px;background:#fff;",
    "border:1px solid #e1e4ea;border-radius:12px;box-shadow:0 6px 24px rgba(10,26,64,.16);animation:in .16s ease-out}",
    ".brand{padding:0 8px 0 8px;font-weight:600;white-space:nowrap}",
    "button{font:inherit;color:inherit;border:0;background:none;height:28px;padding:0 10px;border-radius:8px;",
    "cursor:pointer;display:inline-flex;align-items:center;gap:6px;white-space:nowrap;transition:background .12s}",
    "button:hover{background:#f1f3f7}",
    "button:active{transform:scale(.97)}",
    "button:focus-visible{outline:2px solid #2f6fed;outline-offset:1px}",
    "button[aria-pressed=true]{background:#2f6fed;color:#fff}",
    ".n{min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:#e8edf8;color:#2f4f9e;font-size:11px;",
    "font-weight:600;display:inline-grid;place-items:center}",
    ".x{width:28px;padding:0;justify-content:center;color:#6b7280}",
    ".yes{background:#2f6fed;color:#fff}.yes:hover{background:#2a62d4}",
    ".say{position:fixed;right:16px;bottom:58px;max-width:340px;padding:6px 10px;border-radius:8px;",
    "background:rgba(17,24,39,.85);color:#fff;font-size:12px;animation:in .16s ease-out}",
    ".say:empty{display:none}",
    ".say.err{background:rgba(153,27,27,.92)}",
    "button[aria-disabled=true]{color:#9aa1ad}",
    "button[aria-disabled=true]:hover{background:none}",
    ".send{color:#2f6fed;font-weight:600}",
    ".pick{position:fixed;right:16px;bottom:58px;min-width:200px;max-width:340px;padding:4px;background:#fff;",
    "border:1px solid #e1e4ea;border-radius:12px;box-shadow:0 6px 24px rgba(10,26,64,.18);animation:in .14s ease-out}",
    ".pick .ph{padding:4px 8px 6px;color:#6b7280;font-size:11px}",
    ".pick button{display:flex;width:100%;overflow:hidden;text-overflow:ellipsis}",
    ".pick button span{overflow:hidden;text-overflow:ellipsis}",
    ".catch{position:fixed;left:0;top:0;width:100vw;height:100vh;cursor:crosshair;background:transparent}",
    ".outline{position:fixed;border:2px solid #2f6fed;background:rgba(47,111,237,.08);border-radius:4px;",
    "pointer-events:none;transition:left .06s,top .06s,width .06s,height .06s}",
    ".outline.held{background:rgba(47,111,237,.14)}",
    ".tag{position:fixed;max-width:320px;padding:2px 6px;border-radius:6px;background:#2f6fed;color:#fff;font-size:11px;",
    "white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}",
    ".mk{position:fixed;width:22px;height:22px;margin:-11px 0 0 -11px;padding:0;border-radius:50%;background:#2f6fed;",
    "color:#fff;border:2px solid #fff;font-size:11px;font-weight:700;justify-content:center;",
    "box-shadow:0 1px 4px rgba(0,0,0,.3)}",
    ".mk.new{animation:pop .16s ease-out}",
    ".mk:hover{background:#2a62d4}",
    ".box{position:fixed;width:300px;padding:10px;background:#fff;border:1px solid #e1e4ea;border-radius:12px;",
    "box-shadow:0 6px 24px rgba(10,26,64,.18);animation:in .14s ease-out}",
    ".head{margin-bottom:6px;color:#6b7280;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".field{display:flex;align-items:flex-start;gap:4px;padding:6px 4px 6px 8px;border:1px solid #d5d9e0;border-radius:8px;",
    "background:#fff;cursor:text}",
    ".field:focus-within{border-color:#2f6fed}",
    ".field.bad{border-color:#c62828}",
    "textarea{flex:1;min-width:0;height:18px;padding:0;border:0;outline:0;resize:none;overflow:hidden;background:none;",
    "font:inherit;font-size:13px;line-height:18px;color:inherit}",
    "textarea::placeholder{color:#9aa1ad}",
    ".clr{width:18px;height:18px;padding:0;justify-content:center;color:#9aa1ad;border-radius:4px}",
    ".foot{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:6px;color:#6b7280;font-size:11px}",
    ".foot button{height:24px;padding:0 8px;font-size:11px}",
    ".del{color:#c62828}",
    ".bad-line{margin-top:6px;color:#c62828;font-size:11px}",
    ".tip{position:fixed;max-width:260px;padding:5px 8px;border-radius:6px;background:rgba(17,24,39,.85);color:#fff;",
    "font-size:11px;white-space:pre-wrap;overflow-wrap:anywhere;pointer-events:none;animation:in .12s ease-out}",
    "[hidden]{display:none!important}",
    "@keyframes in{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}",
    "@keyframes pop{from{opacity:0;transform:scale(.6)}to{opacity:1;transform:none}}",
    "@keyframes nudge{50%{transform:scale(1.06)}}",
    ".nudge{animation:nudge .3s ease-out}",
    "@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}"
  ].join("");
  try {
    var sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS_TEXT);
    root.adoptedStyleSheets = [sheet];
  } catch (e) {
    root.appendChild(h("style", {text: CSS_TEXT}));
  }
  var ui = h("div", {cls: "ui"});
  root.appendChild(ui);

  // ----- the tooltip: the project's one look; late, leaves by itself, any act dismisses it (tooltip.md) -----
  var tip = h("div", {cls: "tip", role: "tooltip", hidden: ""}), tipJob = 0, tipEnd = 0, tipFor = null;
  function tipHide() { clearTimeout(tipJob); clearTimeout(tipEnd); tip.hidden = true; tipFor = null; }
  function tipOn(el) {
    el.addEventListener("pointermove", function (e) {
      if (e.pointerType === "touch" || tipFor === el) return;
      tipHide(); tipFor = el;
      tipJob = setTimeout(function () {
        tip.textContent = el.getAttribute("data-tip");
        tip.hidden = false;
        var r = el.getBoundingClientRect(), t = tip.getBoundingClientRect();
        var top = r.top - t.height - 8;  // above: the bar sits at the foot, what it opens goes up
        if (top < 8) top = r.bottom + 8;
        tip.style.left = clamp(r.left + r.width / 2 - t.width / 2, 8, w.innerWidth - t.width - 8) + "px";
        tip.style.top = top + "px";
        tipEnd = setTimeout(tipHide, 3000);
      }, 400);
    });
    el.addEventListener("pointerleave", tipHide);
    el.addEventListener("pointerdown", tipHide);
  }

  // ----- the bar -----
  var say = h("div", {cls: "say", role: "status"}), sayJob = 0;
  function tell(t, stay, bad) {
    clearTimeout(sayJob);
    say.textContent = t || "";
    say.classList.toggle("err", !!bad);
    if (t && !stay) sayJob = setTimeout(function () { say.textContent = ""; say.classList.remove("err"); }, 3500);
  }
  var count = h("span", {cls: "n", text: "0"});
  var addB = h("button", {type: "button", "aria-pressed": "false",
    "data-tip": "Click an element on the page to write a note about it. Esc stops.", onclick: function () { pick(!picking); }},
    [d.createTextNode("Add Note")]);
  var copyB = h("button", {type: "button", "data-tip": "Copies the page address and every note, with each element's " +
    "selector, as one text to paste to Claude.", onclick: copy}, [d.createTextNode("Copy"), count]);
  var sendB = h("button", {type: "button", cls: "send", "aria-haspopup": "false", onclick: sendPress},
    [d.createTextNode("Send to Session")]);
  var clearB = h("button", {type: "button", "data-tip": "Deletes every note on this page, after you confirm.",
    onclick: askClear}, [d.createTextNode("Clear")]);
  var xB = h("button", {type: "button", cls: "x", "aria-label": "Close Page Notes",
    "data-tip": "Removes Page Notes from this page. Your notes stay until you clear them or close the tab; the " +
    "bookmark brings them back.", onclick: function () { close(); }}, [svgX(12)]);
  var tools = h("div", {style: "display:contents"}, [h("span", {cls: "brand", text: "Page Notes"}), addB, copyB, sendB,
    clearB, xB]);
  var ask = h("div", {style: "display:contents", hidden: ""});
  var bar = h("div", {cls: "bar", role: "toolbar", "aria-label": "Page Notes"}, [tools, ask]);
  [addB, copyB, sendB, clearB, xB].forEach(tipOn);

  function svgX(s) {
    var NS = "http://www.w3.org/2000/svg", g = d.createElementNS(NS, "svg"), p = d.createElementNS(NS, "path");
    g.setAttribute("width", s); g.setAttribute("height", s); g.setAttribute("viewBox", "0 0 12 12");
    g.setAttribute("aria-hidden", "true");
    p.setAttribute("d", "M2 2l8 8M10 2l-8 8"); p.setAttribute("stroke", "currentColor");
    p.setAttribute("stroke-width", "1.6"); p.setAttribute("stroke-linecap", "round");
    g.appendChild(p);
    return g;
  }

  // ----- markers: one numbered dot on each noted element's top-left corner -----
  var layer = h("div");
  function drawMarkers(fresh) {  // fresh: the note just added, whose marker pops in; the others stay still
    while (layer.firstChild) layer.removeChild(layer.firstChild);
    notes.forEach(function (n, i) {
      var m = h("button", {type: "button", cls: "mk", "aria-label": "Note " + (i + 1) + ": " + n.note,
        "data-tip": n.note, text: String(i + 1), onclick: function () { open(n.el, n); }});
      if (n === fresh) m.classList.add("new");
      tipOn(m);
      m._note = n;
      layer.appendChild(m);
    });
    count.textContent = String(notes.length);
    place();
  }

  // ----- Add Note: a clear layer over the page takes every press, so the page's own handlers never fire -----
  var picking = false, catcher = h("div", {cls: "catch", hidden: ""});
  var outline = h("div", {cls: "outline", hidden: ""}), tag = h("div", {cls: "tag", hidden: ""});
  var hover = null;
  function under(x, y) {
    var all = d.elementsFromPoint(x, y);
    for (var i = 0; i < all.length; i++) if (all[i] !== host && !host.contains(all[i])) return all[i];
    return null;
  }
  catcher.addEventListener("pointermove", function (e) {
    hover = under(e.clientX, e.clientY);
    if (!box) show(hover);
  });
  catcher.addEventListener("pointerdown", function (e) { e.preventDefault(); });
  catcher.addEventListener("click", function (e) {
    var el = under(e.clientX, e.clientY);
    if (!el) return;
    if (box && box._ta.value.trim()) { box._ta.focus(); nudge(box); return; }  // the words written are never lost
    open(el, null);
  });
  catcher.addEventListener("pointerleave", function () { if (!box) show(null); });
  function show(el) {
    outline.hidden = tag.hidden = !el;
    if (!el) return;
    var r = el.getBoundingClientRect();
    outline.style.left = r.left - 2 + "px"; outline.style.top = r.top - 2 + "px";
    outline.style.width = r.width + 4 + "px"; outline.style.height = r.height + 4 + "px";
    tag.textContent = selectorOf(el);
    var tt = r.top - 22 < 4 ? r.bottom + 4 : r.top - 22;
    tag.style.left = clamp(r.left, 4, w.innerWidth - 120) + "px";
    tag.style.top = clamp(tt, 4, w.innerHeight - 22) + "px";
  }
  function pick(on) {
    picking = on;
    addB.setAttribute("aria-pressed", String(on));
    catcher.hidden = !on;
    if (!on) { closeBox(); show(null); tell(""); }
    else tell("Click an element on the page. Esc stops.", true);
  }
  function nudge(el) { el.classList.remove("nudge"); void el.offsetWidth; el.classList.add("nudge"); }

  // ----- the note box: next to the element, below it when it fits, else above; Enter saves, Esc cancels -----
  var box = null;
  function open(el, note) {
    closeBox();
    if (!el && note) { el = note.el = find(note.selector); }
    var num = note ? notes.indexOf(note) + 1 : notes.length + 1;
    var sel = note ? note.selector : selectorOf(el);
    var ta = h("textarea", {rows: "1", placeholder: "What should change here?", "aria-label": "Note " + num,
      spellcheck: "true"});
    var clr = h("button", {type: "button", cls: "clr", "aria-label": "Clear the note", hidden: "",
      "data-tip": "Empties the box.", onclick: function () { ta.value = ""; grow(); ta.focus(); }}, [svgX(8)]);
    tipOn(clr);
    var field = h("label", {cls: "field"}, [ta, clr]);
    var badLine = h("div", {cls: "bad-line", hidden: "", text: "Write a note first, or press Esc."});
    var del = note ? h("button", {type: "button", cls: "del", "data-tip": "Deletes this note.", onclick: function () {
      notes.splice(notes.indexOf(note), 1); save(); closeBox(); drawMarkers(); tell("Note deleted.");
    }}, [d.createTextNode("Delete")]) : null;
    if (del) tipOn(del);
    var foot = h("div", {cls: "foot"}, [h("span", {text: "Enter to save · Esc to cancel"}), del]);
    box = h("div", {cls: "box", role: "dialog", "aria-label": "Note " + num},
      [h("div", {cls: "head", text: "Note " + num + " · " + sel}), field, badLine, foot]);
    box._ta = ta; box._el = el; box._note = note;
    if (note) ta.value = note.note;
    function grow() {
      ta.style.height = "18px";
      ta.style.height = ta.scrollHeight + "px";
      clr.hidden = !ta.value;
      place();
    }
    ta.addEventListener("input", function () {
      grow();
      if (ta.value.trim()) { field.classList.remove("bad"); badLine.hidden = true; }
    });
    ta.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        var t = ta.value.trim();
        if (!t) { field.classList.add("bad"); badLine.hidden = false; return; }
        if (note) note.note = t;
        else notes.push({selector: sel, note: t, tag: el.tagName.toLowerCase(), text: textOf(el),
          w: boxOf(el).w, h: boxOf(el).h, x: boxOf(el).x, y: boxOf(el).y, el: el});
        save(); closeBox(); drawMarkers(note ? null : notes[notes.length - 1]);
        tell(note ? "Note " + num + " saved." : "Note " + num + " added. Click another element, or Esc to stop.", picking);
        if (picking && hover) show(hover);
      } else if (e.key === "Escape") {
        e.preventDefault(); e.stopPropagation(); closeBox();
        if (picking) tell("Click an element on the page. Esc stops.", true);
      }
    });
    ui.insertBefore(box, bar);
    grow();
    show(el);
    outline.classList.add("held");
    ta.focus({preventScroll: true});
    var end = ta.value.length; ta.setSelectionRange(end, end);
  }
  function closeBox() {
    if (!box) return;
    box.remove(); box = null;
    outline.classList.remove("held");
    if (!picking) show(null);
  }

  // ----- Copy and Clear -----
  function copy() {
    tipHide();
    if (!notes.length) { tell("No notes yet. Press Add Note, then click an element."); return; }
    var t = text(), n = notes.length;
    function done() { tell("Copied " + n + (n === 1 ? " note" : " notes") + " for Claude."); }
    function old() {
      var a = d.createElement("textarea");
      a.value = t; a.style.cssText = "position:fixed;left:-9999px;top:0";
      root.appendChild(a); a.select();
      var did = false;
      try { did = d.execCommand("copy"); } catch (e) { did = false; }
      a.remove();
      if (did) done(); else tell("The browser refused the clipboard. Allow it for this page, then press Copy again.", true);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, old);
    else old();
  }
  function askClear() {
    tipHide();
    if (!notes.length) { tell("No notes to clear."); return; }
    while (ask.firstChild) ask.removeChild(ask.firstChild);
    var no = h("button", {type: "button", text: "Cancel", onclick: endAsk});
    var yes = h("button", {type: "button", cls: "yes", text: "Yes, Clear", onclick: function () {
      notes = []; save(); endAsk(); closeBox(); drawMarkers(); tell("All notes cleared.");
    }});
    ask.appendChild(h("span", {cls: "brand", text: "Clear " + notes.length + (notes.length === 1 ? " note?" : " notes?")}));
    ask.appendChild(no); ask.appendChild(yes);
    tools.hidden = true; ask.hidden = false;
    no.focus();
  }
  function endAsk() { ask.hidden = true; tools.hidden = false; clearB.focus({preventScroll: true}); }

  // ----- the connection to Field Agents and Send to Session -----
  // The token Field Agents set aside for this page's origin is asked for once (/hello) and kept here, in this closure
  // only: never on window, in the DOM or in storage. A script of the page itself runs in the same page and could still
  // reach it (by wrapping fetch before this runs); nothing in a page can stop that (memory/page-notes.md § Security).
  var IID = Math.random().toString(36).slice(2) + Date.now().toString(36);
  var token = null, sessions = [], link = SERVER ? "wait" : "none", es = null, sending = false, picker = null;
  function blocked(e) {  // this page's security rules (CSP connect-src) refuse the connection
    if (SERVER && (e.blockedURI || "").indexOf(SERVER) === 0) { link = "blocked"; sendSync(); }
  }
  d.addEventListener("securitypolicyviolation", blocked);
  function post(path, body) {
    // text/plain keeps it a simple request (no preflight); the server reads the Origin the browser sends
    return fetch(SERVER + path, {method: "POST", mode: "cors", credentials: "omit", cache: "no-store",
      headers: {"Content-Type": "text/plain"}, body: JSON.stringify(body)})
      .then(function (r) { return r.json(); });
  }
  function hello() {
    if (!SERVER || token) return;
    post("/hello", {id: IID}).then(function (r) {
      if (r && r.token) { token = r.token; sessions = r.sessions || []; }
      connect();  // without a token too: Field Agents then still knows a toolbar is open on this page
      sendSync();
    }, function () { if (link === "wait") link = "off"; sendSync(); });
  }
  function connect() {
    if (!SERVER || !w.EventSource) return;
    if (es) es.close();
    try { es = new EventSource(SERVER + "/live?id=" + IID + (token ? "&t=" + encodeURIComponent(token) : "")); }
    catch (e) { link = "blocked"; sendSync(); return; }
    es.onopen = function () { link = "on"; sendSync(); };
    es.onerror = function () { if (link !== "blocked") { link = "off"; sendSync(); } };  // it tries again by itself
    es.addEventListener("close", function () { close(true); });  // a Page Notes button in Field Agents closed it
  }
  function why() {  // why Send cannot go now, or "" when it can
    if (link === "none") return "Send works when Page Notes is opened from Field Agents. Use Copy.";
    if (link === "blocked") return "This page's security rules block the connection to Field Agents, so only Copy " +
      "works here.";
    if (link === "off") return "Field Agents is not answering. Is it running? Use Copy.";
    if (!token) return "Send works on a page opened from Field Agents (its Page Notes buttons). Use Copy.";
    if (!sessions.length) return "No Claude session is open in this project, so only Copy works.";
    return "";
  }
  function sendSync() {
    var no = why();
    sendB.setAttribute("aria-disabled", String(!!no || sending));
    sendB.setAttribute("data-tip", no || (sessions.length === 1
      ? "Pastes every note into the prompt of " + sessions[0].name + ". You press Enter there."
      : "Pastes every note into the prompt of the session you choose. You press Enter there."));
    sendB.setAttribute("aria-haspopup", String(!no && sessions.length > 1));
  }
  function sendPress(e) {
    tipHide();
    if (!e.isTrusted) return;  // only a real press sends
    if (picker) { pickEnd(); return; }
    var no = why();
    if (sending) { tell("Still sending. Wait a moment.", false); return; }
    if (no) { tell(no, true, true); return; }
    if (!notes.length) { tell("No notes yet. Press Add Note, then click an element.", false, true); return; }
    if (sessions.length === 1) return send(sessions[0]);
    // several sessions in this project: the names as on Field Agents' cards (the status line makes room for it)
    tell("");
    picker = h("div", {cls: "pick", role: "menu", "aria-label": "Send to which session?"},
      [h("div", {cls: "ph", text: "Send to which session?"})].concat(sessions.map(function (x) {
        return h("button", {type: "button", role: "menuitem", onclick: function (ev) {
          if (ev.isTrusted) { pickEnd(); send(x); }
        }}, [h("span", {text: x.name})]);
      })));
    ui.insertBefore(picker, bar);
    picker.querySelector("button").focus({preventScroll: true});
  }
  function pickEnd() { if (picker) { picker.remove(); picker = null; } }
  function send(x) {
    sending = true; sendSync();
    tell("Sending to " + x.name + "…", true);
    post("/send", {t: token, sid: x.sid, text: text()}).then(function (r) {
      sending = false; sendSync();
      tell((r && r.t) || "No answer came back. Use Copy.", true, !r || !!r.err);
    }, function () {
      sending = false; sendSync();
      tell("Field Agents did not answer, so nothing was sent. Use Copy.", true, true);
    });
  }

  // ----- keeping everything on its element while the page scrolls, resizes or changes -----
  var frame = 0;
  function place() {
    frame = 0;
    [].forEach.call(layer.children, function (m) {
      var n = m._note;
      if (!n.el || !n.el.isConnected) n.el = find(n.selector);
      var r = n.el && n.el.getBoundingClientRect();
      var off = !r || (r.width === 0 && r.height === 0) || r.bottom < 0 || r.top > w.innerHeight ||
        r.right < 0 || r.left > w.innerWidth;
      m.hidden = !!off;
      if (!off) {
        m.style.left = clamp(r.left, 12, w.innerWidth - 12) + "px";
        m.style.top = clamp(r.top, 12, w.innerHeight - 12) + "px";
      }
    });
    if (box) {
      var el = box._el, r = el && el.isConnected ? el.getBoundingClientRect() : null;
      var bw = box.offsetWidth, bh = box.offsetHeight, top;
      if (!r) { top = w.innerHeight - bh - 70; r = {left: w.innerWidth - bw - 16, bottom: 0, top: 0}; }
      else if (r.bottom + 8 + bh <= w.innerHeight - 8) top = r.bottom + 8;
      else if (r.top - 8 - bh >= 8) top = r.top - 8 - bh;
      else top = w.innerHeight - bh - 8;
      box.style.left = clamp(r.left, 8, w.innerWidth - bw - 8) + "px";
      box.style.top = clamp(top, 8, w.innerHeight - bh - 8) + "px";
      if (el && el.isConnected) show(el);
    } else if (picking && hover) show(hover);
  }
  function later() { if (!frame) frame = requestAnimationFrame(place); }
  w.addEventListener("scroll", later, true);
  w.addEventListener("resize", later);
  var watch = setInterval(later, 600);  // a page that changes by itself (an app re-rendering) moves its elements

  // keys typed in the note box and presses on the toolbar stay ours: an event from a shadow root bubbles out to the
  // page (as if from the host), so the page's own shortcuts and click handlers would hear them. A page's capture
  // listener on window or document still hears them first; nothing in a page script can stop that
  ["keydown", "keyup", "keypress", "click", "dblclick", "auxclick", "contextmenu", "mousedown", "mouseup",
   "pointerdown", "pointerup", "touchstart", "touchend", "focusin", "focusout", "input"].forEach(function (k) {
    root.addEventListener(k, function (e) { e.stopPropagation(); });
  });
  function onKey(e) {
    if (e.key !== "Escape") return;
    tipHide();
    if (picker) { e.preventDefault(); pickEnd(); sendB.focus({preventScroll: true}); }
    else if (!ask.hidden) { e.preventDefault(); endAsk(); }
    else if (box) { e.preventDefault(); closeBox(); }
    else if (picking) { e.preventDefault(); pick(false); }
  }
  w.addEventListener("keydown", onKey, true);
  root.addEventListener("keydown", onKey);

  // x: gone, and Field Agents told at once; closed from Field Agents (byPanel): its connection has already ended
  function close(byPanel) {
    tipHide();
    pickEnd();
    if (SERVER && byPanel !== true) post("/bye", {id: IID}).catch(function () {});
    if (es) { es.close(); es = null; }
    d.removeEventListener("securitypolicyviolation", blocked);
    w.removeEventListener("pagehide", leaving);
    w.removeEventListener("pageshow", back);
    w.removeEventListener("scroll", later, true);
    w.removeEventListener("resize", later);
    w.removeEventListener("keydown", onKey, true);
    clearInterval(watch);
    host.remove();
    delete w.__claudePageNotes;
  }

  ui.appendChild(catcher);
  ui.appendChild(layer);
  ui.appendChild(outline);
  ui.appendChild(tag);
  ui.appendChild(say);
  ui.appendChild(bar);
  ui.appendChild(tip);
  d.documentElement.appendChild(host);
  load();
  drawMarkers();
  sendSync();
  hello();
  // the page left (a reload, another address, the tab closed): Field Agents is told at once, not at its next beat
  function leaving() {
    if (!SERVER) return;
    try { navigator.sendBeacon(SERVER + "/bye", new Blob([JSON.stringify({id: IID})], {type: "text/plain"})); }
    catch (e) {}
  }
  // the page shown again from the browser's back-forward cache, toolbar and all: connected again
  function back(e) { if (e.persisted && SERVER) { link = "wait"; connect(); sendSync(); } }
  w.addEventListener("pagehide", leaving);
  w.addEventListener("pageshow", back);
  if (reduced) bar.style.animation = "none";

  w.__claudePageNotes = {
    version: VERSION,
    show: function () {  // the bookmark again, maybe pressed by Field Agents with a token set aside for this page
      if (!host.isConnected) d.documentElement.appendChild(host);
      nudge(bar);
      tell("Page Notes is already open.");
      hello();
    },
    close: function () { close(); },
    text: text
  };
})();
