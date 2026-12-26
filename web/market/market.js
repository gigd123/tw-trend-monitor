/* 公開版市場總覽／法人買賣：只讀 /market/data.json，不引用私人頁面的任何資源。 */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 2) => (v == null || isNaN(v) ? "—" : Number(v).toLocaleString("zh-TW", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 1) => (v == null || isNaN(v) ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(d)}%`);
const share = (v) => (v == null ? "—" : `${Math.round(v * 100)}%`);
const signed = (v, d = 0, u = "") => (v == null ? "—" : `${v > 0 ? "+" : ""}${fmt(v, d)}${u}`);
const cls = (v) => (v == null ? "" : v > 0 ? "up" : v < 0 ? "down" : "flat");
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const amt = (e) => (e == null ? "—" : `${e > 0 ? "+" : ""}${fmt(e, 2)} 億`);

function baseChart(el, extra = {}) {
  return LightweightCharts.createChart(el, {
    autoSize: true,
    layout: { background: { color: "transparent" }, textColor: css("--muted"), fontSize: 11 },
    grid: { vertLines: { color: css("--line") }, horzLines: { color: css("--line") } },
    rightPriceScale: { borderColor: css("--line") },
    timeScale: { borderColor: css("--line") },
    localization: { locale: "zh-TW" },
    handleScroll: false, handleScale: false,
    ...extra,
  });
}

function candleChart(el, ch) {
  if (!window.LightweightCharts || !el || !ch || !ch.t || !ch.t.length) return;
  const chart = baseChart(el);
  const up = css("--up"), down = css("--down");
  const s = chart.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
  s.setData(ch.t.map((t, i) => ({ time: t, open: ch.o[i], high: ch.h[i], low: ch.l[i], close: ch.c[i] })));
  [["ma20", "#8a5cf6"], ["ma60", "#2b8fd6"]].forEach(([k, color]) => {
    if (!ch[k]) return;
    const l = chart.addLineSeries({ color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    l.setData(ch.t.map((t, i) => (ch[k][i] == null ? { time: t } : { time: t, value: ch[k][i] })));
  });
  chart.timeScale().fitContent();
}

function lineChart(el, lines, refs = []) {
  if (!window.LightweightCharts || !el) return;
  const chart = baseChart(el, { leftPriceScale: { borderColor: css("--line"), visible: lines.some((l) => l.left) } });
  lines.forEach((l, i) => {
    if (!l.data || !l.data.length) return;
    const s = chart.addLineSeries({ color: l.color, lineWidth: l.width || 2, priceScaleId: l.left ? "left" : "right",
      priceLineVisible: false, lastValueVisible: true,
      priceFormat: { type: "price", precision: l.prec || 0, minMove: l.prec ? 0.1 : 1 } });
    s.setData(l.data.map(([t, v]) => (v == null ? { time: t } : { time: t, value: v })));
    if (i === 0) refs.forEach((p) => s.createPriceLine({ price: p, color: css("--muted"), lineWidth: 1, lineStyle: 2, title: "" }));
  });
  chart.timeScale().fitContent();
}

/* ---------------- 市場總覽 ---------------- */
function renderMarket(m) {
  const box = $("#market");
  const b = m.breadth || {};
  const idx = (m.indices || []).map((x, i) => `<div class="card">
      <div class="row"><h3>${esc(x.name)}</h3><span class="small muted">${esc(x.date)}</span></div>
      <div class="row"><span class="price">${fmt(x.close)}</span><span class="num ${cls(x.chg1)}">${pct(x.chg1, 2)}</span></div>
      <div class="small muted num">5 日 <span class="${cls(x.chg5)}">${pct(x.chg5)}</span>・20 日 <span class="${cls(x.chg20)}">${pct(x.chg20)}</span>・60 日 <span class="${cls(x.chg60)}">${pct(x.chg60)}</span>・距一年高點 ${pct(x.dd252)}</div>
      <div class="chart" id="ichart${i}"></div>
      <div class="small muted legend"><span style="color:#8a5cf6">━ 20 日均線</span>　<span style="color:#2b8fd6">━ 60 日均線</span>　近 ${x.chart ? x.chart.t.length : 0} 個交易日</div>
    </div>`).join("");
  const breadth = b.n ? `<div class="card"><div class="row"><h3>上市櫃個股統計</h3><span class="small muted">${esc(m.data_date || "")}</span></div>
      <div class="stats">
        <div><span class="small muted">統計檔數</span><b>${fmt(b.n, 0)}</b></div>
        <div><span class="small muted">收盤在 20 日均線之上</span><b>${share(b.above_ma20)}</b></div>
        <div><span class="small muted">收盤在 60 日均線之上</span><b>${share(b.above_ma60)}</b></div>
        <div><span class="small muted">近 5 日漲停（檔次）</span><b>${fmt(b.limit_up_5, 0)}</b></div>
      </div><p class="small muted">上市櫃普通股（不含 ETF），以最新交易日仍有交易者計算。</p></div>` : "";
  box.innerHTML = `<h2 class="section-title">主要指數</h2><div class="grid">${idx}${breadth}</div>
    <h2 class="section-title">大盤籌碼</h2><div class="grid" id="chips"></div>`;
  (m.indices || []).forEach((x, i) => candleChart($(`#ichart${i}`), x.chart));
  renderChips(m.chips);
}

