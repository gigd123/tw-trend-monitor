/* 台股一週大事（公開頁）：首頁週檢視、月曆 tooltip、篩選、本月頁自動跳到台北時間的當月。
   只讀取 /calendar/week.json，不讀取任何其他資料。 */
"use strict";
(function () {
  const body = document.body;

  // 靜態頁可能比月份交替晚一點重建：本月頁若不是台北時間的當月，跳到對應月份頁（有的話）
  if (body.dataset.index) {
    const now = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit" }).format(new Date());
    const key = now.slice(0, 7);
    const months = (body.dataset.months || "").split(",");
    if (key !== body.dataset.month && months.includes(key)) location.replace(`/calendar/${key}/`);
  }

  // tooltip：觸控／點擊切換；Esc 或點外面關閉；靠右或靠下的格子改變方向
  const chips = Array.from(document.querySelectorAll(".chip"));
  const closeAll = (except) => chips.forEach((c) => { if (c !== except) c.setAttribute("aria-expanded", "false"); });
  function place(chip) {
    const tip = chip.nextElementSibling;
    if (!tip) return;
    tip.classList.remove("right", "above");
    const r = chip.getBoundingClientRect();
    if (r.left + 270 > document.documentElement.clientWidth) tip.classList.add("right");
    if (r.bottom + tip.offsetHeight + 16 > window.innerHeight && r.top > tip.offsetHeight + 16) tip.classList.add("above");
  }
  chips.forEach((chip) => {
    const ev = chip.parentElement;
    ev.addEventListener("mouseenter", () => place(chip));
    chip.addEventListener("focus", () => place(chip));
    chip.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = chip.getAttribute("aria-expanded") === "true";
      closeAll(chip);
      chip.setAttribute("aria-expanded", open ? "false" : "true");
      if (!open) place(chip);
    });
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".tip")) closeAll(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeAll(); if (document.activeElement && document.activeElement.classList.contains("chip")) document.activeElement.blur(); }
  });

  // 記住使用者選的週／月：首頁開頭的小程式會依此直接跳到月曆
  document.querySelectorAll(".views a[data-view]").forEach((a) => a.addEventListener("click", () => {
    try { localStorage.setItem("cal.view", a.dataset.view); } catch (_) { /* 無痕或封鎖 */ }
  }));

  // 首頁週檢視：依台北時間的今天重新排出本週；可切換上一週／下一週
  const DAY = 86400000, WD = "一二三四五六日";
  const tpeToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  const toDate = (s) => new Date(s + "T00:00:00Z");
  const iso = (d) => d.toISOString().slice(0, 10);
  const mondayOf = (s) => { const d = toDate(s); return iso(new Date(d - ((d.getUTCDay() + 6) % 7) * DAY)); };
  const addDays = (s, n) => iso(new Date(toDate(s).getTime() + n * DAY));
  const md = (s) => { const d = toDate(s); return `${d.getUTCMonth() + 1}/${d.getUTCDate()}（${WD[(d.getUTCDay() + 6) % 7]}）`; };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  async function initWeek() {
    const box = document.getElementById("weekbox");
    let events;
    try {
      const r = await fetch("/calendar/week.json", { cache: "no-cache" });
      if (!r.ok) return;
      events = (await r.json()).events;
    } catch (_) { return; }   // 載入失敗就保留建置時的內容
    const today = tpeToday(), thisMon = mondayOf(today);
    const firstMon = mondayOf(body.dataset.first || today), lastMon = mondayOf(body.dataset.last || today);
    let mon = thisMon;
    const heading = (m) => {
      const rng = `${md(m).split("（")[0]}–${md(addDays(m, 6)).split("（")[0]}`;
      if (m === thisMon) return `本週大事（${rng}）`;
      if (m === addDays(thisMon, 7)) return `下週大事（${rng}）`;
      if (m === addDays(thisMon, -7)) return `上週大事（${rng}）`;
      return `${m.slice(0, 4)} 年 ${rng} 大事`;
    };
    const item = (e) => `<li class="ev wev imp-${esc(e.imp)}${e.tent ? " tentative" : ""}" data-cat="${esc(e.cat)}" data-region="${esc(e.region)}">
      <span class="wt">${esc(e.t || "全日")}</span><span class="dot c-${esc(e.cat)}" aria-hidden="true"></span>
      <div class="wbody"><strong>${esc(e.title)}</strong><span class="t-when">${esc(e.when)}</span><span class="t-desc">${esc(e.desc)}</span>${e.tent ? '<span class="tent">預計日期，以官方公告為準</span>' : ""}
      <a class="t-src" href="${esc(e.url)}" target="_blank" rel="noopener">資料來源：${esc(e.src)}</a></div></li>`;
    function render() {
      const days = [];
      for (let i = 0; i < 7; i++) {
        const d = addDays(mon, i), evs = events.filter((e) => e.d === d);
        const cls = "wday" + (d === today ? " today" : "") + (i >= 5 ? " wkend" : "");
        days.push(`<li class="${cls}" data-date="${d}"><h3>${md(d)}${d === today ? "・今天" : ""}</h3>${evs.length ? `<ul>${evs.map(item).join("")}</ul>` : '<p class="none">無重大事件</p>'}</li>`);
      }
      box.innerHTML = `<ol class="week">${days.join("")}</ol>`;
      document.getElementById("wtitle").textContent = heading(mon);
      document.querySelectorAll("[data-step]").forEach((b) => {
        const st = +b.dataset.step;
        b.disabled = st === 0 ? mon === thisMon : st < 0 ? mon <= firstMon : mon >= lastMon;
      });
      apply();
    }
    document.querySelectorAll("[data-step]").forEach((b) => b.addEventListener("click", () => {
      const st = +b.dataset.step;
      mon = st === 0 ? thisMon : addDays(mon, 7 * st);
      render();
    }));
    render();
  }

  // 篩選：地區（全部／美國／台灣）＋ 類別開關；記在瀏覽器（失敗時照常運作）
  const regionBtns = Array.from(document.querySelectorAll(".f[data-region]"));
  const catBtns = Array.from(document.querySelectorAll(".f[data-cat]"));
  let state = { region: "all", off: [] };
  try { state = Object.assign(state, JSON.parse(localStorage.getItem("cal.filter") || "{}")); } catch (_) { /* 無痕或封鎖 */ }
  function apply() {
    regionBtns.forEach((b) => { const on = b.dataset.region === state.region; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    catBtns.forEach((b) => b.setAttribute("aria-pressed", String(!state.off.includes(b.dataset.cat))));
    document.querySelectorAll(".ev").forEach((el) => {
      const show = (state.region === "all" || el.dataset.region === state.region) && !state.off.includes(el.dataset.cat);
      el.classList.toggle("hidden", !show);
    });
    document.querySelectorAll(".aday").forEach((d) => d.classList.toggle("hidden", !d.querySelector(".ev:not(.hidden)")));
    document.querySelectorAll(".wday").forEach((d) => {
      const has = d.querySelector(".ev"), shown = d.querySelector(".ev:not(.hidden)");
      d.classList.toggle("filtered", !!has && !shown);
    });
    try { localStorage.setItem("cal.filter", JSON.stringify(state)); } catch (_) { /* 忽略 */ }
  }
  regionBtns.forEach((b) => b.addEventListener("click", () => { state.region = b.dataset.region; apply(); }));
  catBtns.forEach((b) => b.addEventListener("click", () => {
    const c = b.dataset.cat;
    state.off = state.off.includes(c) ? state.off.filter((x) => x !== c) : state.off.concat(c);
    apply();
  }));
  apply();
  if (body.dataset.view === "week") initWeek();
})();
