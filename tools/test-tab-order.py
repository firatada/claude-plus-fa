# Tests: the Reply window's tabs dragged into an order that is kept (asked 2026-12-07). The order's rules and the
# panel's keeping of it (on a temp claude-plus.local.json, never the real one), Escape taken while a tab is dragged
# (a stand-in user32, no key is pressed), and the real page in headless Edge with synthetic pointer events: a drag, a
# click, Escape, a head held while a tab is pressed, a drag across two rows.
#   python -I tools/test-tab-order.py
import ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("test_reply", os.path.join(HERE, "test-reply.py"))
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)

NS = tr.pyw("tab_order", "tab_dropped", "local", "save_local", "TAB_ORDER_MAX")
tab_order, tab_dropped = NS["tab_order"], NS["tab_dropped"]


class Order(unittest.TestCase):
    def test_with_none_saved_the_order_shown_now_is_taken(self):
        self.assertEqual(tab_order(None, ["c", "a", "b"]), ["c", "a", "b"])

    def test_a_new_session_enters_at_the_left_several_newest_first_the_rest_as_they_were(self):
        self.assertEqual(tab_order(["a", "b"], ["n2", "b", "n1", "a"]), ["n2", "n1", "a", "b"])

    def test_activity_moves_nothing_and_a_session_away_keeps_its_place(self):
        self.assertEqual(tab_order(["a", "b", "c"], ["c", "a"]), ["a", "b", "c"])
        self.assertEqual(tab_order(["a", "b", "c"], ["b", "c", "a"]), ["a", "b", "c"])

    def test_two_hundred_kept_the_rightmost_go(self):
        kept = tab_order(["s%d" % i for i in range(200)], ["new"])
        self.assertEqual((len(kept), kept[0], kept[-1]), (200, "new", "s198"))

    def test_a_drop_reorders_the_open_ones_in_the_places_they_held(self):
        self.assertEqual(tab_dropped(["a", "away", "b", "c"], ["c", "a", "b"]), ["c", "away", "a", "b"])
        self.assertEqual(tab_dropped(["a", "b"], ["b", "zz", "a", "b"]), ["b", "a"])


