/* 財經行事曆（公開頁）：點擊展開 tooltip、篩選、本月頁自動跳到台北時間的當月。不讀取任何其他資料。 */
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
    try { localStorage.setItem("cal.filter", JSON.stringify(state)); } catch (_) { /* 忽略 */ }
  }
  regionBtns.forEach((b) => b.addEventListener("click", () => { state.region = b.dataset.region; apply(); }));
  catBtns.forEach((b) => b.addEventListener("click", () => {
    const c = b.dataset.cat;
    state.off = state.off.includes(c) ? state.off.filter((x) => x !== c) : state.off.concat(c);
    apply();
  }));
  apply();
})();