function renderChips(ch) {
  const box = $("#chips");
  if (!ch) { box.innerHTML = `<div class="card"><p class="muted">目前沒有大盤籌碼資料。</p></div>`; return; }
  const m = ch.margin, p = ch.pcr, lt = ch.large, cards = [];
  if (m) {
    cards.push(`<div class="card"><div class="row"><h3>融資餘額</h3><span class="small muted">${esc(m.date)}</span></div>
      <div class="row"><span class="price">${fmt(m.amt_e, 0)} 億</span><span class="num small">5 日 <span class="${cls(m.amt_chg5)}">${signed(m.amt_chg5, 0, " 億")}</span>・20 日 <span class="${cls(m.amt_chg20)}">${signed(m.amt_chg20, 0, " 億")}</span></span></div>
      <div class="chart" id="cmargin"></div>
      <div class="small muted legend"><span style="color:#d9822b">━ 融資金額（億，左軸）</span>　<span>━ 加權指數（右軸）</span></div>
      <p class="small muted">上市＋上櫃融資金額合計。</p></div>`);
    cards.push(`<div class="card"><div class="row"><h3>融資維持率（估算）</h3><span class="small muted">${esc(m.maint_date || "—")}</span></div>
      <div class="row"><span>上市 <b class="price">${m.maint_twse == null ? "—" : fmt(m.maint_twse, 1) + "%"}</b></span>
        <span>上櫃 <b>${m.maint_tpex == null ? "—" : fmt(m.maint_tpex, 1) + "%"}</b></span></div>
      <div class="chart" id="cmaint"></div>
      <div class="small muted legend"><span style="color:#2b6fd6">━ 上市</span>　<span style="color:#8a5cf6">━ 上櫃</span>　<span>┄ 160%、140%</span></div>
      <p class="small muted">本站估算：各股融資張數 × 收盤價 ÷ 融資金額，非官方公布數字。個股維持率低於 130% 時券商會發出追繳通知（依證券商辦理有價證券買賣融資融券業務操作辦法）。</p></div>`);
    cards.push(`<div class="card"><div class="row"><h3>借券賣出餘額</h3><span class="small muted">${esc(m.date)}</span></div>
      <div class="row"><span class="price">${fmt(m.sbl_e, 0)} 億</span><span class="num small">5 日 ${signed(m.sbl_chg5, 0, " 億")}・20 日 ${signed(m.sbl_chg20, 0, " 億")}</span></div>
      <div class="chart" id="csbl"></div>
      <div class="small muted legend"><span style="color:#e0457b">━ 借券賣出餘額市值（億，左軸）</span>　<span>━ 加權指數（右軸）</span></div>
      <p class="small muted">融券餘額 ${fmt(m.short_lots, 0)} 張（5 日 ${signed(m.short_chg5)}）。借券賣出餘額市值會隨股價變動。</p></div>`);
  }
  if (p) {
    cards.push(`<div class="card"><div class="row"><h3>台指選擇權 Put/Call 比</h3><span class="small muted">${esc(p.date)}</span></div>
      <div class="row"><span>未平倉 <b class="price">${fmt(p.oi, 1)}%</b></span><span class="num small">20 日平均 ${fmt(p.oi_avg20, 1)}%・5 日 ${signed(p.oi_chg5, 1)}・近一年百分位 ${p.oi_pct1y == null ? "—" : Math.round(p.oi_pct1y * 100)}</span></div>
      <div class="chart" id="cpcr"></div>
      <div class="small muted legend"><span style="color:#2b8fd6">━ 未平倉 P/C</span>　<span style="color:#c08a1e">━ 成交量 P/C（${fmt(p.vol, 1)}%）</span>　<span>┄ 100%</span></div>
      <p class="small muted">賣權未平倉量 ÷ 買權未平倉量。結算日前後數字容易跳動。</p></div>`);
  }
  if (lt) {
    cards.push(`<div class="card"><div class="row"><h3>台指期大額交易人與外資部位</h3><span class="small muted">${esc(lt.date)}</span></div>
      <div class="row"><span>前十大交易人淨部位 <b class="price ${cls(lt.top10)}">${signed(lt.top10)}</b> 口</span><span class="num small">5 日 ${signed(lt.top10_chg5)}・20 日 ${signed(lt.top10_chg20)}</span></div>
      <div class="small">前十大特定法人 <b class="${cls(lt.legal10)}">${signed(lt.legal10)}</b>（5 日 ${signed(lt.legal10_chg5)}）・前五大 ${signed(lt.top5)}・外資台指期 <b class="${cls(lt.foreign)}">${signed(lt.foreign)}</b>（5 日 ${signed(lt.foreign_chg5)}）</div>
      <div class="chart" id="clarge"></div>
      <div class="small muted legend"><span style="color:#d9822b">━ 前十大交易人</span>　<span style="color:#2b6fd6">━ 前十大特定法人</span>　<span style="color:#8a5cf6">━ 外資（大台）</span></div>
      <p class="small muted">全部月份合計。大額交易人換算為大台口數（小台 ÷4、微台 ÷20）；外資只計大台，兩者口徑不同。</p></div>`);
  }
  box.innerHTML = cards.join("") || `<div class="card"><p class="muted">目前沒有大盤籌碼資料。</p></div>`;
  const tx = { data: ch.taiex, color: css("--text"), width: 1 };
  if (m) {
    lineChart($("#cmargin"), [{ data: m.series.amt, color: "#d9822b", left: true }, tx]);
    lineChart($("#cmaint"), [{ data: m.series.maint_twse, color: "#2b6fd6", prec: 1 }, { data: m.series.maint_tpex, color: "#8a5cf6", prec: 1 }], [160, 140]);
    lineChart($("#csbl"), [{ data: m.series.sbl, color: "#e0457b", left: true }, tx]);
  }
  if (p) lineChart($("#cpcr"), [{ data: p.series.oi, color: "#2b8fd6", prec: 1 }, { data: p.series.vol, color: "#c08a1e", width: 1, prec: 1 }], [100]);
  if (lt) lineChart($("#clarge"), [{ data: lt.series.top10, color: "#d9822b" }, { data: lt.series.legal10, color: "#2b6fd6" }, { data: lt.series.foreign, color: "#8a5cf6" }], [0]);
}