class Kept(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="claude-plus-test-order-")
        self.addCleanup(shutil.rmtree, d, True)
        self.local = os.path.join(d, "claude-plus.local.json")
        NS.update(LOCAL=self.local, json=json, os=os)
        self.P = tr.panel_methods("arranged", "keep_tab_order")
        self.P.arranged.__globals__.update(local=NS["local"], save_local=NS["save_local"], tab_order=tab_order)

    def panel(self):
        p = self.P()
        p.tab_order = []
        return p

    def file(self):
        with open(self.local, encoding="utf-8") as f:
            return json.load(f)

    def test_kept_beside_the_other_keys_read_again_after_a_restart_written_only_when_it_changes(self):
        with open(self.local, "w", encoding="utf-8") as f:
            json.dump({"reply_open": True}, f)
        self.assertEqual(self.panel().arranged(["b", "a"]), ["b", "a"])
        self.assertEqual(self.file(), {"reply_open": True, "reply_tab_order": ["b", "a"]})
        before = os.stat(self.local).st_mtime_ns
        time.sleep(.05)
        self.assertEqual(self.panel().arranged(["a", "b"]), ["b", "a"])  # typed in since: nothing moves
        self.assertEqual(os.stat(self.local).st_mtime_ns, before)

    def test_a_file_that_is_not_json_is_left_alone_and_the_order_lasts_while_the_panel_runs(self):
        with open(self.local, "w", encoding="utf-8") as f:
            f.write("{ no")
        p = self.panel()
        p.arranged(["b", "a"])
        self.assertEqual(p.arranged(["a", "b", "n"]), ["n", "b", "a"])
        with open(self.local, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{ no")


class Escape(unittest.TestCase):
    def run_drag(self, hot_key):
        calls = []

        class User32:
            def RegisterHotKey(s, *a):
                calls.append("register")
                return True

            def UnregisterHotKey(s, *a):
                calls.append("unregister")

            def GetSystemMetrics(s, i):
                return 0

            def GetAsyncKeyState(s, vk):
                held = calls.count("held") < 3  # let go after three looks
                calls.append("held")
                return -32768 if held else 0

            def PeekMessageW(s, *a):
                return hot_key

        P = tr.panel_methods("drag_escape")
        P.drag_escape.__globals__.update(user32=User32(), ctypes=ctypes, wt=wt, time=time, DRAG_ESC=1)
        p = P()
        p.tab_dragging = True
        p.reply = type("W", (), {"evaluate_js": lambda s, js: calls.append(js)})()
        p.drag_escape()
        return [c for c in calls if c != "held"]

    def test_escape_during_a_drag_cancels_it_and_the_hot_key_is_given_back(self):
        self.assertEqual(self.run_drag(1), ["register", "reply.cancelDrag()", "unregister"])

    def test_the_button_let_go_gives_the_hot_key_back(self):
        self.assertEqual(self.run_drag(0), ["register", "unregister"])


PAGE = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T_API.order = s => { (T.orders = T.orders || []).push(s); return Promise.resolve(null); };
  T_API.press = () => { T.presses = (T.presses || 0) + 1; return Promise.resolve(1); };
  const head = (ids, on) => ({tabs: ids.map(i => ({sid: i, name: "session " + i, dot: "open", on: i === on, full: i})),
    meta: {where: "", line: ""}, open: true});
  const tabs = () => [...document.querySelectorAll("#tabs .tab")];
  const ids = () => tabs().map(t => t.dataset.sid).join("");
  const tab = id => tabs().find(t => t.dataset.sid === id);
  const mid = el => { const r = el.getBoundingClientRect(); return [(r.left + r.right) / 2, (r.top + r.bottom) / 2]; };
  const ev = (el, type, [x, y], buttons) => el.dispatchEvent(new PointerEvent(type,
    {bubbles: true, cancelable: true, button: 0, buttons, clientX: x, clientY: y, screenX: x, screenY: y, pointerId: 1}));
  const down = id => { const at = mid(tab(id)); ev(tab(id), "pointerdown", at, 1); return at; };
  const move = at => ev(document.getElementById("head"), "pointermove", at, 1);
  const up = at => ev(document.getElementById("head"), "pointerup", at, 0);
  const gap = () => [...document.querySelectorAll("#bases rect")].map(r => [+r.getAttribute("x"), +r.getAttribute("width")]);
  const o = {};
  reply.head(head([..."abcde"], "a"));
  await later(50);
  // a click: moved 4 px
  let at = down("c");
  move([at[0] + 4, at[1]]);
  up([at[0] + 4, at[1]]);
  await later(20);
  o.click = [ids(), T.tabs.slice(), T.orders || null, T.presses || 0];
  // the fifth tab to the second place
  at = down("e");
  const to = mid(tab("b")), opening = JSON.stringify(gap());
  move(to);
  await later(300);
  o.mid = [ids(), tab("e").classList.contains("drag"), Math.round(mid(tab("e"))[0] - to[0]), ["b", "c", "d"].map(i => tab(i).style.transform).every(t => parseFloat(t.slice(10)) > 40),
    JSON.stringify(gap()) === opening];
  up(to);
  await later(300);
  o.drop = [ids(), T.orders.slice(-1)[0].join(""), T.tabs.length, tabs().map(t => t.style.transform).join(""),
    tabs().filter(t => t.classList.contains("on")).map(t => t.dataset.sid).join("")];
  // a head built before the panel saved the drop keeps the dropped order; the saved one is drawn as it is
  reply.head(head([..."abcde"], "a"));
  o.stale = ids();
  reply.head(head([..."aebcd"], "a"));
  // the shown tab dragged: the opening stays until the drop
  document.getAnimations().forEach(a => a.finish());  // a headless page may leave the glide standing
  at = down("a");
  const was = JSON.stringify(gap());
  move(mid(tab("c")));
  await later(300);
  o.shownMid = JSON.stringify(gap()) === was;
  up(mid(tabs()[3]));
  await later(300);
  o.shownDrop = [ids(), JSON.stringify(gap()) === was];
  reply.head(head([...ids()], "a"));
  // Escape
  const kept = ids(), n = T.orders.length;
  at = down("d");
  move(mid(tabs()[0]));
  await later(50);
  dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  await later(200);
  up(mid(tabs()[0]));
  await later(50);
  o.escape = [ids() === kept, T.orders.length === n, T.tabs.length];
  // a new session arriving while a tab is pressed waits for the release; the click lands on the pressed one
  at = down("c");
  reply.head(head(["n", ...kept], "a"));
  await later(50);
  o.held = ids() === kept;
  up(at);
  await later(300);
  o.released = [ids() === "n" + kept, T.tabs.slice(-1)[0]];
  // working tabs breathe in their outline only (asked 2026-12-09): the ones whose head dot is "work", in step, face still, no size change,
  // not restarted by a redraw; the base line under a working tab and the shown one's feet carry the beat, the others' line stays still
  const wk = (w, on) => ({tabs: [..."abcde"].map(i => ({sid: i, name: "session " + i, dot: w.includes(i) ? "work" : "open", on: i === on, full: i})),
    meta: {where: "", line: ""}, open: true});
  reply.head(wk("", "a")); await later(50);
  const w0 = tab("b").getBoundingClientRect().width, face0 = getComputedStyle(tab("d")).backgroundColor;
  reply.head(wk("ad", "a")); await later(700);
  const anim = id => tab(id).getAnimations().find(a => a.animationName === "edge");
  const t1 = anim("d").currentTime;
  const frame = id => { const cs = getComputedStyle(tab(id)); return [cs.borderTopColor, cs.backgroundColor]; };
  anim("d").currentTime = 0; const lo = frame("d"); anim("d").currentTime = 1000; anim("a").currentTime = 1000; const hi = frame("d"), hiOn = frame("a");
  anim("d").currentTime = 0; anim("a").currentTime = 0; const loOn = frame("a");
  anim("d").currentTime = t1; anim("a").currentTime = t1;
  const bases = [...document.querySelectorAll("#bases .w")].map(e => e.tagName + (e.classList.contains("s") ? "s" : ""));
  reply.head(wk("ad", "a")); await later(30);
  o.work = [tabs().map(t => t.classList.contains("work") ? t.dataset.sid : "").join(""), !!anim("a"), !anim("b"),
    anim("a").currentTime === anim("d").currentTime, anim("d").currentTime >= t1, tab("b").getBoundingClientRect().width === w0,
    getComputedStyle(tab("a")).animationDuration];
  o.edge = {face: [face0, lo[1], hi[1]], d: [lo[0], hi[0]], on: [loOn[0], hiOn[0]], bases,
    still: document.querySelectorAll("#bases rect:not(.w)").length > 0 && !document.querySelector("#bases rect:not(.w)").getAnimations().length};
  reply.head(wk("d", "a")); await later(50);
  o.workOff = [!anim("a"), !!anim("d")];
  reply.head(head([..."abcde"], "a")); await later(50);
  // two rows: a tab of the second dragged into the first
  const many = [..."ABCDEFGHIJKLMN"];
  reply.head(head(many, "A"));
  await later(300);
  o.rows = new Set(tabs().map(t => Math.round(t.getBoundingClientRect().top))).size;
  at = down("M");
  const first = mid(tab("B"));
  move(first);
  await later(300);
  up(first);
  await later(300);
  o.across = ids();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(tr.EDGE, "Microsoft Edge is not installed")
class TabsPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = tr.page_run(PAGE, "812,500", budget=20000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_press_moved_under_5_px_is_a_click_and_never_moves_the_window(self):
        self.assertEqual(self.o["click"], ["abcde", ["c"], None, 0])

    def test_a_drag_lifts_the_tab_and_the_others_make_room(self):
        self.assertEqual(self.o["mid"], ["abcde", True, 0, True, True])

    def test_a_drop_keeps_the_new_order_and_selects_nothing(self):
        self.assertEqual(self.o["drop"], ["aebcd", "aebcd", 1, "", "a"])
        self.assertEqual(self.o["stale"], "aebcd")

    def test_the_shown_tabs_opening_stays_until_it_is_dropped(self):
        self.assertTrue(self.o["shownMid"])
        self.assertEqual(self.o["shownDrop"], ["ebcad", False])

    def test_escape_puts_every_tab_back(self):
        self.assertEqual(self.o["escape"], [True, True, 1])

    def test_a_head_waits_for_the_release(self):
        self.assertTrue(self.o["held"])
        self.assertEqual(self.o["released"], [True, "c"])

    def test_working_tabs_breathe_in_step_and_a_redraw_does_not_restart_it(self):
        self.assertEqual(self.o["work"], ["ad", True, True, True, True, True, "2s"])
        e = self.o["edge"]
        self.assertEqual(len(set(e["face"])), 1)                      # the face never changes
        self.assertEqual(e["d"][0], "rgb(232, 232, 232)")             # a tab at rest: --line
        self.assertEqual(e["d"][1], "rgb(140, 140, 140)")             # at the beat's peak: --tab-pulse, a neutral grey
        self.assertEqual(e["on"], ["rgb(189, 189, 189)", "rgb(140, 140, 140)"])  # the shown tab: never lighter than at rest
        self.assertEqual(sorted(e["bases"]), ["paths", "paths", "rect"])  # d's line, the shown tab's two feet
        self.assertTrue(e["still"])                                   # the line of a tab that does not work stays still
        self.assertEqual(self.o["workOff"], [True, True])

    def test_a_tab_of_the_second_row_goes_into_the_first(self):
        self.assertGreater(self.o["rows"], 1)
        self.assertEqual(self.o["across"], "AMBCDEFGHIJKLN")


class PinOrder(unittest.TestCase):
    """The pins' order as a drag leaves their chips, kept by their own store (a temp reply-pins.json)."""

    def test_kept_across_a_restart_a_new_pin_last_the_oldest_by_when_pinned(self):
        d = tempfile.mkdtemp(prefix="claude-plus-test-order-")
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "reply-pins.json")
        p = tr.ar.Pins(path)
        for k in range(tr.ar.PIN_MAX):
            p.add("A", "m%d" % k, k, "Reply %d." % k, now=100 + k)
        p.rename("A", "m3", "Plan")
        p.reorder("A", ["m3", "m0", "m1", "m2"])  # those it does not name stay last
        again = tr.ar.Pins(path)
        self.assertEqual([x["id"] for x in again.get("A")], ["m3", "m0", "m1", "m2", "m4", "m5", "m6", "m7"])
        self.assertEqual(again.get("A")[0], {"id": "m3", "at": 3, "text": "Reply 3.", "pinned": 103, "name": "Plan"})
        self.assertEqual(again.oldest("A"), "m0")
        again.swap("A", "m9", 9, "Ninth.", now=500)
        self.assertEqual([x["id"] for x in again.get("A")], ["m3", "m1", "m2", "m4", "m5", "m6", "m7", "m9"])


CHIPS = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.orders = []; T.presses = 0;
  T_API.pin_order = (sid, ids) => { T.orders.push(ids.join("")); return Promise.resolve(null); };
  T_API.press = () => { T.presses++; return Promise.resolve(1); };
  const PINS = [..."abcde"].map(i => ({id: i, label: i, when: "09:00", text: "Reply " + i, name: "pin number " + i}));
  const st = () => ({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "Newest."}], answers: {}, selections: [],
    note: "", pins: PINS.map(p => Object.assign({}, p))});
  reply.show(st());
  await later(50);
  const chips = () => [...document.querySelectorAll("#chips .chip")];
  const ids = () => chips().slice(1).map(c => c.querySelector(".go").dataset.view).join("");
  const mid = n => { const r = chips()[n].querySelector(".go").getBoundingClientRect(); return [(r.left + r.right) / 2, (r.top + r.bottom) / 2]; };
  const ev = (el, type, [x, y], buttons) => el.dispatchEvent(new PointerEvent(type,
    {bubbles: true, cancelable: true, button: 0, buttons, clientX: x, clientY: y, screenX: x, screenY: y, pointerId: 1}));
  const head = document.getElementById("head");
  const settle = () => document.getAnimations().forEach(a => a.finish());
  const down = n => ev(chips()[n].querySelector(".go"), "pointerdown", mid(n), 1);
  const move = at => ev(head, "pointermove", at, 1);
  const up = async at => { ev(head, "pointerup", at, 0); await later(200); settle(); };
  const o = {rows: new Set(chips().map(c => Math.round(c.getBoundingClientRect().top))).size};
  // the fourth pin, from the second row or the first, to the first pin's place
  let to = mid(1);
  down(4); move(to); await later(200);
  o.mid = [chips()[4].classList.contains("drag"), getComputedStyle(chips()[4]).opacity];
  reply.show(Object.assign(st(), {note: "a pass"}));  // a pass while held redraws no chip
  o.held = chips()[4].classList.contains("drag");
  await up(to);
  o.drop = [ids(), T.orders.slice(), view, T.presses];
  // past Latest: no further than the first pin's place
  down(3);
  move([0, mid(0)[1]]); settle();
  o.past = chips()[3].getBoundingClientRect().left >= chips()[0].getBoundingClientRect().right;
  await up([0, mid(0)[1]]);
  o.pastDrop = [ids(), chips()[0].textContent];
  // Escape
  down(3); move(mid(1));
  dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  await up(mid(1));
  o.escape = [ids(), T.orders.length, view];
  // Latest dragged: nothing moves, the note once; a click goes to Latest
  down(1); await up(mid(1));
  o.click = view;
  const at = mid(0);
  down(0);
  move([at[0] + 40, at[1]]);
  const note = document.getElementById("stays");
  move([at[0] + 90, at[1]]);
  o.latest = [document.querySelectorAll("#stays").length, note === document.getElementById("stays"), note.textContent,
    chips().filter(c => c.style.transform).length];
  await up([at[0] + 90, at[1]]);
  o.latestAfter = [view, ids()];
  await later(2100);
  o.gone = !document.getElementById("stays");
  down(0); await up(mid(0));
  o.latestClick = view;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(tr.EDGE, "Microsoft Edge is not installed")
class ChipsPage(unittest.TestCase):
    def test_the_pins_chips_dragged_latest_staying_first(self):
        o = tr.page_run(CHIPS, "700,500", budget=20000)
        self.assertNotIn("error", o)
        self.assertGreater(o["rows"], 1)
        self.assertEqual((o["mid"], o["held"]), ([True, "0.85"], True))
        self.assertEqual(o["drop"], ["dabce", ["dabce"], None, 0])
        self.assertTrue(o["past"])
        self.assertEqual(o["pastDrop"], ["bdace", "Latest"])
        self.assertEqual(o["escape"], ["bdace", 2, None])
        self.assertEqual(o["click"], "b")
        self.assertEqual(o["latest"], [1, True, "Latest always stays first.", 0])
        self.assertEqual(o["latestAfter"], ["b", "bdace"])
        self.assertTrue(o["gone"])
        self.assertIsNone(o["latestClick"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
