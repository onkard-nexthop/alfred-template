// Alfred — the page script.
//
// Every write still goes through the queue: this file only posts intents
// (through edit.py) and shows what will happen. The optimistic UI marks a
// change pending at once, offers Undo while the intent still waits in
// pending/, and watches /api/sync until the apply-loop commits it or files it
// as failed.
//
// Sections, in order: helpers, dates, toasts, overlays, status and sync,
// task edits, rows and selection, the drawer, composers and forms, sorting,
// filters, the palette, quick add, keyboard, previews, boot.

(function () {
  "use strict";

  // ===================================================================
  // helpers
  // ===================================================================

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var BOOT = {};
  try { BOOT = JSON.parse(($("#boot") || {}).textContent || "{}"); } catch (e) { BOOT = {}; }
  var PROJECTS = BOOT.projects || {};

  function esc(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function store(key, value) {
    try {
      if (value === undefined) return localStorage.getItem(key);
      if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
    } catch (e) { return null; }
    return null;
  }

  function postJSON(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok || data.ok === false) {
          var err = new Error(data.error || ("Request failed (" + r.status + ")"));
          throw err;
        }
        return data;
      });
    });
  }

  function postForm(url, form) {
    var body = form instanceof FormData ? form : new FormData(form);
    return fetch(url, {
      method: "POST",
      body: new URLSearchParams(body)
    }).then(function (r) {
      return r.text().then(function (html) {
        if (!r.ok) throw new Error(html.replace(/<[^>]*>/g, "").trim() || ("Request failed (" + r.status + ")"));
        return { html: html, headers: r.headers };
      });
    });
  }

  function html(str) {
    var t = document.createElement("template");
    t.innerHTML = str.trim();
    return t.content;
  }

  function icon(name, cls) {
    return '<svg class="icon ' + (cls || "") + '" aria-hidden="true"><use href="#i-' + name + '"/></svg>';
  }

  function typing(el) {
    el = el || document.activeElement;
    if (!el) return false;
    var tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }

  // ===================================================================
  // dates. Relative words resolve against the owner's "today", which the
  // server sends, so a laptop in another timezone resolves the same way.
  // ===================================================================

  var DOW = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
  var DOW_LONG = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  var MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

  function todayDate() {
    var p = (BOOT.today || new Date().toISOString().slice(0, 10)).split("-");
    return new Date(+p[0], +p[1] - 1, +p[2]);
  }
  function iso(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function addDays(d, n) { var x = new Date(d.getTime()); x.setDate(x.getDate() + n); return x; }
  function fromIso(s) { var p = String(s).split("-"); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function dayDiff(a, b) { return Math.round((fromIso(a) - fromIso(b)) / 86400000); }

  function weekdayIndex(word) {
    word = word.toLowerCase();
    for (var i = 0; i < 7; i++) {
      if (word === DOW[i] || word === DOW_LONG[i] || (word.length >= 3 && DOW_LONG[i].indexOf(word) === 0)) return i;
    }
    return -1;
  }

  // Returns an ISO date, or "" for an empty phrase, or null when the phrase
  // does not mean exactly one date.
  function parseWhen(text) {
    var t = String(text || "").trim().toLowerCase().replace(/\s+/g, " ");
    if (!t) return "";
    var today = todayDate();
    var m;
    if (/^\d{4}-\d{2}-\d{2}$/.test(t)) return isNaN(fromIso(t)) ? null : t;
    if (t === "today" || t === "tod" || t === "now") return iso(today);
    if (t === "tomorrow" || t === "tom" || t === "tmr" || t === "tmrw") return iso(addDays(today, 1));
    if (t === "yesterday") return iso(addDays(today, -1));
    if ((m = t.match(/^(?:in )?\+?(\d{1,3}) ?(d|day|days|w|wk|week|weeks|m|mo|month|months)$/))) {
      var n = +m[1], u = m[2][0];
      if (u === "d") return iso(addDays(today, n));
      if (u === "w") return iso(addDays(today, 7 * n));
      var x = new Date(today.getTime()); x.setMonth(x.getMonth() + n); return iso(x);
    }
    // Monday of next week, by calendar week.
    var nextMonday = addDays(today, ((8 - today.getDay()) % 7) || 7);
    if (t === "next week" || t === "nw") return iso(nextMonday);
    if (t === "eow" || t === "end of week") return iso(addDays(today, (5 - today.getDay() + 7) % 7));
    if (t === "eom" || t === "end of month") return iso(new Date(today.getFullYear(), today.getMonth() + 1, 0));
    if ((m = t.match(/^next (\w+)$/))) {
      var wd = weekdayIndex(m[1]);
      if (wd < 0) return null;
      return iso(addDays(nextMonday, (wd + 6) % 7));
    }
    var wd2 = weekdayIndex(t);
    if (wd2 >= 0) {
      var ahead = (wd2 - today.getDay() + 7) % 7 || 7;
      return iso(addDays(today, ahead));
    }
    var mi = -1, day = 0, year = 0;
    if ((m = t.match(/^([a-z]{3,9})\.? (\d{1,2})(?:,? (\d{4}))?$/))) { mi = MON.indexOf(m[1].slice(0, 3)); day = +m[2]; year = +(m[3] || 0); }
    else if ((m = t.match(/^(\d{1,2}) ([a-z]{3,9})\.?(?: (\d{4}))?$/))) { mi = MON.indexOf(m[2].slice(0, 3)); day = +m[1]; year = +(m[3] || 0); }
    if (mi >= 0 && day >= 1 && day <= 31) {
      var y = year || today.getFullYear();
      var d = new Date(y, mi, day);
      if (d.getMonth() !== mi) return null;
      if (!year && d < today) d = new Date(y + 1, mi, day);
      return iso(d);
    }
    return null;
  }

  function niceDate(s) {
    if (!s) return "";
    var d = fromIso(s);
    var out = DOW[d.getDay()].replace(/^./, function (c) { return c.toUpperCase(); }) + ", " +
      MON[d.getMonth()].replace(/^./, function (c) { return c.toUpperCase(); }) + " " + d.getDate();
    if (d.getFullYear() !== todayDate().getFullYear()) out += ", " + d.getFullYear();
    return out;
  }

  // Mirrors main.due_info, so an optimistic chip matches the server's.
  function dueChip(s) {
    if (!s) return "";
    var delta = dayDiff(s, iso(todayDate()));
    var d = fromIso(s), cls, label;
    if (delta < 0) { cls = "overdue"; label = delta === -1 ? "Yesterday" : (-delta) + "d overdue"; }
    else if (delta === 0) { cls = "today"; label = "Today"; }
    else if (delta === 1) { cls = "soon"; label = "Tomorrow"; }
    else if (delta < 7) { cls = "week"; label = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getDay()]; }
    else { cls = "later"; label = MON[d.getMonth()].replace(/^./, function (c) { return c.toUpperCase(); }) + " " + d.getDate(); }
    return '<span class="due due-' + cls + '" title="Due ' + esc(niceDate(s)) + '">' + label + "</span>";
  }

  // ===================================================================
  // toasts
  // ===================================================================

  function toast(msg, opts) {
    opts = opts || {};
    var box = $("#toasts");
    if (!box) return null;
    var el = document.createElement("div");
    var kind = opts.kind || "ok";
    el.className = "toast " + kind;
    el.setAttribute("role", kind === "bad" ? "alert" : "status");
    var ic = { ok: "check", bad: "alert", busy: "refresh", info: "sparkle" }[kind] || "check";
    el.innerHTML = icon(ic) + '<span class="msg">' + esc(msg) + "</span>";
    if (opts.undo) {
      var u = document.createElement("button");
      u.type = "button";
      u.innerHTML = icon("undo", "icon-xs") + " Undo";
      u.addEventListener("click", function () { opts.undo(); dismiss(); });
      el.appendChild(u);
    }
    if (opts.href) {
      var a = document.createElement("a");
      a.className = "tbtn"; a.href = opts.href; a.textContent = opts.hrefLabel || "Open";
      el.appendChild(a);
    }
    var x = document.createElement("button");
    x.type = "button"; x.className = "x"; x.setAttribute("aria-label", "Dismiss");
    x.innerHTML = icon("x", "icon-xs");
    x.addEventListener("click", dismiss);
    el.appendChild(x);
    box.appendChild(el);
    while (box.children.length > 3) box.removeChild(box.firstChild);
    var timer = opts.sticky ? null : setTimeout(dismiss, opts.timeout || (opts.undo ? 7000 : 4500));
    el.addEventListener("mouseenter", function () { clearTimeout(timer); });
    el.addEventListener("mouseleave", function () { if (!opts.sticky) timer = setTimeout(dismiss, 2500); });
    function dismiss() {
      clearTimeout(timer);
      if (!el.parentNode) return;
      el.classList.add("out");
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 220);
    }
    return { el: el, dismiss: dismiss, set: function (m, k) { el.querySelector(".msg").textContent = m; if (k) el.className = "toast " + k; } };
  }
  window.alfredFlash = function (m, bad) { toast(m, { kind: bad ? "bad" : "ok" }); };

  // ===================================================================
  // overlays: the drawer, palette and dialogs, cloned from <template>s
  // ===================================================================

  var stack = [];

  function openOverlay(name, opts) {
    opts = opts || {};
    var existing = stack.filter(function (o) { return o.name === name; })[0];
    if (existing) return existing;
    var tpl = $("#tpl-" + name);
    if (!tpl) return null;
    var wrap = document.createElement("div");
    wrap.className = "overlay overlay-" + name;
    wrap.appendChild(tpl.content.cloneNode(true));
    document.body.appendChild(wrap);
    var entry = { name: name, el: wrap, onClose: opts.onClose, returnFocus: document.activeElement };
    stack.push(entry);
    $$("[data-close]", wrap).forEach(function (b) { b.addEventListener("click", function () { closeOverlay(entry); }); });
    if (name !== "drawer") document.documentElement.style.overflow = "hidden";
    return entry;
  }

  function closeOverlay(entry) {
    entry = entry || stack[stack.length - 1];
    if (!entry) return;
    stack = stack.filter(function (o) { return o !== entry; });
    if (entry.onClose) entry.onClose();
    if (entry.el.parentNode) entry.el.parentNode.removeChild(entry.el);
    if (!stack.some(function (o) { return o.name !== "drawer"; })) document.documentElement.style.overflow = "";
    if (entry.returnFocus && entry.returnFocus.focus && document.contains(entry.returnFocus)) {
      try { entry.returnFocus.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    }
  }

  function topOverlay() { return stack[stack.length - 1]; }
  function overlayOpen(name) { return stack.some(function (o) { return o.name === name; }); }

  // ===================================================================
  // status and sync
  // ===================================================================

  var tracked = {};          // intent_id -> {task, field, label, restore}
  var lastSig = "";
  var lastDrain = BOOT.lastDrain || "";
  var syncTimer = null;
  var refreshWanted = false;

  function statusOpen() { var p = $("#status-pop"); return p && !p.hidden; }

  function toggleStatus(force) {
    var pop = $("#status-pop"), btn = $("#status .status-pill");
    if (!pop) return;
    var open = force === undefined ? pop.hidden : force;
    pop.hidden = !open;
    if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function refreshStatus() {
    return fetch("/api/status").then(function (r) { return r.ok ? r.text() : ""; }).then(function (text) {
      if (!text) return;
      var frag = html(text);
      var fresh = frag.querySelector("#status");
      var cur = $("#status");
      if (!fresh || !cur) return;
      var pill = cur.querySelector(".status-pill"), newPill = fresh.querySelector(".status-pill");
      if (pill && newPill) { pill.className = newPill.className; pill.innerHTML = newPill.innerHTML; }
      if (!statusOpen()) {
        var pop = cur.querySelector("#status-pop"), np = fresh.querySelector("#status-pop");
        if (pop && np) pop.innerHTML = np.innerHTML;
      }
    }).catch(function () {});
  }

  function setReviewCount(n) {
    var nav = $("#nav-review");
    if (nav) {
      var b = nav.querySelector(".nav-badge");
      if (n && !b) { b = document.createElement("span"); b.className = "nav-badge"; nav.appendChild(b); }
      if (b) { if (n) b.textContent = n; else b.parentNode.removeChild(b); }
    }
    document.title = document.title.replace(/^\(\d+\)\s*/, "");
    if (n) document.title = "(" + n + ") " + document.title;
    var fav = $("#favicon");
    if (fav) {
      var want = n ? "favicon-dot.svg" : "favicon.svg";
      if (fav.getAttribute("href").indexOf(want) < 0) fav.setAttribute("href", "/static/" + want);
    }
  }

  function poll() {
    clearTimeout(syncTimer);
    return fetch("/api/sync", { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (st) {
        if (!st) return;
        var pendingIds = {}, failedById = {};
        (st.pending || []).forEach(function (p) { pendingIds[p.intent_id] = p; });
        (st.failed || []).forEach(function (f) { failedById[f.intent_id] = f; });
        Object.keys(tracked).forEach(function (id) {
          var t = tracked[id];
          if (pendingIds[id]) return;
          delete tracked[id];
          if (failedById[id]) {
            toast((t.label || "An edit") + " could not be applied: " + (failedById[id].error || "it changed underneath"),
                  { kind: "bad", sticky: true, href: "/review", hrefLabel: "Review" });
            if (t.restore) t.restore();
          } else {
            markSaved(t.task);
            refreshWanted = true;
          }
        });
        if (st.blocked && Object.keys(tracked).length && !poll.blockedShown) {
          poll.blockedShown = true;
          toast("Writes are paused: " + st.blocked + ". They resume on their own once the repo is clean.", { kind: "bad", sticky: true });
        }
        setReviewCount(st.review || 0);
        if (st.signature !== lastSig) { lastSig = st.signature; refreshStatus(); }
        if (st.last_drain && st.last_drain !== lastDrain) {
          lastDrain = st.last_drain;
          refreshWanted = true;
        }
        if (refreshWanted) softRefresh();
      })
      .catch(function () {})
      .then(function () {
        var fast = Object.keys(tracked).length > 0 || refreshWanted;
        syncTimer = setTimeout(poll, document.hidden ? 20000 : (fast ? 1500 : 5000));
      });
  }

  function track(intentId, info) {
    if (!intentId) return;
    tracked[intentId] = info;
    clearTimeout(syncTimer);
    syncTimer = setTimeout(poll, 900);
    refreshStatus();
  }

  function cancelIntent(id) {
    return fetch("/pending/" + encodeURIComponent(id), { method: "DELETE" })
      .then(function (r) {
        if (!r.ok) throw new Error("It is already being written.");
        delete tracked[id];
        refreshStatus();
        return true;
      });
  }

  function markSaved(taskId) {
    $$('[data-id="' + cssEsc(taskId) + '"]').forEach(function (el) {
      el.classList.remove("is-pending");
      var dot = el.querySelector(".pending-dot"); if (dot) dot.parentNode.removeChild(dot);
      el.classList.add("just-saved");
      setTimeout(function () { el.classList.remove("just-saved"); }, 1300);
    });
  }

  function cssEsc(s) { return window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/"/g, '\\"'); }

  // Bring the page in line with what was just written, in place. Skipped
  // while you are typing or dragging, and retried on the next poll.
  var refreshing = false;
  function softRefresh() {
    if (refreshing) return;
    var active = document.activeElement;
    var busy = (active && typing(active) && active.value) || $(".sortable-chosen") ||
      $$("textarea").some(function (t) { return t.value !== t.defaultValue; }) || overlayOpen("palette") || overlayOpen("quickadd");
    if (busy) return;
    refreshing = true;
    refreshWanted = false;
    fetch(location.href)
      .then(function (r) { return r.ok ? r.text() : ""; })
      .then(function (text) {
        if (!text) return;
        var doc = new DOMParser().parseFromString(text, "text/html");
        var main = doc.querySelector("#main"), cur = $("#main");
        if (!main || !cur) return;
        var cursorId = cursorItem() && cursorItem().dataset.id;
        var scroll = window.scrollY;
        var filterState = $$("[data-filter]").map(function (f) { return [f.dataset.filter + (f.dataset.value || ""), f.value, f.getAttribute("aria-pressed")]; });
        cur.innerHTML = main.innerHTML;
        ["nav.nav", ".side-proj"].forEach(function (sel) {
          var a = $(sel), b = doc.querySelector(sel);
          if (a && b) a.innerHTML = b.innerHTML;
        });
        filterState.forEach(function (st) {
          $$("[data-filter]").forEach(function (f) {
            if (f.dataset.filter + (f.dataset.value || "") !== st[0]) return;
            if (f.tagName === "BUTTON") f.setAttribute("aria-pressed", st[2]); else f.value = st[1];
          });
        });
        wire(cur);
        applyFilters(false);
        if (cursorId) setCursorById(cursorId, false);
        window.scrollTo(0, scroll);
        var dr = drawerTask();
        if (dr && !$(".overlay-drawer textarea:focus, .overlay-drawer input:focus")) loadPanel(dr, true);
        index = null;
      })
      .catch(function () {})
      .then(function () { refreshing = false; });
  }

  // ===================================================================
  // task edits
  // ===================================================================

  var FIELD_ATTR = { deadline: "deadline", focus_today: "focus",
                     status: "status", priority: "priority", project: "project" };
  var FIELD_LABEL = { deadline: "Deadline", focus_today: "Focus today",
                      status: "Status", priority: "Priority", project: "Project", deprioritized: "Deprioritized",
                      review: "Review list", jira: "Ticket", pr: "PR", kind: "Kind" };

  function taskTitle(id) {
    var el = $('[data-id="' + cssEsc(id) + '"][data-title]') || $('.tp[data-task="' + cssEsc(id) + '"]');
    return el ? el.dataset.title : "Task";
  }

  function currentBase(id, field) {
    var panel = $('.tp[data-task="' + cssEsc(id) + '"]');
    if (panel) {
      var c = panel.querySelector('[data-field="' + field + '"], [data-toggle="' + field + '"]');
      if (c) return c.dataset.base || "";
    }
    var row = $('[data-id="' + cssEsc(id) + '"][data-title]');
    if (row && FIELD_ATTR[field]) return row.dataset[FIELD_ATTR[field]] || "";
    return "";
  }

  function describe(field, value) {
    var name = FIELD_LABEL[field] || field;
    if (field === "status") return value === "done" ? "Marked done" : "Status set to " + value;
    if (field === "deadline") return value ? "Due " + niceDate(value) : "Deadline cleared";
    if (field === "focus_today") return value ? "Added to today" : "Removed from today";
    if (field === "deprioritized" || field === "review")
      return (value === "1" ? "Marked " : "Cleared ") + name.toLowerCase();
    if (field === "project") return value ? "Moved to " + (PROJECTS[value] || value) : "Project cleared";
    if (field === "priority") return value ? "Priority " + value : "Unranked";
    return name + (value ? " set" : " cleared");
  }

  // Reflect a change everywhere the task shows, before the server agrees.
  // `settled` is for Undo and failures: put the value back with no pending mark.
  function applyLocal(id, field, value, settled) {
    var sel = '[data-id="' + cssEsc(id) + '"]';
    $$(sel).forEach(function (el) {
      if (!el.dataset.title) return;
      if (FIELD_ATTR[field]) el.dataset[FIELD_ATTR[field]] = value;
      var meta = el.querySelector(".row-meta, .kcard-meta");
      el.classList.toggle("is-pending", !settled);
      var pd = meta && meta.querySelector(".pending-dot");
      if (settled && pd) pd.parentNode.removeChild(pd);
      if (!settled && meta && !pd) meta.insertAdjacentHTML("afterbegin", '<span class="pending-dot" title="Waiting to be written"></span>');
      if (field === "status") el.classList.toggle("is-done", value === "done");
      if (field === "deadline" && meta) {
        var old = meta.querySelector(".due"); if (old) old.parentNode.removeChild(old);
        var slot = meta.querySelector(".due-slot") || meta;
        if (value) slot.insertAdjacentHTML("beforeend", dueChip(value));
        el.classList.toggle("is-overdue", !!value && dayDiff(value, iso(todayDate())) < 0);
      }
      if (field === "focus_today") {
        var on = value === iso(todayDate());
        var btn = el.querySelector(".focus-btn"); if (btn) btn.setAttribute("aria-pressed", on ? "true" : "false");
        var mark = el.querySelector(".focus-on");
        if (on && !mark && meta && el.classList.contains("kcard")) meta.insertBefore(html('<span class="focus-on" title="Flagged for today">' + icon("target", "icon-sm") + "</span>"), meta.querySelector(".grow"));
        if (!on && mark) mark.parentNode.removeChild(mark);
      }
      if (field === "project") {
        var chip = el.querySelector(".chip-proj");
        if (chip && value) { chip.lastChild.textContent = PROJECTS[value] || value; chip.href = "/projects/" + value; }
      }
      if (field === "priority") {
        var rk = el.querySelector(".rank");
        if (value && rk) rk.textContent = value;
      }
    });
    var panel = $('.tp[data-task="' + cssEsc(id) + '"]');
    if (panel) {
      var c = panel.querySelector('[data-field="' + field + '"]');
      if (c) { c.dataset.base = value; if (c.value !== value) c.value = value; c.classList.toggle("field-pending", !settled); }
      var pv = (c || panel.querySelector('[data-toggle="' + field + '"]') || {}).closest ? (c || panel.querySelector('[data-toggle="' + field + '"]')).closest(".prop-v") : null;
      if (pv && value && value !== "0") { pv.removeAttribute("data-empty"); if (pv.previousElementSibling) pv.previousElementSibling.removeAttribute("data-empty"); }
      var tg = panel.querySelector('[data-toggle="' + field + '"]');
      if (tg) {
        tg.dataset.base = value;
        var pressed = field === "focus_today" ? value === tg.dataset.on : value === "1";
        tg.setAttribute("aria-pressed", pressed ? "true" : "false");
        if (pressed) tg.removeAttribute("data-off");
        tg.classList.toggle("field-pending", !settled);
        if (field === "focus_today") tg.textContent = pressed ? "Flagged for today" : "Make progress today";
      }
      if (field === "deadline") {
        var chipD = panel.querySelector('[data-field="deadline"] + .due');
        if (chipD) chipD.parentNode.removeChild(chipD);
        var inp = panel.querySelector('[data-field="deadline"]');
        if (inp && value) inp.insertAdjacentHTML("afterend", dueChip(value));
      }
    }
  }

  // One field on one task: one task.update intent with its base.
  function setField(id, field, value, opts) {
    opts = opts || {};
    value = value == null ? "" : String(value);
    var base = opts.base !== undefined ? opts.base : currentBase(id, field);
    if (base === value && !opts.force) return Promise.resolve(null);
    applyLocal(id, field, value);
    var label = describe(field, value);
    return postJSON("/api/tasks/" + encodeURIComponent(id) + "/field", { field: field, value: value, base: base })
      .then(function (res) {
        var restore = function () { applyLocal(id, field, base, true); };
        track(res.intent_id, { task: id, field: field, label: label + " on " + taskTitle(id), restore: restore });
        if (!opts.quiet) {
          toast(label + " · " + taskTitle(id), {
            undo: function () {
              cancelIntent(res.intent_id).then(function () { restore(); toast("Undone", { kind: "info" }); })
                .catch(function (e) { toast(e.message, { kind: "bad" }); });
            }
          });
        }
        return res;
      })
      .catch(function (e) {
        applyLocal(id, field, base, true);
        toast(e.message, { kind: "bad" });
        throw e;
      });
  }

  function bulk(ids, field, value) {
    ids = ids.slice();
    var bases = {};
    ids.forEach(function (id) { bases[id] = currentBase(id, field); });
    ids.forEach(function (id) { applyLocal(id, field, value); });
    return postJSON("/api/bulk", { ids: ids, field: field, value: value, bases: bases })
      .then(function (res) {
        var made = res.made || [];
        made.forEach(function (m) {
          track(m.intent_id, { task: m.id, field: field, label: describe(field, value) + " on " + taskTitle(m.id),
                               restore: function () { applyLocal(m.id, field, bases[m.id], true); } });
        });
        toast(describe(field, value) + " · " + made.length + " task" + (made.length === 1 ? "" : "s"), {
          undo: function () {
            Promise.all(made.map(function (m) {
              return cancelIntent(m.intent_id).then(function () { applyLocal(m.id, field, bases[m.id], true); }).catch(function () { return null; });
            })).then(function () { toast("Undone", { kind: "info" }); });
          }
        });
        if (res.skipped && res.skipped.length) toast(res.skipped.length + " skipped: " + res.skipped.join(", "), { kind: "bad" });
        clearSelection();
      })
      .catch(function (e) {
        ids.forEach(function (id) { applyLocal(id, field, bases[id], true); });
        toast(e.message, { kind: "bad" });
      });
  }

  // The verbs, on the cursor task, the open task, or a selection.
  function targets() {
    if (selected.size) return Array.from(selected);
    var dt = drawerTask();
    if (dt && (overlayOpen("drawer") && (!cursorItem() || document.activeElement && document.activeElement.closest(".drawer")))) return [dt];
    var c = cursorItem();
    if (c) return [c.dataset.id];
    if (dt) return [dt];
    var page = $(".task-page .tp");
    return page ? [page.dataset.task] : [];
  }

  function verb(field, compute) {
    var ids = targets();
    if (!ids.length) { toast("Pick a task first: move with J and K.", { kind: "info" }); return; }
    if (ids.length === 1) setField(ids[0], field, compute(ids[0])).catch(function () {});
    else bulk(ids, field, compute(ids[0]));
  }

  function doDone() { verb("status", function () { return "done"; }); }
  function doFocus() {
    var t = iso(todayDate());
    verb("focus_today", function (id) { return currentBase(id, "focus_today") === t ? "" : t; });
  }

  // ===================================================================
  // rows, cursor and selection
  // ===================================================================

  var cursor = -1;
  var selected = new Set();

  function items() {
    return $$("#main [data-id][data-title], #main [data-card]").filter(function (el) {
      return !el.classList.contains("filtered-out") && el.offsetParent !== null && !el.closest(".collapsed");
    });
  }
  function cursorItem() { var all = items(); return all[cursor] || null; }

  function setCursor(i, scroll) {
    var all = items();
    if (!all.length) return;
    i = Math.max(0, Math.min(all.length - 1, i));
    $$(".is-cursor").forEach(function (el) { el.classList.remove("is-cursor"); });
    cursor = i;
    var el = all[i];
    el.classList.add("is-cursor");
    if (scroll !== false) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
    if (overlayOpen("drawer") && el.dataset.id && el.dataset.title) openTask(el.dataset.id);
  }
  function setCursorById(id, scroll) {
    var all = items();
    for (var i = 0; i < all.length; i++) if (all[i].dataset.id === id) { setCursor(i, scroll); return; }
  }

  function toggleSelect(el) {
    if (!el || !el.dataset.id || !el.dataset.title) return;
    var id = el.dataset.id;
    if (selected.has(id)) selected.delete(id); else selected.add(id);
    $$('[data-id="' + cssEsc(id) + '"]').forEach(function (r) { r.classList.toggle("is-selected", selected.has(id)); });
    renderBulk();
  }
  function clearSelection() {
    selected.clear();
    $$(".is-selected").forEach(function (el) { el.classList.remove("is-selected"); });
    renderBulk();
  }

  function renderBulk() {
    var bar = $("#bulkbar");
    if (!selected.size) { if (bar) bar.parentNode.removeChild(bar); return; }
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "bulkbar"; bar.className = "bulkbar"; bar.setAttribute("role", "toolbar"); bar.setAttribute("aria-label", "Selected tasks");
      bar.innerHTML = '<span class="n"></span><span class="sep"></span>' +
        '<button class="btn btn-sm btn-ghost" data-bulk="done">' + icon("check", "icon-xs") + ' Done <kbd>D</kbd></button>' +
        '<button class="btn btn-sm btn-ghost" data-bulk="focus">' + icon("target", "icon-xs") + ' Today <kbd>F</kbd></button>' +
        '<button class="btn btn-sm btn-ghost" data-bulk="deadline">' + icon("calendar", "icon-xs") + ' Deadline <kbd>S</kbd></button>' +
        '<button class="btn btn-sm btn-ghost" data-bulk="project">' + icon("folder", "icon-xs") + ' Project <kbd>M</kbd></button>' +
        '<span class="sep"></span><button class="icon-btn sm" data-bulk="clear" aria-label="Clear selection" title="Clear  (Esc)">' + icon("x", "icon-xs") + "</button>";
      document.body.appendChild(bar);
      bar.addEventListener("click", function (e) {
        var b = e.target.closest("[data-bulk]"); if (!b) return;
        var k = b.dataset.bulk;
        if (k === "clear") clearSelection();
        else if (k === "done") doDone();
        else if (k === "focus") bulk(Array.from(selected), "focus_today", iso(todayDate()));
        else if (k === "deadline") openPalette("deadline");
        else if (k === "project") openPalette("project");
      });
    }
    bar.querySelector(".n").textContent = selected.size + " selected";
  }

  // ===================================================================
  // the drawer
  // ===================================================================

  var drawerEntry = null;
  function drawerTask() { return drawerEntry && drawerEntry.task; }

  function openTask(id, opts) {
    opts = opts || {};
    if (!drawerEntry || !overlayOpen("drawer")) {
      drawerEntry = openOverlay("drawer", {
        onClose: function () {
          $$(".is-open").forEach(function (el) { el.classList.remove("is-open"); });
          var u = new URL(location.href); u.searchParams.delete("task");
          history.replaceState(history.state, "", u.pathname + u.search + u.hash);
          drawerEntry = null;
        }
      });
      $(".drawer [data-act=prev]", drawerEntry.el).addEventListener("click", function () { stepTask(-1); });
      $(".drawer [data-act=next]", drawerEntry.el).addEventListener("click", function () { stepTask(1); });
    }
    if (drawerEntry.task === id && !opts.reload) return;
    drawerEntry.task = id;
    $$(".is-open").forEach(function (el) { el.classList.remove("is-open"); });
    $$('[data-id="' + cssEsc(id) + '"]').forEach(function (el) { el.classList.add("is-open"); });
    var u = new URL(location.href); u.searchParams.set("task", id);
    history.replaceState(history.state, "", u.pathname + u.search + u.hash);
    $("[data-full]", drawerEntry.el).href = "/tasks/" + id;
    loadPanel(id, false);
  }

  function loadPanel(id, quiet) {
    if (!drawerEntry) return;
    var body = $(".drawer-body", drawerEntry.el);
    if (!quiet) body.innerHTML = '<div class="drawer-loading"><span class="spinner"></span> Loading…</div>';
    var wasEditing = quiet && !!$(".props.editing", body);
    fetch("/tasks/" + encodeURIComponent(id) + "/panel").then(function (r) { return r.text(); }).then(function (text) {
      if (!drawerEntry || drawerEntry.task !== id) return;
      body.innerHTML = text;
      if (!quiet) body.scrollTop = 0;
      var crumb = $("[data-crumb]", drawerEntry.el);
      var tp = $(".tp", body);
      if (wasEditing) editDetails(tp, true);
      if (crumb && tp) {
        var ps = tp.querySelector('[data-field="project"]');
        crumb.textContent = ps && ps.value ? ps.options[ps.selectedIndex].text : "Task";
      }
      wire(body);
    }).catch(function () { body.innerHTML = '<div class="drawer-loading">Could not load this task.</div>'; });
  }

  function stepTask(dir) {
    var all = items().filter(function (el) { return el.dataset.title; });
    if (!all.length) return;
    var id = drawerTask();
    var i = all.findIndex(function (el) { return el.dataset.id === id; });
    var next = all[Math.max(0, Math.min(all.length - 1, (i < 0 ? 0 : i + dir)))];
    if (next) { setCursorById(next.dataset.id); openTask(next.dataset.id); }
  }

  // ===================================================================
  // composers and small forms
  // ===================================================================

  function grow(area) {
    if (!area) return;
    area.style.height = "auto";
    area.style.height = Math.min(area.scrollHeight, 240) + "px";
  }

  function submitCompose(form) {
    var area = form.querySelector("textarea");
    var text = area ? area.value.trim() : "";
    if (!text) { if (area) area.focus(); return; }
    var kind = form.dataset.compose;
    var btn = form.querySelector(".send");
    if (btn) btn.disabled = true;
    postForm(form.getAttribute("action"), form).then(function (res) {
      area.value = ""; grow(area);
      var result = form.querySelector(".composer-result");
      if (kind === "ask" || kind === "ask-modal") {
        var item = html(res.html).firstElementChild;
        var list = form.dataset.target && $(form.dataset.target);
        if (list && item) list.insertBefore(item, list.firstChild);
        if (item) watchAsk(item.dataset.ask);
        toast("Sent. Alfred will reply here.", { kind: "info" });
      } else {
        if (result) { result.innerHTML = res.html; wire(result); }
        if (kind === "note") {
          var log = form.parentNode.querySelector("[data-log]");
          if (log) {
            var li = document.createElement("li");
            li.className = "tl-item pending";
            li.innerHTML = '<span class="tl-dot" aria-hidden="true"></span><div><div class="tl-when">Now <span class="who">waiting to be written</span></div><div class="tl-what"></div></div>';
            li.querySelector(".tl-what").textContent = text;
            log.insertBefore(li, log.firstChild);
          }
          setTimeout(poll, 1200);
        }
      }
    }).catch(function (e) {
      toast(e.message, { kind: "bad" });
    }).then(function () { if (btn) btn.disabled = false; });
  }

  // ===================================================================
  // sorting. One request carries the whole resulting order.
  // ===================================================================

  function wireSortables(root) {
    if (typeof Sortable === "undefined") return;
    $$(".sortable", root).forEach(function (list) {
      if (list.dataset.sortable) return;
      list.dataset.sortable = "1";
      Sortable.create(list, {
        handle: ".grip", animation: 160, ghostClass: "sortable-ghost", chosenClass: "sortable-chosen",
        // A drag across the focus and ranked lists would change which section
        // a task is in, which is a scheduling decision. Keep drags inside.
        group: { name: list.dataset.scope, pull: false, put: false },
        onEnd: function (ev) {
          if (ev.oldIndex === ev.newIndex) return;
          // A row marked done a moment ago is leaving the list. Keep it out
          // of the order so it never gets a position.
          var ids = $$(":scope > [data-id]:not(.is-done)", list).map(function (li) { return li.dataset.id; });
          var scope = list.dataset.scope || "board";
          renumber(list, scope);
          postJSON("/rank", { order: ids, scope: scope }).catch(function (e) {
            // /rank answers 204 with no body; postJSON treats that as ok.
            if (e) toast(e.message, { kind: "bad" });
          });
          ids.forEach(function (id) { $$('[data-id="' + cssEsc(id) + '"]', list).forEach(function (el) { el.classList.add("is-pending"); }); });
          refreshWanted = false;
          setTimeout(poll, 1000);
          toast(scope.indexOf("project:") === 0 ? "Order saved for " + (PROJECTS[scope.slice(8)] || scope.slice(8))
                                               : "Reordered. " + ids.length + " tasks renumbered.");
        }
      });
    });
    $$("[data-sortable-projects]", root).forEach(function (box) {
      if (box.dataset.sortable) return;
      box.dataset.sortable = "1";
      Sortable.create(box, {
        handle: ".grip-sec", draggable: "[data-slug]", animation: 160, ghostClass: "sortable-ghost",
        onEnd: function (ev) { if (ev.oldIndex !== ev.newIndex) sendProjectOrder(box); }
      });
    });
    $$("[data-sortable-cards]", root).forEach(function (box) {
      if (box.dataset.sortable) return;
      box.dataset.sortable = "1";
      Sortable.create(box, {
        handle: ".grip", draggable: "[data-slug]", animation: 160, ghostClass: "sortable-ghost",
        onEnd: function (ev) { if (ev.oldIndex !== ev.newIndex) sendProjectOrder(box); }
      });
    });
  }

  function renumber(list, scope) {
    if (scope !== "focus" && scope !== "ranked") return;
    var start = 1;
    if (scope === "ranked") {
      var focus = $('[data-scope="focus"]');
      start = focus ? focus.children.length + 1 : 1;
    }
    $$(":scope > [data-id] .rank", list).forEach(function (r, i) { r.textContent = start + i; });
  }

  function sendProjectOrder(box) {
    var slugs = $$("[data-slug]", box).map(function (s) { return s.dataset.slug; });
    postJSON("/projects/rank", { order: slugs })
      .then(function () { toast("Project order saved"); setTimeout(poll, 1000); })
      .catch(function (e) { toast(e.message || "Could not reorder projects.", { kind: "bad" }); });
  }

  // ===================================================================
  // filters. State lives in the URL, so a filtered view can be shared.
  // ===================================================================

  function filterState() {
    var st = {};
    $$("[data-filter]").forEach(function (f) {
      var k = f.dataset.filter;
      if (f.tagName === "BUTTON") { if (f.getAttribute("aria-pressed") === "true") st[k] = f.dataset.value || "1"; }
      else if (f.value) st[k] = f.value;
    });
    return st;
  }

  function loadFiltersFromUrl() {
    var params = new URL(location.href).searchParams;
    $$("[data-filter]").forEach(function (f) {
      var v = params.get(f.dataset.filter);
      if (v == null) return;
      if (f.tagName === "BUTTON") f.setAttribute("aria-pressed", (f.dataset.value || "1") === v ? "true" : "false");
      else f.value = v;
    });
  }

  function applyFilters(updateUrl) {
    if (!$("[data-filters]")) return;
    var st = filterState();
    var q = (st.q || "").toLowerCase().trim();
    var today = iso(todayDate());
    var weekEnd = iso(addDays(todayDate(), 7));
    var shown = 0, total = 0;
    $$("#main [data-list] > [data-id], #main [data-list] [data-id][data-title]").forEach(function (el) {
      total++;
      var d = el.dataset, ok = true;
      if (q) {
        var hay = ((d.title || "") + " " + (d.refs || "") + " " + (PROJECTS[d.project] || d.project || "")).toLowerCase();
        ok = q.split(/\s+/).every(function (w) { return hay.indexOf(w) >= 0; });
      }
      if (ok && st.refs) ok = !!d.refs;
      if (ok && st.project) ok = d.project === st.project;
      if (ok && st.human) ok = d.auto === "0";
      if (ok && st.due === "overdue") ok = !!d.deadline && d.deadline < today;
      if (ok && st.due === "week") ok = !!d.deadline && d.deadline >= today && d.deadline <= weekEnd;
      el.classList.toggle("filtered-out", !ok);
      if (ok) shown++;
    });
    $$("#main [data-section]").forEach(function (sec) {
      var any = $$("[data-id]", sec).some(function (el) { return !el.classList.contains("filtered-out"); });
      sec.hidden = !any;
    });
    $$("#main [data-alpha]").forEach(function (h) { h.hidden = !!q; });
    var none = $("#main [data-no-match]");
    if (none) none.hidden = shown > 0 || total === 0;
    var count = $("#main [data-count]");
    var active = Object.keys(st).length > 0;
    if (count) { count.hidden = !active; count.textContent = shown + " of " + total; }
    renderActiveFilters(st);
    if (updateUrl) {
      var u = new URL(location.href);
      ["q", "due", "refs", "project", "human"].forEach(function (k) { u.searchParams.delete(k); });
      Object.keys(st).forEach(function (k) { u.searchParams.set(k, st[k]); });
      history.replaceState(history.state, "", u.pathname + u.search);
    }
    cursor = -1;
  }

  var FILTER_LABEL = { refs: "Has a PR or ticket", human: "Yours only" };
  function renderActiveFilters(st) {
    var box = $("#main [data-active-filters]");
    if (!box) return;
    box.innerHTML = Object.keys(st).filter(function (k) { return k !== "q"; }).map(function (k) {
      var label = k === "project" ? "Project: " + (PROJECTS[st[k]] || st[k])
        : k === "due" ? (st[k] === "overdue" ? "Overdue" : "Due this week") : (FILTER_LABEL[k] || k);
      return '<button type="button" class="fchip-on" data-clear-filter="' + esc(k) + '" title="Remove this filter">' +
        esc(label) + icon("x", "icon-xs") + "</button>";
    }).join("");
  }

  function setFilter(key, value) {
    $$('[data-filter="' + key + '"]').forEach(function (f) {
      if (f.tagName === "BUTTON") f.setAttribute("aria-pressed", value && (f.dataset.value || "1") === value ? "true" : "false");
      else f.value = value || "";
    });
    applyFilters(true);
  }

  function clearFilters() {
    $$("[data-filter]").forEach(function (f) { if (f.tagName === "BUTTON") f.setAttribute("aria-pressed", "false"); else f.value = ""; });
    applyFilters(true);
  }

  // ===================================================================
  // the command palette
  // ===================================================================

  var index = null;
  function loadIndex() {
    if (index) return Promise.resolve(index);
    return fetch("/api/index").then(function (r) { return r.json(); }).then(function (d) { index = d; return d; })
      .catch(function () { return { tasks: [], projects: [], people: [] }; });
  }

  function score(text, q) {
    // Contiguous substring wins; then word starts; then a subsequence.
    text = text.toLowerCase();
    if (!q) return 1;
    var i = text.indexOf(q);
    if (i === 0) return 100;
    if (i > 0) return (text[i - 1] === " " ? 80 : 60) - Math.min(i, 30) / 10;
    var words = q.split(/\s+/);
    if (words.length > 1 && words.every(function (w) { return text.indexOf(w) >= 0; })) return 50;
    var ti = 0, gaps = 0;
    for (var qi = 0; qi < q.length; qi++) {
      var found = text.indexOf(q[qi], ti);
      if (found < 0) return 0;
      gaps += found - ti; ti = found + 1;
    }
    // A loose subsequence ("star" in "Sam Sample") is noise.
    if (q.length < 3 || gaps > q.length * 2) return 0;
    return Math.max(1, 30 - gaps / 3);
  }

  function hl(text, q) {
    if (!q) return esc(text);
    var i = text.toLowerCase().indexOf(q);
    if (i < 0) return esc(text);
    return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
  }

  function pageActions() {
    return [
      { label: "Go home", ic: "today", keys: "G H", run: function () { location.href = "/"; } },
      { label: "Go to Board", ic: "board", keys: "G B", run: function () { location.href = "/board"; } },
      { label: "Board by project", ic: "columns", run: function () { location.href = "/board?view=projects"; } },
      { label: "Board by deadline", ic: "gantt", run: function () { location.href = "/board?view=timeline"; } },
      { label: "Reading list", ic: "book", keys: "G R", run: function () { location.href = "/board?view=reading"; } },
      { label: "Go to Projects", ic: "folder", keys: "G P", run: function () { location.href = "/projects"; } },
      { label: "Go to People", ic: "users", keys: "G E", run: function () { location.href = "/people"; } },
      { label: "Go to Log", ic: "clock", keys: "G L", run: function () { location.href = "/log"; } },
      { label: "Go to Review", ic: "inbox", keys: "G V", run: function () { location.href = "/review"; } },
      { label: "Commit history", ic: "commit", keys: "G C", run: function () { location.href = "/history"; } }
    ];
  }

  function baseActions() {
    var out = [
      { label: "New task", ic: "plus", keys: "N", run: function () { openQuickAdd(); } },
      { label: "Tell Alfred", ic: "sparkle", keys: "T", run: function () { openAsk(); } },
      { label: "Write queued edits now", ic: "refresh", run: function () { doSync(); } },
      { label: "Check every source now", ic: "search", run: function () { doSweep(); } },
      { label: "Show sync status", ic: "refresh", run: function () { setTimeout(function () { toggleStatus(true); }, 0); } },
      { label: "Toggle light and dark", ic: "moon", run: function () { toggleTheme(); } },
      { label: "Toggle compact rows", ic: "density", run: function () { toggleDensity(); } },
      { label: "Toggle sidebar", ic: "menu", keys: "⌘ \\", run: function () { toggleSidebar(); } },
      { label: "Keyboard shortcuts", ic: "keyboard", keys: "?", run: function () { openShortcuts(); } }
    ];
    if ($("[data-filters] [data-filter=refs]")) {
      out = out.concat([
        { label: "Filter: overdue", ic: "filter", run: function () { setFilter("due", "overdue"); } },
        { label: "Filter: due this week", ic: "filter", run: function () { setFilter("due", "week"); } },
        { label: "Filter: has a PR or ticket", ic: "filter", run: function () { setFilter("refs", "1"); } },
        { label: "Clear filters", ic: "x", run: clearFilters }
      ]);
    }
    var ids = targets();
    if (ids.length) {
      var n = ids.length === 1 ? "“" + taskTitle(ids[0]).slice(0, 48) + (taskTitle(ids[0]).length > 48 ? "…" : "") + "”" : ids.length + " tasks";
      out = [
        { label: "Mark done: " + n, ic: "check", keys: "D", run: doDone },
        { label: "Toggle focus today: " + n, ic: "target", keys: "F", run: doFocus },
        { label: "Set deadline: " + n, ic: "calendar", keys: "S", run: function () { openPalette("deadline"); }, keep: true },
        { label: "Move to project: " + n, ic: "folder", keys: "M", run: function () { openPalette("project"); }, keep: true },
        { label: "Clear deadline: " + n, ic: "x", run: function () { verb("deadline", function () { return ""; }); } }
      ].concat(out);
    }
    return out;
  }

  var pal = null;

  function openPalette(mode) {
    var entry = topOverlay() && topOverlay().name === "palette" ? topOverlay() : openOverlay("palette");
    if (!entry) return;
    var input = $(".pal-input", entry.el);
    var list = $(".pal-list", entry.el);
    var preview = $(".pal-preview", entry.el);
    pal = { entry: entry, mode: mode || "root", sel: 0, results: [] };
    input.value = "";
    input.placeholder = mode === "deadline" ? "When? today, fri, next mon, +3d, oct 20, 2026-11-02. Empty clears it."
      : mode === "project" ? "Move to which project?" : "Type a command, or search tasks, projects and people";
    preview.hidden = mode !== "deadline";
    function render() {
      var q = input.value.trim().toLowerCase();
      var groups = [];
      if (pal.mode === "deadline") {
        var when = parseWhen(input.value);
        preview.innerHTML = when === null ? '<span class="err">That is not one date I can read.</span>'
          : when === "" ? "Clears the deadline." : icon("calendar", "icon-sm") + " <b>" + esc(niceDate(when)) + "</b> " + dueChip(when);
        var picks = ["today", "tomorrow", "fri", "next mon", "+1w", "eom"].map(function (w) {
          var d = parseWhen(w);
          return { label: w.replace(/^./, function (c) { return c.toUpperCase(); }), aside: niceDate(d), ic: "calendar", run: function () { setDeadline(d); } };
        });
        if (when) picks.unshift({ label: "Set to " + niceDate(when), ic: "check", run: function () { setDeadline(when); } });
        if (when === "" && q === "") picks.push({ label: "Clear the deadline", ic: "x", run: function () { setDeadline(""); } });
        groups.push(["Deadline", picks]);
      } else if (pal.mode === "project") {
        groups.push(["Projects", Object.keys(PROJECTS).map(function (slug) {
          return { label: PROJECTS[slug], ic: "folder", s: score(PROJECTS[slug] + " " + slug, q), dot: slug,
                   run: function () { verb("project", function () { return slug; }); } };
        }).filter(function (x) { return x.s > 0; }).sort(function (a, b) { return b.s - a.s; })]);
      } else {
        var acts = baseActions().map(function (a) { a.s = score(a.label, q); return a; }).filter(function (a) { return a.s > 0; });
        var pages = pageActions().map(function (a) { a.s = score(a.label, q); return a; }).filter(function (a) { return a.s > 0; });
        if (!q) { groups.push(["Actions", acts]); groups.push(["Go to", pages]); }
        if (q && index) {
          var tasks = index.tasks.map(function (t) {
            return { label: t.title, ic: t.focus ? "target" : "board", s: score(t.title + " " + (t.projectName || ""), q),
                     aside: (t.projectName || "") + (t.deadline ? " · " + niceDate(t.deadline) : ""), dot: t.project,
                     run: function () { goTask(t.id); } };
          }).filter(function (x) { return x.s > 0; }).sort(function (a, b) { return b.s - a.s; }).slice(0, 8);
          var projs = index.projects.map(function (p) {
            return { label: p.name, ic: "folder", s: score(p.name + " " + p.slug, q), dot: p.slug, aside: "Project",
                     run: function () { location.href = "/projects/" + p.slug; } };
          }).filter(function (x) { return x.s > 0; }).sort(function (a, b) { return b.s - a.s; }).slice(0, 4);
          var ppl = index.people.map(function (p) {
            return { label: p.name, ic: "user", s: score(p.name + " " + (p.role || ""), q), aside: p.role || "Person",
                     run: function () { location.href = "/people/" + p.slug; } };
          }).filter(function (x) { return x.s > 0; }).sort(function (a, b) { return b.s - a.s; }).slice(0, 4);
          var all = acts.concat(pages).sort(function (a, b) { return b.s - a.s; }).slice(0, 5);
          // The group holding the best match goes first.
          var ranked = [["Tasks", tasks], ["Actions", all], ["Projects", projs], ["People", ppl]]
            .filter(function (g) { return g[1].length; })
            .sort(function (a, b) { return b[1][0].s - a[1][0].s; });
          groups = groups.concat(ranked);
          if (q.length > 2) groups.push(["Create", [{ label: "New task “" + input.value.trim() + "”", ic: "plus", run: function () { openQuickAdd(input.value.trim()); } }]]);
        }
      }
      pal.results = [];
      var out = "";
      groups.forEach(function (g) {
        if (!g[1].length) return;
        out += '<div class="pal-group" role="presentation">' + esc(g[0]) + "</div>";
        g[1].forEach(function (it) {
          var i = pal.results.length;
          pal.results.push(it);
          out += '<div class="pal-item" role="option" id="pal-' + i + '" data-i="' + i + '">' +
            (it.dot ? '<span class="pdot pc-' + projColor(it.dot) + '" style="width:9px;height:9px;margin:0 3px"></span>' : icon(it.ic)) +
            '<span class="lbl">' + hl(it.label, pal.mode === "root" ? q : "") + "</span>" +
            (it.aside ? '<span class="aside">' + esc(it.aside) + "</span>" : "") +
            (it.keys ? '<span class="aside">' + it.keys.split(" ").map(function (k) { return "<kbd>" + esc(k) + "</kbd>"; }).join("") + "</span>" : "") +
            "</div>";
        });
      });
      list.innerHTML = out || '<div class="pal-empty">Nothing matches. Press Enter on a longer phrase to create a task.</div>';
      pal.sel = Math.min(pal.sel, Math.max(0, pal.results.length - 1));
      highlight();
    }
    function highlight() {
      $$(".pal-item", list).forEach(function (el) { el.classList.toggle("on", +el.dataset.i === pal.sel); el.setAttribute("aria-selected", +el.dataset.i === pal.sel ? "true" : "false"); });
      var on = $(".pal-item.on", list);
      if (on) { on.scrollIntoView({ block: "nearest" }); input.setAttribute("aria-activedescendant", on.id); }
    }
    function run(i) {
      var it = pal.results[i];
      if (!it) {
        if (pal.mode === "root" && input.value.trim().length > 2) { closeOverlay(entry); openQuickAdd(input.value.trim()); }
        return;
      }
      if (!it.keep) closeOverlay(entry);
      it.run();
    }
    function setDeadline(d) { closeOverlay(entry); verb("deadline", function () { return d; }); }
    pal.render = render;
    input.oninput = function () { pal.sel = 0; render(); };
    input.onkeydown = function (e) {
      if (e.key === "ArrowDown" || (e.ctrlKey && e.key === "n")) { pal.sel = Math.min(pal.results.length - 1, pal.sel + 1); highlight(); e.preventDefault(); }
      else if (e.key === "ArrowUp" || (e.ctrlKey && e.key === "p")) { pal.sel = Math.max(0, pal.sel - 1); highlight(); e.preventDefault(); }
      else if (e.key === "Enter") {
        e.preventDefault();
        if (pal.mode === "deadline") {
          var w = parseWhen(input.value);
          if (input.value.trim() && w) return setDeadline(w);
          if (!input.value.trim()) return setDeadline("");
        }
        run(pal.sel);
      }
    };
    list.onclick = function (e) { var it = e.target.closest(".pal-item"); if (it) run(+it.dataset.i); };
    list.onmousemove = function (e) { var it = e.target.closest(".pal-item"); if (it && +it.dataset.i !== pal.sel) { pal.sel = +it.dataset.i; highlight(); } };
    input.focus();
    render();
    loadIndex().then(function () { if (pal && pal.entry === entry) render(); });
  }

  function projColor(slug) {
    if (index) {
      var p = index.projects.filter(function (x) { return x.slug === slug; })[0];
      if (p) return p.color;
      var t = index.tasks.filter(function (x) { return x.project === slug; })[0];
      if (t) return t.color;
    }
    var side = $('.side-proj a[href="/projects/' + slug + '"]');
    if (side) { var m = side.className.match(/pc-(\w+)/); if (m) return m[1]; }
    return "gray";
  }

  function goTask(id) {
    if ($('#main [data-id="' + cssEsc(id) + '"][data-title]')) { setCursorById(id); openTask(id); }
    else if ($("#main")) openTask(id);
  }

  // ===================================================================
  // quick add, with a light syntax and a live preview
  // ===================================================================

  function parseQuick(text) {
    var out = { title: "", project: "", deadline: "", priority: "", focus: false, kind: "", chips: [] };
    var words = text.split(/\s+/);
    var rest = [];
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (!w) continue;
      var m;
      if ((m = w.match(/^#([\w.-]+)$/))) {
        var key = m[1].toLowerCase(), hit = "";
        Object.keys(PROJECTS).forEach(function (slug) {
          var name = PROJECTS[slug].toLowerCase().replace(/\s+/g, "-");
          if (!hit && (slug === key || name === key)) hit = slug;
        });
        if (!hit) Object.keys(PROJECTS).forEach(function (slug) {
          var name = PROJECTS[slug].toLowerCase();
          if (!hit && (slug.indexOf(key) === 0 || name.indexOf(key) === 0 || name.replace(/\s+/g, "").indexOf(key) === 0)) hit = slug;
        });
        if (hit) { out.project = hit; out.chips.push([icon("folder", "icon-xs") + esc(PROJECTS[hit]), ""]); }
        else out.chips.push(["No project “" + esc(m[1]) + "”", "bad"]);
        continue;
      }
      if ((m = w.match(/^!p?(\d{1,3})$/i))) { out.priority = m[1]; out.chips.push([icon("flag", "icon-xs") + "Priority " + m[1], ""]); continue; }
      if (w[0] === "^" && w.length > 1) {
        var one = w.slice(1), two = words[i + 1] ? one + " " + words[i + 1] : null;
        var d2 = two != null ? parseWhen(two) : null;
        if (d2) { out.deadline = d2; i++; }
        else {
          var d1 = parseWhen(one);
          if (d1) out.deadline = d1;
          else { out.chips.push(["Not a date: “" + esc(one) + "”", "bad"]); continue; }
        }
        out.chips.push([icon("calendar", "icon-xs") + esc(niceDate(out.deadline)), ""]);
        continue;
      }
      var lw = w.toLowerCase();
      if (lw === "+today" || lw === "+t" || lw === "+focus") { out.focus = true; out.chips.push([icon("target", "icon-xs") + "Today", ""]); continue; }
      if (lw === "+read" || lw === "+reading") { out.kind = "reading"; out.chips.push([icon("book", "icon-xs") + "Reading", ""]); continue; }
      if (lw === "+review") { out.kind = "review"; out.chips.push([icon("book", "icon-xs") + "Review", ""]); continue; }
      rest.push(w);
    }
    out.title = rest.join(" ");
    return out;
  }

  function openQuickAdd(prefill, project) {
    var entry = openOverlay("quickadd");
    if (!entry) return;
    var input = $(".qa-input", entry.el);
    var chips = $(".qa-chips", entry.el);
    var fProject = $('[data-qa="project"]', entry.el), fDeadline = $('[data-qa="deadline"]', entry.el),
        fKind = $('[data-qa="kind"]', entry.el), fBody = $('[data-qa="body"]', entry.el);
    if (project) fProject.value = project;
    if (/view=reading/.test(location.search)) fKind.value = "reading";
    var manual = {};
    [fProject, fDeadline, fKind].forEach(function (f) { f.addEventListener("change", function () { manual[f.dataset.qa] = true; }); });
    function update() {
      var p = parseQuick(input.value);
      chips.innerHTML = p.chips.map(function (c) { return '<span class="qa-chip ' + c[1] + '">' + c[0] + "</span>"; }).join("");
      if (p.project) fProject.value = p.project;
      if (p.deadline) fDeadline.value = p.deadline;
      if (p.kind) fKind.value = p.kind;
      return p;
    }
    function submit(again) {
      var p = update();
      if (!p.title.trim()) { input.focus(); toast("A title is required.", { kind: "bad" }); return; }
      var payload = {
        title: p.title, project: fProject.value, deadline: fDeadline.value, priority: p.priority,
        focus_today: p.focus ? iso(todayDate()) : "",
        kind: fKind.value || "task", body: fBody.value
      };
      var btn = $('[data-act="qa-submit"]', entry.el);
      btn.disabled = true;
      postJSON("/api/tasks/new", payload).then(function (res) {
        track(res.intent_id, { task: res.id, label: "Creating “" + res.title + "”" });
        toast("Created “" + res.title + "”", {
          undo: function () { cancelIntent(res.intent_id).then(function () { toast("Undone", { kind: "info" }); }).catch(function (e) { toast(e.message, { kind: "bad" }); }); }
        });
        if (again) { input.value = ""; fBody.value = ""; update(); input.focus(); }
        else closeOverlay(entry);
      }).catch(function (e) { toast(e.message, { kind: "bad" }); })
        .then(function () { btn.disabled = false; });
    }
    input.addEventListener("input", update);
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); submit(e.shiftKey); }
    });
    $('[data-act="qa-submit"]', entry.el).addEventListener("click", function () { submit(false); });
    if (prefill) input.value = prefill;
    update();
    input.focus();
  }

  function openAsk() {
    var entry = openOverlay("ask");
    if (!entry) return;
    var list = $("#ask-modal-list", entry.el);
    var area = $("textarea", entry.el); if (area) area.focus();
    loadAsks().then(function () {
      $$(".ask-item.waiting[data-ask]", list).forEach(function (li) { watchAsk(li.dataset.ask); });
    });
  }

  function loadAsks() {
    return fetch("/api/asks").then(function (r) { return r.text(); }).then(function (h) {
      $$(".ask-list").forEach(function (list) { list.innerHTML = h; });
    }).catch(function () {});
  }

  // A prompt is answered by the loop, maybe minutes later. Say so wherever
  // the owner is by then, and redraw the open list.
  var watching = {};
  function watchAsk(id, tries) {
    tries = tries || 0;
    if (!id || tries > 200 || (!tries && watching[id])) return;
    watching[id] = true;
    setTimeout(function () {
      fetch("/api/asks/" + id).then(function (r) { return r.json(); }).then(function (a) {
        if (a.state === "waiting") return watchAsk(id, tries + 1);
        delete watching[id];
        if (a.state !== "done") return;
        var msg = a.reply || (a.error ? "Alfred could not do that: " + a.error : "Alfred finished.");
        toast(msg, { kind: a.error ? "bad" : "info", sticky: true, href: a.held ? "/review" : null, hrefLabel: "Review" });
        loadAsks();
        refreshWanted = true; poll();
      }).catch(function () { delete watching[id]; });
    }, tries < 10 ? 2500 : 6000);
  }

  function openShortcuts() { openOverlay("shortcuts"); }

  // ===================================================================
  // theme, density, sync buttons
  // ===================================================================

  function systemDark() { return window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches; }
  function toggleTheme() {
    var cur = document.documentElement.dataset.theme || (systemDark() ? "dark" : "light");
    var next = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    store("alfred.theme", next);
    toast(next === "dark" ? "Dark theme" : "Light theme", { kind: "info", timeout: 1600 });
  }
  // The sidebar rail. Phone widths keep the off-canvas sheet.
  function toggleSidebar() {
    if (window.innerWidth < 860) { var sb = $("#sidebar"); if (sb) sb.classList.toggle("open"); return; }
    var next = document.documentElement.dataset.sidebar === "rail" ? "full" : "rail";
    document.documentElement.dataset.sidebar = next;
    var side = $("#sidebar"); if (side) side.classList.remove("peek");
    store("alfred.sidebar", next);
  }

  // A collapsed rail peeks open on a deliberate hover, or on keyboard focus.
  (function peek() {
    var side = document.getElementById("sidebar"), timer = null;
    if (!side) return;
    var rail = function () { return document.documentElement.dataset.sidebar === "rail" && window.innerWidth >= 860; };
    side.addEventListener("mouseenter", function () {
      if (!rail()) return;
      timer = setTimeout(function () { side.classList.add("peek"); }, 450);
    });
    side.addEventListener("mouseleave", function () {
      clearTimeout(timer);
      if (!side.contains(document.activeElement) || document.activeElement === document.body) side.classList.remove("peek");
    });
    side.addEventListener("focusin", function (e) {
      if (rail() && e.target.matches(":focus-visible")) side.classList.add("peek");
    });
    side.addEventListener("focusout", function () {
      setTimeout(function () { if (!side.contains(document.activeElement) && !side.matches(":hover")) side.classList.remove("peek"); }, 0);
    });
    side.addEventListener("click", function (e) {
      if (e.target.closest("[data-act=sidebar]")) { clearTimeout(timer); }
    });
  })();

  function toggleDensity() {
    var compact = document.documentElement.dataset.density === "compact";
    if (compact) delete document.documentElement.dataset.density; else document.documentElement.dataset.density = "compact";
    store("alfred.density", compact ? null : "compact");
    toast(compact ? "Comfortable rows" : "Compact rows", { kind: "info", timeout: 1600 });
  }

  function doSync() {
    var t = toast("Writing queued edits…", { kind: "busy", sticky: true });
    postForm("/sync", new FormData()).then(function () {
      refreshWanted = true;
      var tries = 0;
      (function wait() {
        fetch("/api/sync").then(function (r) { return r.json(); }).then(function (st) {
          if (st.blocked) { t.set("Cannot write: " + st.blocked + ". It retries once the repo is clean.", "toast bad"); return; }
          if (st.last_drain !== lastDrain && !(st.pending || []).length) {
            t.set("Saved. Everything is written.", "toast ok"); setTimeout(t.dismiss, 2500); poll(); return;
          }
          if (++tries > 40) { t.set("Still writing. The status panel has the detail.", "toast bad"); setTimeout(t.dismiss, 5000); return; }
          setTimeout(wait, 1500);
        }).catch(function () { t.dismiss(); });
      })();
    }).catch(function (e) { t.set(e.message, "toast bad"); });
  }
  function doSweep() {
    postForm("/sweep", new FormData()).then(function () {
      toast("Checking every source. This takes a couple of minutes.", { kind: "info", timeout: 7000 });
      refreshStatus();
    }).catch(function (e) { toast(e.message, { kind: "bad" }); });
  }

  // ===================================================================
  // keyboard
  // ===================================================================

  var gPending = 0;
  var GOTO = { h: "/", b: "/board", r: "/board?view=reading", p: "/projects", e: "/people", l: "/log", v: "/review", c: "/history" };

  document.addEventListener("keydown", function (e) {
    var k = e.key;
    var mod = e.metaKey || e.ctrlKey;
    if (mod && k === "\\") { e.preventDefault(); toggleSidebar(); return; }
    if (mod && (k === "k" || k === "K")) { e.preventDefault(); if (overlayOpen("palette")) closeOverlay(); else openPalette(); return; }
    // Enter in a review comment must not accept the proposal.
    if (k === "Enter" && e.target.tagName === "INPUT" && e.target.closest("form[data-no-enter]")) { e.preventDefault(); return; }
    if (mod && k === "Enter") {
      var area = e.target.closest && e.target.closest("form[data-compose]");
      if (area) { e.preventDefault(); submitCompose(area); return; }
      var dsc = e.target.closest && e.target.closest("[data-desc-edit]");
      if (dsc) { e.preventDefault(); saveDesc(dsc.closest(".tp")); return; }
    }
    if (k === "Escape") {
      var openMenu = $$(".menu").filter(function (m) { return !m.hidden; })[0];
      if (openMenu) { closeMenu(openMenu); var mb = $('[data-menu="' + openMenu.id + '"]'); if (mb) mb.focus(); return; }
      if (statusOpen()) { toggleStatus(false); return; }
      if ($("#sidebar.open")) { $("#sidebar").classList.remove("open"); closeScrim(); return; }
      if (typing(e.target) && !topOverlay()) { e.target.blur(); return; }
      if (topOverlay()) { e.preventDefault(); closeOverlay(); return; }
      if (selected.size) { clearSelection(); return; }
      if (cursor >= 0) { $$(".is-cursor").forEach(function (el) { el.classList.remove("is-cursor"); }); cursor = -1; }
      return;
    }
    var inMenu = e.target.closest && e.target.closest(".menu");
    if (inMenu && (k === "ArrowDown" || k === "ArrowUp")) {
      e.preventDefault();
      var btns = $$("button", inMenu), at = btns.indexOf(e.target);
      btns[(at + (k === "ArrowDown" ? 1 : btns.length - 1)) % btns.length].focus();
      return;
    }
    if (typing(e.target) || mod || e.altKey) return;
    // Enter and Space on a focused button or link are that control's own.
    if ((k === "Enter" || k === " ") && e.target.closest && e.target.closest("button, a[href], summary")) return;
    var top = topOverlay();
    if (top && top.name !== "drawer") return;

    if (gPending && Date.now() - gPending < 1200) {
      gPending = 0;
      if (GOTO[k]) { e.preventDefault(); location.href = GOTO[k]; }
      return;
    }
    var isReview = document.body.dataset.page === "review";
    switch (k) {
      case "g": gPending = Date.now(); return;
      case "?": e.preventDefault(); openShortcuts(); return;
      case "/":
        e.preventDefault();
        var f = $('[data-filter="q"]');
        if (f) { f.focus(); f.select(); } else openPalette();
        return;
      case "n": case "c": e.preventDefault(); openQuickAdd(); return;
      case "t": e.preventDefault(); openAsk(); return;
      case "j": case "ArrowDown": e.preventDefault(); setCursor(cursor + 1); return;
      case "k": case "ArrowUp": e.preventDefault(); setCursor(cursor < 0 ? 0 : cursor - 1); return;
      case "[": e.preventDefault(); if (drawerTask()) stepTask(-1); else { var p = $("[data-key-prev]"); if (p) p.click(); } return;
      case "]": e.preventDefault(); if (drawerTask()) stepTask(1); else { var nx = $("[data-key-next]"); if (nx) nx.click(); } return;
      case "Enter": case "o":
        var c = cursorItem();
        if (c && c.dataset.title) { e.preventDefault(); openTask(c.dataset.id); }
        else if (c) { var a = c.querySelector("a[href]"); if (a) { e.preventDefault(); a.click(); } }
        return;
      case "x": e.preventDefault(); toggleSelect(cursorItem()); return;
      case "d": e.preventDefault(); doDone(); return;
      case "f": e.preventDefault(); doFocus(); return;
      case "s": e.preventDefault(); if (targets().length) openPalette("deadline"); return;
      case "m": e.preventDefault(); if (targets().length) openPalette("project"); return;
      case "e":
        e.preventDefault();
        var ce = cursorItem();
        if (ce && ce.dataset.title) openTask(ce.dataset.id);
        (function show(n) {
          var tp = $(".drawer .tp") || $(".tp");
          if (!tp && n < 20) return setTimeout(function () { show(n + 1); }, 50);
          editDetails(tp, true);
          var d = $("[data-field=deadline]", tp); if (d) d.focus();
        })(0);
        return;
      case "a": case "r":
        if (!isReview) return;
        var card = cursorItem();
        if (!card) { setCursor(0); card = cursorItem(); }
        var b = card && card.querySelector('[data-rv="' + (k === "a" ? "accept" : "reject") + '"]');
        if (b) { e.preventDefault(); b.click(); setTimeout(function () { setCursor(cursor + 1); }, 300); }
        return;
    }
  });

  // ===================================================================
  // clicks, delegated
  // ===================================================================

  var scrimEl = null;
  function closeScrim() { if (scrimEl) { scrimEl.parentNode.removeChild(scrimEl); scrimEl = null; } }

  document.addEventListener("click", function (e) {
    var t = e.target;
    var act = t.closest && t.closest("[data-act]");

    if (statusOpen() && !t.closest("#status")) toggleStatus(false);

    // Small menus: the "+" in the top bar and the owner's settings.
    var mt = t.closest && t.closest("[data-menu]");
    $$(".menu").forEach(function (m) {
      if (mt && m.id === mt.dataset.menu) return;
      if (!m.hidden && !(t.closest && t.closest(".menu") === m && !t.closest("[data-act]"))) closeMenu(m);
    });
    if (mt) {
      var menu = $("#" + mt.dataset.menu);
      if (menu) {
        var open = menu.hidden;
        if (open) { menu.hidden = false; mt.setAttribute("aria-expanded", "true"); var first = menu.querySelector("button"); if (first) first.focus(); }
        else closeMenu(menu);
      }
      return;
    }

    if (act) {
      var name = act.dataset.act;
      switch (name) {
        case "palette": e.preventDefault(); openPalette(); return;
        case "new": e.preventDefault(); openQuickAdd("", act.dataset.project); return;
        case "ask": e.preventDefault(); openAsk(); return;
        case "theme": toggleTheme(); return;
        case "density": toggleDensity(); return;
        case "sidebar": toggleSidebar(); return;
        case "shortcuts": openShortcuts(); return;
        case "status": toggleStatus(); return;
        case "sync": doSync(); return;
        case "sweep": doSweep(); return;
        case "menu":
          var sb = $("#sidebar"); sb.classList.add("open");
          scrimEl = document.createElement("div"); scrimEl.className = "modal-scrim"; scrimEl.style.zIndex = 90;
          scrimEl.addEventListener("click", function () { sb.classList.remove("open"); closeScrim(); });
          document.body.appendChild(scrimEl);
          return;
        case "cancel":
          var id = act.dataset.intent;
          cancelIntent(id).then(function () {
            var li = act.closest("li"); if (li) li.parentNode.removeChild(li);
            toast("Edit dropped. Reloading what the file holds.", { kind: "info" });
            refreshWanted = true; softRefresh();
          }).catch(function (err) { toast(err.message, { kind: "bad" }); });
          return;
        case "done": {
          e.preventDefault(); e.stopPropagation();
          var row = act.closest("[data-id]");
          if (row) setField(row.dataset.id, "status", row.dataset.status === "done" ? "active" : "done").catch(function () {});
          return;
        }
        case "focus": {
          e.preventDefault(); e.stopPropagation();
          var r2 = act.closest("[data-id]"), td = iso(todayDate());
          if (r2) setField(r2.dataset.id, "focus_today", r2.dataset.focus === td ? "" : td).catch(function () {});
          return;
        }
        case "collapse": {
          var sec = act.closest("[data-slug]");
          if (!sec) return;
          sec.classList.toggle("collapsed");
          act.setAttribute("aria-expanded", sec.classList.contains("collapsed") ? "false" : "true");
          var set = JSON.parse(store("alfred.collapsed") || "[]").filter(function (s) { return s !== sec.dataset.slug; });
          if (sec.classList.contains("collapsed")) set.push(sec.dataset.slug);
          store("alfred.collapsed", JSON.stringify(set));
          return;
        }
        case "clear-filters": clearFilters(); return;
        case "side-projects": sideProjects($("#side-proj").hidden, true); return;
        case "edit-desc": {
          var tp2 = act.closest(".tp");
          $("[data-desc-view]", tp2).hidden = true; $("[data-desc-edit]", tp2).hidden = false;
          var ta = $("[data-desc-text]", tp2); grow(ta); ta.style.height = Math.max(140, ta.scrollHeight) + "px"; ta.focus();
          return;
        }
        case "cancel-desc": {
          var tp3 = act.closest(".tp");
          var ta3 = $("[data-desc-text]", tp3); ta3.value = ta3.defaultValue;
          $("[data-desc-view]", tp3).hidden = false; $("[data-desc-edit]", tp3).hidden = true;
          return;
        }
        case "save-desc": saveDesc(act.closest(".tp")); return;
        case "edit-details": editDetails(act.closest(".tp")); return;
        case "desc-more": { var dv = act.closest(".desc-view"); dv.classList.remove("clamped"); act.parentNode.removeChild(act); return; }
        case "more-log": $$("[data-more]", act.closest(".tp")).forEach(function (x) { x.hidden = false; }); act.parentNode.removeChild(act); return;
        case "new-project": $("[data-new-project]").hidden = !$("[data-new-project]").hidden; if (!$("[data-new-project]").hidden) $("[data-new-project] input").focus(); return;
        case "new-person": $("[data-new-person]").hidden = !$("[data-new-person]").hidden; if (!$("[data-new-person]").hidden) $("[data-new-person] input").focus(); return;
      }
    }

    // Toggle chips and quick dates in the task detail.
    var tg = t.closest && t.closest("[data-toggle]");
    if (tg) {
      var tp4 = tg.closest(".tp");
      var on = tg.getAttribute("aria-pressed") === "true";
      var off = tg.dataset.toggle === "focus_today" ? "" : "0";
      setField(tp4.dataset.task, tg.dataset.toggle, on ? off : tg.dataset.on, { base: tg.dataset.base }).catch(function () {});
      return;
    }
    var qd = t.closest && t.closest("[data-set-date]");
    if (qd) {
      var tp5 = qd.closest(".tp");
      var d = qd.dataset.setDate ? parseWhen(qd.dataset.setDate) : "";
      setField(tp5.dataset.task, "deadline", d).catch(function () {});
      return;
    }

    var cf = t.closest && t.closest("[data-clear-filter]");
    if (cf) { setFilter(cf.dataset.clearFilter, ""); return; }

    // Filter options.
    var fc = t.closest && t.closest("button[data-filter]");
    if (fc) {
      var was = fc.getAttribute("aria-pressed") === "true";
      if (fc.dataset.value) $$('button[data-filter="' + fc.dataset.filter + '"]').forEach(function (o) { o.setAttribute("aria-pressed", "false"); });
      fc.setAttribute("aria-pressed", was ? "false" : "true");
      applyFilters(true);
      return;
    }

    // Opening a task: a row, a card, or a link marked for the drawer. A
    // modified click keeps the browser's behaviour, so a new tab still works.
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    var opener = t.closest && t.closest("[data-open-id]");
    if (opener && $("#main") && !t.closest(".drawer")) { e.preventDefault(); openTask(opener.dataset.openId); return; }
    if (opener && t.closest(".drawer")) { e.preventDefault(); openTask(opener.dataset.openId); return; }
    var row = t.closest && t.closest("#main [data-id][data-title]");
    if (row && !t.closest("a:not([data-open]), button, input, select, .grip, .ref")) {
      if (row.tagName === "A") return;
      e.preventDefault();
      var all = items(); var idx = all.indexOf(row);
      if (idx >= 0) { $$(".is-cursor").forEach(function (el) { el.classList.remove("is-cursor"); }); cursor = idx; row.classList.add("is-cursor"); }
      openTask(row.dataset.id);
    }
  });

  // Show every field of a task, or only the ones holding a value.
  function editDetails(tp, force) {
    if (!tp) return;
    var props = $("[data-props]", tp), b = $('[data-act="edit-details"]', tp);
    var on = force !== undefined ? force : !props.classList.contains("editing");
    props.classList.toggle("editing", on);
    if (b) { b.setAttribute("aria-expanded", on ? "true" : "false"); b.querySelector("span").textContent = on ? "Fewer details" : "Edit details"; }
  }

  function closeMenu(m) {
    m.hidden = true;
    var b = $('[data-menu="' + m.id + '"]'); if (b) b.setAttribute("aria-expanded", "false");
  }

  function sideProjects(open, remember) {
    var b = $('[data-act="side-projects"]'), list = $("#side-proj");
    if (!b || !list) return;
    list.hidden = !open;
    b.setAttribute("aria-expanded", open ? "true" : "false");
    if (remember) store("alfred.sideProjects", open ? "1" : null);
  }

  function saveDesc(tp) {
    if (!tp) return;
    var ta = $("[data-desc-text]", tp);
    var text = ta.value.trim();
    if (!text) { toast("A description cannot be empty.", { kind: "bad" }); return; }
    postJSON("/api/tasks/" + encodeURIComponent(tp.dataset.task) + "/describe", { body: text }).then(function (res) {
      ta.defaultValue = ta.value;
      track(res.intent_id, { task: tp.dataset.task, label: "Description" });
      var view = $("[data-desc-view]", tp);
      var lines = text.split("\n");
      var rest = lines.slice(1).join("\n").trim();
      view.innerHTML = '<article class="prose field-pending">' + (rest ? rest.split(/\n{2,}/).map(function (p) { return "<p>" + esc(p) + "</p>"; }).join("") : '<p class="prose-muted">Saved.</p>') + "</article>";
      var title = $(".tp-title", tp); if (title) title.textContent = lines[0].replace(/^#+\s*/, "");
      view.hidden = false; $("[data-desc-edit]", tp).hidden = true;
      toast("Description saved", { undo: function () { cancelIntent(res.intent_id).then(function () { toast("Undone", { kind: "info" }); refreshWanted = true; softRefresh(); }); } });
    }).catch(function (e) { toast(e.message, { kind: "bad" }); });
  }

  // Field controls in the task detail.
  document.addEventListener("change", function (e) {
    var f = e.target.closest && e.target.closest("[data-field]");
    if (f && f.closest(".tp")) {
      var tp = f.closest(".tp");
      setField(tp.dataset.task, f.dataset.field, f.value, { base: f.dataset.base }).catch(function () {});
      return;
    }
    var flt = e.target.closest && e.target.closest("select[data-filter]");
    if (flt) applyFilters(true);
  });

  document.addEventListener("input", function (e) {
    if (e.target.matches && e.target.matches("form[data-compose] textarea")) grow(e.target);
    if (e.target.matches && e.target.matches('input[data-filter]')) applyFilters(true);
  });

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (form.matches("form[data-compose]")) { e.preventDefault(); submitCompose(form); return; }
    // A small form posts to data-form, or to the clicked button's formaction.
    // The reply replaces data-out (a closest ancestor), else the form's result
    // slot. A failure with no result slot shows as a toast.
    if (form.matches("form[data-form]")) {
      e.preventDefault();
      var url = (e.submitter && e.submitter.getAttribute("formaction")) || form.dataset.form;
      var out = form.dataset.out ? form.closest(form.dataset.out) : $(".composer-result", form);
      postForm(url, form).then(function (res) {
        if (out) out.innerHTML = res.html;
        form.reset();
        setTimeout(poll, 1200);
      }).catch(function (err) {
        if (out && !form.dataset.out) out.innerHTML = '<p class="err">' + esc(err.message) + "</p>";
        else toast(err.message, { kind: "bad" });
      });
    }
  });

  // The composer frame is bigger than its textarea. A click anywhere types.
  document.addEventListener("mousedown", function (e) {
    var frame = e.target.closest && e.target.closest(".composer");
    if (!frame || e.target.closest("button, textarea")) return;
    e.preventDefault();
    var area = frame.querySelector("textarea"); if (area) area.focus();
  });

  // ===================================================================
  // hover previews for refs: one card, reused, fetched on hover and cached
  // ===================================================================

  var pvCache = {}, pvEl = null, pvTimer = null;
  function showPreview(anchor, content) {
    if (!content) return;
    if (!pvEl) { pvEl = document.createElement("div"); pvEl.id = "preview"; pvEl.setAttribute("role", "tooltip"); document.body.appendChild(pvEl); }
    pvEl.innerHTML = content;
    pvEl.style.display = "block";
    var r = anchor.getBoundingClientRect();
    var top = r.bottom + 6;
    if (top + pvEl.offsetHeight > window.innerHeight - 8) top = Math.max(8, r.top - pvEl.offsetHeight - 6);
    pvEl.style.top = top + "px";
    pvEl.style.left = Math.max(8, Math.min(r.left, window.innerWidth - pvEl.offsetWidth - 12)) + "px";
  }
  function hidePreview() { clearTimeout(pvTimer); if (pvEl) pvEl.style.display = "none"; }
  document.addEventListener("mouseover", function (e) {
    var a = e.target.closest && e.target.closest("[data-ref]");
    if (!a) return;
    var ref = a.getAttribute("data-ref");
    clearTimeout(pvTimer);
    pvTimer = setTimeout(function () {
      if (pvCache[ref] !== undefined) return showPreview(a, pvCache[ref]);
      fetch("/api/preview?ref=" + encodeURIComponent(ref))
        .then(function (r) { return r.status === 204 ? "" : r.text(); })
        .then(function (h) { pvCache[ref] = h; showPreview(a, h); })
        .catch(function () { pvCache[ref] = ""; });
    }, 300);
  });
  document.addEventListener("mouseout", function (e) { if (e.target.closest && e.target.closest("[data-ref]")) hidePreview(); });
  document.addEventListener("scroll", hidePreview, { passive: true, capture: true });

  // ===================================================================
  // wiring and boot
  // ===================================================================

  function markExternal(root) {
    $$('a[href^="http://"], a[href^="https://"]', root).forEach(function (a) {
      if (a.hostname === location.hostname) return;
      a.target = "_blank"; a.rel = "noopener noreferrer";
    });
  }

  function wire(root) {
    root = root || document;
    markExternal(root);
    wireSortables(root);
    var collapsed = [];
    try { collapsed = JSON.parse(store("alfred.collapsed") || "[]"); } catch (e) { collapsed = []; }
    collapsed.forEach(function (slug) {
      var sec = $('#main [data-section][data-slug="' + cssEsc(slug) + '"]');
      if (sec) { sec.classList.add("collapsed"); var b = sec.querySelector(".collapse-btn"); if (b) b.setAttribute("aria-expanded", "false"); }
    });
    $$("form[data-compose] textarea", root).forEach(grow);
  }

  // Today's Activity strip: present only when something changed since the
  // last visit from this browser, and folded until asked for.
  function loadSince() {
    var box = $("#activity[data-since]");
    if (!box) return;
    var since = store("alfred.seen") || "";
    if (since) fetch("/api/changes?since=" + encodeURIComponent(since)).then(function (r) { return r.text(); }).then(function (h) {
      var body = $(".activity-body", box);
      body.innerHTML = h + '<a class="more" href="/log">Full log</a>';
      var n = $$(".feed-item", body).length;
      if (!n) return;
      $("[data-activity-label]", box).textContent = n + (n === 1 ? " change" : " changes") + " since you last looked";
      box.hidden = false;
      wire(body);
    });
    // Mark this visit after a moment, so a quick reload still shows the list.
    setTimeout(function () {
      var d = new Date(), off = -d.getTimezoneOffset(), sign = off >= 0 ? "+" : "-";
      var pad = function (n) { return String(Math.floor(Math.abs(n))).padStart(2, "0"); };
      var stamp = iso(d) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds()) + sign + pad(off / 60) + ":" + pad(off % 60);
      store("alfred.seen", stamp);
    }, 4000);
  }

  document.addEventListener("DOMContentLoaded", function () {
    wire(document);
    loadFiltersFromUrl();
    applyFilters(false);
    loadSince();
    sideProjects(store("alfred.sideProjects") === "1" || /^\/projects\/./.test(location.pathname), false);
    setReviewCount(BOOT.review || 0);
    var u = new URL(location.href);
    var want = u.searchParams.get("task");
    if (want) { setCursorById(want, true); openTask(want); }
    poll();
  });

  document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
})();