/* ---------------- 法人買賣 ---------------- */
const sel = { w: 0, who: "foreign" };
try { Object.assign(sel, JSON.parse(localStorage.getItem("mkt.inst") || "{}")); } catch { /* 無法使用 localStorage */ }

function renderInst(d) {
  const box = $("#inst");
  if (!d || !d.windows || !d.windows.length) { box.innerHTML = `<div class="card"><p class="muted">目前沒有法人買賣資料。</p></div>`; return; }
  if (!(sel.w < d.windows.length)) sel.w = 0;
  const w = d.windows[sel.w];
  if (!w[sel.who]) sel.who = "foreign";
  const blk = w[sel.who], both = sel.who === "both";
  const word = (side) => (side === "buy" ? "買超" : "賣超");
  const days = (x, side) => `${side === "buy" ? x.buy_days : x.sell_days} / ${w.days}`;
  const vol = (x) => (x.vol_share == null ? "—" : pct(Math.abs(x.vol_share), 1).replace("+", ""));
  const name = (x) => `<b>${esc(x.symbol)}</b> ${esc(x.name)}`;
  const table = (items, side) => `<div class="table-wrap"><table>
      <thead><tr><th>個股</th><th>${word(side)}金額</th><th>張數</th><th>${word(side)}天數</th><th>區間漲跌</th><th>產業</th><th>規模</th><th>占成交量</th></tr></thead>
      <tbody>${items.map((x) => `<tr><td>${name(x)}</td><td class="${cls(x.amt_e)}">${amt(x.amt_e)}</td>
        <td class="num">${fmt(x.lots, 0)}</td><td>${days(x, side)}</td><td class="${cls(x.chg)}">${pct(x.chg)}</td>
        <td>${esc(x.industry || "—")}</td><td>${esc(x.size || "—")}</td><td>${vol(x)}</td></tr>`).join("") || `<tr><td colspan="8" class="muted">無</td></tr>`}</tbody></table></div>`;
  const tableBoth = (items, side) => `<div class="table-wrap"><table>
      <thead><tr><th>個股</th><th>合計${word(side)}</th><th>外資</th><th>投信</th><th>同步${word(side)}天數</th><th>外資／投信${word(side)}天數</th><th>區間漲跌</th><th>產業</th><th>規模</th></tr></thead>
      <tbody>${items.map((x) => `<tr><td>${name(x)}</td><td class="${cls(x.amt_e)}">${amt(x.amt_e)}</td>
        <td class="${cls(x.foreign_e)}">${amt(x.foreign_e)}</td><td class="${cls(x.trust_e)}">${amt(x.trust_e)}</td>
        <td>${days(x, side)}</td><td>${x.foreign_days}／${x.trust_days}</td><td class="${cls(x.chg)}">${pct(x.chg)}</td>
        <td>${esc(x.industry || "—")}</td><td>${esc(x.size || "—")}</td></tr>`).join("") || `<tr><td colspan="9" class="muted">無</td></tr>`}</tbody></table></div>`;
  const tbl = both ? tableBoth : table;
  const summary = both
    ? `外資與投信區間累計同為買超 ${blk.count_buy ?? "—"} 檔、同為賣超 ${blk.count_sell ?? "—"} 檔`
    : `${esc(blk.name)}合計 <span class="${cls(blk.total_e)}">${amt(blk.total_e)}</span>`;
  const title = (side) => (both ? `外資、投信同步${word(side)}` : `${esc(blk.name)}${word(side)}`);
  box.innerHTML = `<div class="card">
      <div class="seg" role="group" aria-label="區間">${d.windows.map((x, i) => `<button data-w="${i}" aria-pressed="${i === sel.w}">${esc(x.label)}</button>`).join("")}</div>
      <div class="seg" role="group" aria-label="法人">${[["foreign", "外資"], ["trust", "投信"], ["both", "外資＋投信同步"]].filter(([k]) => w[k]).map(([k, n]) => `<button data-who="${k}" aria-pressed="${k === sel.who}">${n}</button>`).join("")}</div>
      <p class="small muted">${esc(w.start)} ～ ${esc(w.end)}（${w.days} 個交易日）・上市櫃普通股・${summary}</p></div>
    <div class="card"><h3>${title("buy")}前 ${blk.buy.length} 名</h3>${tbl(blk.buy, "buy")}</div>
    <div class="card"><h3>${title("sell")}前 ${blk.sell.length} 名</h3>${tbl(blk.sell, "sell")}</div>
    <p class="small muted">金額以每日買賣超股數 × 當日收盤價估算；外資含外資自營商。占成交量＝區間淨買賣超股數 ÷ 區間成交股數。區間漲跌為區間第一天前一日收盤到最新收盤（還原權息）。規模依市值排名：前 50 名大型、51–150 名中型、其餘小型。${both ? "「外資＋投信同步」只列兩者區間累計同為買超（或同為賣超）的個股，依合計金額排序；同步天數＝同一天兩者都買超（或都賣超）的天數。" : ""}排行只是資料整理，法人買賣超不代表後續漲跌，也不是買賣建議。</p>`;
}

document.addEventListener("click", (e) => {
  const b = e.target.closest(".seg button");
  if (!b || !window.__data) return;
  if (b.dataset.w != null) sel.w = +b.dataset.w;
  if (b.dataset.who) sel.who = b.dataset.who;
  try { localStorage.setItem("mkt.inst", JSON.stringify(sel)); } catch { /* 無法使用 localStorage */ }
  renderInst(window.__data.inst);
});

(async () => {
  const kind = document.body.dataset.kind;
  try {
    const r = await fetch("/market/data.json", { cache: "no-cache" });
    if (!r.ok) throw new Error(r.status);
    const data = await r.json();
    window.__data = data;
    $("#loading")?.remove();
    if (kind === "market") renderMarket(data.market);
    if (kind === "inst") renderInst(data.inst);
  } catch (err) {
    $("#loading").textContent = `資料載入失敗（${err.message}），請稍後再試。`;
  }
})();
