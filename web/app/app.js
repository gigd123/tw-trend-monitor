/* 台股趨勢監控：前端（不需要建置工具）。資料來自 data/*.json。 */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 2) => (v == null || isNaN(v) ? "—" : Number(v).toLocaleString("zh-TW", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 1) => (v == null || isNaN(v) ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(d)}%`);
const cls = (v) => (v == null ? "" : v > 0 ? "up" : v < 0 ? "down" : "flat");
const trendCls = (l) => ({ 偏多: "bull", 偏空: "bear", 震盪: "side" }[l] || "");
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

const state = { market: null, index: null, shards: {}, charts: [] };

async function getJSON(path) {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

/* ---------------- 分頁 ---------------- */
document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
  if (location.hash.startsWith("#index/")) history.replaceState(null, "", location.pathname);
  showTab(b.dataset.tab);
}));
function showTab(name) {
  if (name === "longterm") loadLongterm();
  if (name === "inst") loadInst();
  const hl = name === "index" ? "market" : name;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === hl));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  state.charts.forEach((c) => c.resize());
}

/* ---------------- 圖表 ---------------- */
function sliceChart(ch, n) {
  if (!n || ch.t.length <= n) return ch;
  const out = {};
  for (const [k, v] of Object.entries(ch)) out[k] = Array.isArray(v) && v.length === ch.t.length ? v.slice(-n) : v;
  return out;
}
function drawChart(el, ch, { volume = false, bars = 0 } = {}) {
  if (!window.LightweightCharts || !ch || !ch.t.length) return;
  ch = sliceChart(ch, bars);
  const chart = LightweightCharts.createChart(el, {
    autoSize: true,
    layout: { background: { color: "transparent" }, textColor: css("--muted"), fontSize: 11 },
    grid: { vertLines: { color: css("--line") }, horzLines: { color: css("--line") } },
    rightPriceScale: { borderColor: css("--line") },
    timeScale: { borderColor: css("--line") },
    localization: { locale: "zh-TW" },
  });
  const up = css("--up"), down = css("--down");
  const candles = chart.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
  candles.setData(ch.t.map((t, i) => ({ time: t, open: ch.o[i], high: ch.h[i], low: ch.l[i], close: ch.c[i] })));
  const line = (key, color) => {
    const s = chart.addLineSeries({ color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
    s.setData(ch.t.map((t, i) => (ch[key][i] == null ? { time: t } : { time: t, value: ch[key][i] })));
  };
  line("ma10", "#c08a1e"); line("ma20", "#8a5cf6"); line("ma60", "#2b8fd6");
  if (ch.sar && ch.sar.length) {
    // 多、空各一條同色序列（LWC 4.2 隱藏連線時不支援逐點顏色）
    [[1, SAR_UP], [0, SAR_DOWN]].forEach(([dir, color]) => {
      const sar = chart.addLineSeries({ color, lineVisible: false, pointMarkersVisible: true, pointMarkersRadius: 1.5,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      sar.setData(ch.t.map((t, i) => (ch.sar[i] == null || ch.sar_up[i] !== dir ? { time: t } : { time: t, value: ch.sar[i] })));
    });
  }
  if (volume && ch.v && ch.v.length) {
    const v = chart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "vol", color: css("--line") });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    v.setData(ch.t.map((t, i) => ({ time: t, value: ch.v[i] || 0, color: ch.c[i] >= (ch.o[i] ?? ch.c[i]) ? up + "66" : down + "66" })));
  }
  chart.timeScale().fitContent();
  state.charts.push(chart);
  return { chart, candles };
}

/* ---------------- 短中長線 ---------------- */
function trendBlock(tr, id) {
  const names = { short: "短線", mid: "中線", long: "長線" };
  const chips = Object.entries(names).map(([k, n]) =>
    `<button class="chip ${trendCls(tr[k].label)}" data-k="${k}" data-id="${id}">${n} <b>${esc(tr[k].label)}</b></button>`).join("");
  const lists = Object.entries(names).map(([k, n]) =>
    `<ul class="reasons" data-list="${id}-${k}" hidden><li class="muted">${n}（${esc(tr[k].score)}）</li>${tr[k].reasons.map((r) =>
      `<li class="${r.ok === null ? "na" : r.ok ? "ok" : "no"}">${esc(r.text)}</li>`).join("")}</ul>`).join("");
  return `<div class="chips">${chips}</div>${lists}`;
}
document.addEventListener("click", (e) => {
  const b = e.target.closest(".chip[data-k]");
  if (!b) return;
  const id = b.dataset.id;
  document.querySelectorAll(`[data-list^="${id}-"]`).forEach((ul) => {
    ul.hidden = ul.dataset.list === `${id}-${b.dataset.k}` ? !ul.hidden : true;
  });
});
const SAR_UP = "#2b6fd6", SAR_DOWN = "#e0457b";
function sarLine(x) {
  if (!x) return "";
  return `<div class="weak">SAR：<b style="color:${x.up ? SAR_UP : SAR_DOWN}">${x.up ? "多頭（點在股價下方）" : "空頭（點在股價上方）"}</b>${x.since ? `・${esc(x.since)} 翻${x.up ? "多" : "空"}，已 ${x.days} 日` : ""}・明日 SAR ${fmt(x.next)}（距收盤 ${pct(1 / (1 + x.dist) - 1)}）<span class="small muted">　參考用，未經回測</span></div>`;
}
function weakLine(w) {
  if (!w || w.level == null) return "";
  const c = w.level >= 2 ? "down" : w.level === 1 ? "flat" : "up";
  return `<div class="weak">價格轉弱程度：<b class="${c}">${esc(w.label)}</b>${w.days ? `（已 ${w.days} 日）` : ""}</div>`;
}

/* ---------------- 市場總覽 ---------------- */
function renderMarket(m) {
  $("#asof").textContent = `資料日期 ${m.data_date || "—"}・更新 ${new Date(m.generated_at).toLocaleString("zh-TW", { hour12: false })}`;
  $("#notes").innerHTML = m.notes.map(esc).join("<br>");
  const env = m.environment;
  if (env) {
    const badge = { 防禦模式: "defense", 選擇性做多: "select", 積極做多: "attack" }[env.state] || "";
    const b = m.breadth || {};
    $("#env").innerHTML = `<div class="card">
      <div class="row"><h3>市場環境</h3><span class="badge ${badge}">${esc(env.state)}</span></div>
      <p>${esc(env.note)}</p>
      <ul class="reasons">${env.reasons.map((r) => `<li class="na">${esc(r)}</li>`).join("")}</ul>
      <p class="small muted">全市場 ${b.n ?? "—"} 檔個股・近 5 日漲停 ${b.limit_up_5 ?? "—"} 檔次</p></div>`;
  }
  $("#indices").innerHTML = m.indices.map((x, i) => `<div class="card clickable" data-sym="${esc(x.symbol)}" title="點擊查看 ${esc(x.name)} 詳細資訊">
      <div class="row"><h3>${esc(x.name)}</h3><span class="small muted">${esc(x.date)}　<span class="more">詳細 ›</span></span></div>
      <div class="row"><span class="price">${fmt(x.close)}</span>
        <span class="num ${cls(x.chg1)}">${pct(x.chg1, 2)}</span></div>
      <div class="small muted num">5 日 <span class="${cls(x.chg5)}">${pct(x.chg5)}</span>・20 日 <span class="${cls(x.chg20)}">${pct(x.chg20)}</span>・60 日 <span class="${cls(x.chg60)}">${pct(x.chg60)}</span>・距一年高 ${pct(x.dd252)}</div>
      ${trendBlock(x.trend, `idx${i}`)}${weakLine(x.weakness)}${sarLine(x.sar)}
      <div class="chart" id="ichart${i}"></div>
      <div class="small muted legend"><span style="color:#c08a1e">━ 10 日</span>　<span style="color:#8a5cf6">━ 20 日</span>　<span style="color:#2b8fd6">━ 季線</span>　<span style="color:${SAR_UP}">• SAR 多</span>　<span style="color:${SAR_DOWN}">• SAR 空</span></div></div>`).join("");
  m.indices.forEach((x, i) => drawChart($(`#ichart${i}`), x.chart));
  renderSectors(m.sectors);
  renderStrong(m.strong, m.trust);
  renderChips(m.chips);
}

/* ---------------- 大盤籌碼 ---------------- */
const signed = (v, d = 0, u = "") => (v == null ? "—" : `${v > 0 ? "+" : ""}${fmt(v, d)}${u}`);
function lineChart(el, lines, { refs = [] } = {}) {
  if (!window.LightweightCharts || !el) return;
  const chart = LightweightCharts.createChart(el, {
    autoSize: true, layout: { background: { color: "transparent" }, textColor: css("--muted"), fontSize: 11 },
    grid: { vertLines: { color: css("--line") }, horzLines: { color: css("--line") } },
    rightPriceScale: { borderColor: css("--line") }, leftPriceScale: { borderColor: css("--line"), visible: lines.some((l) => l.left) },
    timeScale: { borderColor: css("--line") }, localization: { locale: "zh-TW" } });
  lines.forEach((l, i) => {
    if (!l.data || !l.data.length) return;
    const s = chart.addLineSeries({ color: l.color, lineWidth: l.width || 2, priceScaleId: l.left ? "left" : "right",
      priceLineVisible: false, lastValueVisible: true, title: "",
      priceFormat: { type: "price", precision: l.prec || 0, minMove: l.prec ? 0.1 : 1 } });
    s.setData(l.data.map(([t, v]) => (v == null ? { time: t } : { time: t, value: v })));
    if (i === 0) refs.forEach((r) => s.createPriceLine({ price: r.price, color: css("--muted"), lineWidth: 1, lineStyle: 2, title: r.title || "" }));
  });
  chart.timeScale().fitContent();
  state.charts.push(chart);
}
function chgN(series, n) {
  if (!series || series.length <= n) return null;
  const a = series[series.length - 1 - n][1], b = series[series.length - 1][1];
  return a && b != null ? b / a - 1 : null;
}
function marginRead(amtChg, idxChg) {
  if (amtChg == null || idxChg == null) return "";
  const up = idxChg > 0.005, down = idxChg < -0.005, mu = amtChg > 0, md = amtChg < 0;
  if (down && mu) return "近 5 日指數跌、融資增：散戶逢低承接，籌碼偏凌亂。";
  if (up && md) return "近 5 日指數漲、融資減：漲勢不靠散戶槓桿，籌碼較安定。";
  if (up && mu) return "近 5 日融資隨指數增加。";
  if (down && md) return "近 5 日融資隨指數減少（去槓桿）。";
  return "";
}
function maintTag(v) {
  if (v == null) return "";
  const [t, c] = v < 140 ? ["低", "down"] : v < 160 ? ["偏低", "flat"] : v < 175 ? ["中性", ""] : ["偏高", "up"];
  return ` <span class="tag ${c === "down" ? "near" : ""}">${t}</span>`;
}
function renderChips(ch) {
  const box = $("#chips");
  if (!box) return;
  if (!ch) {
    box.innerHTML = `<div class="card"><p class="muted">尚無大盤籌碼資料（執行 <code>twtm chips update</code> 後重新產生網站）。</p></div>`;
    return;
  }
  const m = ch.margin, p = ch.pcr, lt = ch.large;
  const idx5 = chgN(ch.taiex, 5);
  const cards = [];
  if (m) {
    cards.push(`<div class="card"><div class="row"><h3>融資餘額</h3><span class="small muted">${esc(m.date)}</span></div>
      <div class="row"><span class="price">${fmt(m.amt_e, 0)} 億</span><span class="num small">5 日 <span class="${cls(m.amt_chg5)}">${signed(m.amt_chg5, 0, " 億")}</span>・20 日 <span class="${cls(m.amt_chg20)}">${signed(m.amt_chg20, 0, " 億")}</span></span></div>
      <p class="small">${esc(marginRead(m.amt_chg5, idx5))}</p>
      <div class="chart" id="cmargin"></div>
      <div class="small muted legend"><span style="color:#d9822b">━ 融資金額（億，左）</span>　<span style="color:${css("--text") || "#222"}">━ 加權指數（右）</span></div></div>`);
    cards.push(`<div class="card"><div class="row"><h3>融資維持率（估算）</h3><span class="small muted">${esc(m.maint_date || "—")}</span></div>
      <div class="row"><span>上市 <b class="price">${m.maint_twse == null ? "—" : fmt(m.maint_twse, 1) + "%"}</b>${maintTag(m.maint_twse)}</span>
        <span>上櫃 <b>${m.maint_tpex == null ? "—" : fmt(m.maint_tpex, 1) + "%"}</b>${maintTag(m.maint_tpex)}</span></div>
      <div class="chart" id="cmaint"></div>
      <div class="small muted legend"><span style="color:#2b6fd6">━ 上市</span>　<span style="color:#8a5cf6">━ 上櫃</span>　<span>┄ 160%、140%</span></div>
      <p class="small muted">＝個股融資張數 × 收盤 ÷ 融資金額。經驗值：低於約 160% 偏低、140% 以下常伴隨斷頭賣壓（個股 130% 追繳），未回測。</p></div>`);
    cards.push(`<div class="card"><div class="row"><h3>借券賣出餘額</h3><span class="small muted">${esc(m.date)}</span></div>
      <div class="row"><span class="price">${fmt(m.sbl_e, 0)} 億</span><span class="num small">5 日 <span class="${cls(-m.sbl_chg5)}">${signed(m.sbl_chg5, 0, " 億")}</span>・20 日 <span class="${cls(-m.sbl_chg20)}">${signed(m.sbl_chg20, 0, " 億")}</span></span></div>
      <p class="small muted">融券 ${fmt(m.short_lots, 0)} 張（5 日 ${signed(m.short_chg5)}）。借券賣出以外資、法人為主（含避險），餘額市值會隨股價變動。</p>
      <div class="chart" id="csbl"></div>
      <div class="small muted legend"><span style="color:#e0457b">━ 借券賣出餘額市值（億，左）</span>　<span>━ 加權指數（右）</span></div></div>`);
  }
  if (p) {
    cards.push(`<div class="card"><div class="row"><h3>選擇權 Put/Call 比</h3><span class="small muted">${esc(p.date)}</span></div>
      <div class="row"><span>未平倉 <b class="price">${fmt(p.oi, 1)}%</b></span><span class="num small">20 日均 ${fmt(p.oi_avg20, 1)}%・5 日 ${signed(p.oi_chg5, 1)}・近一年百分位 ${p.oi_pct1y == null ? "—" : Math.round(p.oi_pct1y * 100)}</span></div>
      <p class="small muted">成交量 P/C ${fmt(p.vol, 1)}%。台灣常見解讀：未平倉 P/C 上升＝賣方在下方賣 Put 建立支撐（偏多），下降偏空；結算前後會失真，解讀有爭議，未回測。</p>
      <div class="chart" id="cpcr"></div>
      <div class="small muted legend"><span style="color:#2b8fd6">━ 未平倉 P/C</span>　<span style="color:#c08a1e">━ 成交量 P/C</span>　<span>┄ 100%</span></div></div>`);
  }
  if (lt) {
    cards.push(`<div class="card"><div class="row"><h3>台指期大額交易人</h3><span class="small muted">${esc(lt.date)}</span></div>
      <div class="row"><span>前十大淨部位 <b class="price ${cls(lt.top10)}">${signed(lt.top10)}</b> 口</span><span class="num small">5 日 ${signed(lt.top10_chg5)}・20 日 ${signed(lt.top10_chg20)}</span></div>
      <div class="small">前十大特定法人 <b class="${cls(lt.legal10)}">${signed(lt.legal10)}</b>（5 日 ${signed(lt.legal10_chg5)}）・前五大 ${signed(lt.top5)}・外資台指期 <b class="${cls(lt.foreign)}">${signed(lt.foreign)}</b>（5 日 ${signed(lt.foreign_chg5)}）</div>
      <div class="chart" id="clarge"></div>
      <div class="small muted legend"><span style="color:#d9822b">━ 前十大交易人</span>　<span style="color:#2b6fd6">━ 前十大特定法人</span>　<span style="color:#8a5cf6">━ 外資（大台口數）</span></div>
      <p class="small muted">全部月份合計；大額交易人以大台計（小台 ÷4、微台 ÷20），外資只計大台，兩者口徑不同，看方向與變化即可。</p></div>`);
  }
  box.innerHTML = cards.join("");
  $("#chipsnote").textContent = "大盤籌碼為參考資訊，尚未回測驗證，不納入市場環境判斷；短線籌碼常領先價格，但也常反覆。";
  const tx = { data: ch.taiex, color: css("--text") || "#222", width: 1 };
  if (m) {
    lineChart($("#cmargin"), [{ data: m.series.amt, color: "#d9822b", left: true }, tx]);
    lineChart($("#cmaint"), [{ data: m.series.maint_twse, color: "#2b6fd6", prec: 1 }, { data: m.series.maint_tpex, color: "#8a5cf6", prec: 1 }],
      { refs: [{ price: 160 }, { price: 140 }] });
    lineChart($("#csbl"), [{ data: m.series.sbl, color: "#e0457b", left: true }, tx]);
  }
  if (p) lineChart($("#cpcr"), [{ data: p.series.oi, color: "#2b8fd6", prec: 1 }, { data: p.series.vol, color: "#c08a1e", width: 1, prec: 1 }], { refs: [{ price: 100 }] });
  if (lt) lineChart($("#clarge"), [{ data: lt.series.top10, color: "#d9822b" }, { data: lt.series.legal10, color: "#2b6fd6" }, { data: lt.series.foreign, color: "#8a5cf6" }], { refs: [{ price: 0 }] });
}

/* ---------------- 強勢股 ---------------- */
const amt = (e) => (e == null ? "—" : `${e > 0 ? "+" : ""}${fmt(e, 2)} 億`);
const sizeTag = (x) => (x.size ? `<span class="tag ${x.size === "小型" ? "near" : ""}">${esc(x.size)}</span>` : "—");
const trustCell = (it) => (it ? `${it.trust_days20} 天・<span class="${cls(it.trust_amt20_e)}">${amt(it.trust_amt20_e)}</span>` : "—");

function sectorCounts(items) {
  const m = {};
  items.forEach((x) => { if (x.industry) m[x.industry] = (m[x.industry] || 0) + 1; });
  return m;
}
function sectorNote(items, advice = true) {
  const m = sectorCounts(items);
  const list = Object.entries(m).sort((a, b) => b[1] - a[1]);
  const heavy = list.filter(([, n]) => n >= 3);
  return `<p class="small ${heavy.length ? "" : "muted"}" style="margin:8px 0 0">產業分布：${list.map(([k, n]) => `${esc(k)} ${n}`).join("、")}。${heavy.length ? `<b>${heavy.map(([k]) => esc(k)).join("、")}集中度高</b>${advice ? "：同產業走勢高度連動，實際買進建議同產業最多 2 檔。" : "：法人資金集中在這些族群。"}` : ""}</p>`;
}
const sectorTag = (x, counts) => (counts[x.industry] >= 3 ? ` <span class="tag near">同產業 ${counts[x.industry]}</span>` : "");

function renderTrust(tr) {
  if (!tr || !tr.n_days) return `<div class="card" style="margin-top:12px"><h3>投信近 20 日常買</h3><p class="warnbox">尚無個股法人資料。執行 <code>twtm stocks inst</code>（每日更新已包含）後重新產生網站。</p></div>`;
  const tl = (t) => ["short", "mid", "long"].map((k) => `<span class="chip ${trendCls(t[k])}" style="padding:1px 7px">${esc(t[k])}</span>`).join(" ");
  const tcounts = sectorCounts(tr.items);
  return `<div class="card" style="margin-top:12px"><h3>投信近 20 日常買</h3>
    <p class="small muted">${esc(tr.criteria)}。符合 ${tr.count} 檔，列前 ${tr.items.length} 檔。${tr.n_days < 20 ? `（目前只有 ${tr.n_days} 個交易日的資料）` : ""}</p>
    <div class="table-wrap"><table>
      <thead><tr><th>個股</th><th>規模</th><th>產業</th><th>買超天數</th><th>連買</th><th>20 日買超</th><th>占股本</th><th>20 日漲跌</th><th>短／中／長</th></tr></thead>
      <tbody>${tr.items.map((x) => `<tr class="link" data-code="${esc(x.symbol)}">
        <td><b>${esc(x.symbol)}</b> ${esc(x.name)}</td><td>${sizeTag(x)}</td>
        <td>${esc(x.industry || "—")}${x.sector_tier === "主流候選" ? ` <span class="tag">主流</span>` : ""}${sectorTag(x, tcounts)}</td>
        <td>${x.trust_days20} / 20</td><td>${x.trust_streak || "—"}</td>
        <td class="${cls(x.trust_amt20_e)}">${amt(x.trust_amt20_e)}</td>
        <td>${x.trust_pct_cap20 != null ? pct(x.trust_pct_cap20, 2).replace("+", "") : "—"}</td>
        <td class="${cls(x.chg20)}">${pct(x.chg20)}</td><td>${tl(x.trend)}</td></tr>`).join("") || `<tr><td colspan="9" class="muted">目前沒有符合條件的個股</td></tr>`}</tbody>
    </table></div>
    ${sectorNote(tr.items)}
    <p class="small muted">金額以每日買超股數 × 當日收盤估算。占股本＝20 日買超股數 ÷ 發行股數（以面額 10 元估算），中小型股投信持續買進時這個比例會比較明顯。投信也會因季底作帳、基金申購贖回而進出，常買不代表會漲。</p>
  </div>`;
}

function renderStrong(st, trust) {
  if (!st) { $("#strong").innerHTML = `<p class="muted">尚無資料</p>`; return; }
  const scounts = sectorCounts(st.items);
  const tl = (t) => ["short", "mid", "long"].map((k) => `<span class="chip ${trendCls(t[k])}" style="padding:1px 7px">${esc(t[k])}</span>`).join(" ");
  $("#strong").innerHTML = `
  <div class="card">
    <p style="margin:0">條件：${st.criteria.map(esc).join("、")}。</p>
    <p class="small muted">${esc(st.ranking)}。符合全部條件 ${st.strict_count} 檔${st.strict_count < 10 ? `；不足 10 檔，以${esc(st.near_criteria)}補足並標示「接近」` : ""}。</p>
    <div class="table-wrap"><table>
      <thead><tr><th>個股</th><th>規模</th><th>產業（排名）</th><th>收盤</th><th>20 日</th><th>60 日</th><th>距一年高</th><th>短／中／長</th><th>投信 20 日</th><th>轉弱</th><th>型態</th></tr></thead>
      <tbody>${st.items.map((x) => `<tr class="link" data-code="${esc(x.symbol)}">
        <td><b>${esc(x.symbol)}</b> ${esc(x.name)} ${x.strict ? "" : `<span class="tag near">接近</span>`}</td>
        <td>${sizeTag(x)}</td>
        <td>${esc(x.industry)}（${x.sector_rank}）${sectorTag(x, scounts)}</td>
        <td>${fmt(x.close)}</td><td class="${cls(x.chg20)}">${pct(x.chg20)}</td><td class="${cls(x.chg60)}">${pct(x.chg60)}</td>
        <td>${pct(x.dd252)}</td><td>${tl(x.trend)}</td><td>${trustCell(x.inst)}</td><td>${esc(x.weakness)}</td>
        <td style="text-align:left">${x.patterns.length ? x.patterns.map((p) => `<span class="tag">${esc(p)}</span>`).join(" ") : "—"}</td></tr>`).join("") || `<tr><td colspan="11" class="muted">目前沒有符合條件的個股</td></tr>`}</tbody>
    </table></div>
    ${sectorNote(st.items)}
    <p class="small muted">規模依市值排名：前 50 名大型、51～150 名中型、其餘小型。投信 20 日＝近 20 個交易日投信買超天數・累計買超金額。點選個股查看完整分析與停損試算。強勢股是「目前趨勢最強」的清單，不代表適合追高；進場前請看個股頁的進場型態與停損距離。</p>
  </div>${renderTrust(trust)}`;
}
$("#strong").addEventListener("click", (e) => { const tr = e.target.closest("tr[data-code]"); if (tr) openStock(tr.dataset.code); });

/* ---------------- 法人買賣超排行 ---------------- */
let instData = null;
const instSel = { w: 0, who: "foreign" };
try { const v = JSON.parse(localStorage.getItem("twtm.inst") || "null"); if (v) Object.assign(instSel, v); } catch {}
async function loadInst() {
  if (instData) return;
  try { instData = await getJSON("data/inst.json"); renderInst(); }
  catch (e) { $("#inst").innerHTML = `<p class="warnbox">無法載入法人資料：${esc(e.message)}。執行 <code>twtm stocks inst</code> 後重新產生網站。</p>`; }
}
function renderInst() {
  const d = instData;
  if (!d || !d.windows || !d.windows.length) { $("#inst").innerHTML = `<p class="warnbox">尚無個股法人資料。執行 <code>twtm stocks inst</code>（每日更新已包含）後重新產生網站。</p>`; return; }
  if (instSel.w >= d.windows.length) instSel.w = 0;
  if (!d.windows[instSel.w][instSel.who]) instSel.who = "foreign";
  const w = d.windows[instSel.w], blk = w[instSel.who], isBoth = instSel.who === "both";
  const tl = (t) => ["short", "mid"].map((k) => `<span class="chip ${trendCls(t[k])}" style="padding:1px 7px">${esc(t[k])}</span>`).join(" ");
  const table = (items, side) => {
    const counts = sectorCounts(items);
    return `<div class="table-wrap"><table>
      <thead><tr><th>個股</th><th>${side === "buy" ? "買超" : "賣超"}金額</th><th>張數</th><th>${side === "buy" ? "買超" : "賣超"}天數</th><th>區間漲跌</th><th>規模</th><th>產業</th><th>占成交量</th><th>短／中</th></tr></thead>
      <tbody>${items.map((x) => `<tr class="link" data-code="${esc(x.symbol)}">
        <td><b>${esc(x.symbol)}</b> ${esc(x.name)}</td>
        <td class="${cls(x.amt_e)}">${amt(x.amt_e)}</td><td>${x.lots.toLocaleString()}</td>
        <td>${side === "buy" ? x.buy_days : x.sell_days} / ${w.days}</td>
        <td class="${cls(x.chg)}">${pct(x.chg)}</td><td>${sizeTag(x)}</td>
        <td>${esc(x.industry || "—")}${sectorTag(x, counts)}</td>
        <td>${x.vol_share == null ? "—" : pct(x.vol_share, 1).replace("+", "")}</td>
        <td>${tl(x.trend)}</td></tr>`).join("") || `<tr><td colspan="9" class="muted">無</td></tr>`}</tbody>
    </table></div>${items.length ? sectorNote(items, false) : ""}`;
  };
  const tableBoth = (items, side) => {
    const counts = sectorCounts(items), word = side === "buy" ? "買超" : "賣超";
    return `<div class="table-wrap"><table>
      <thead><tr><th>個股</th><th>合計${word}</th><th>外資</th><th>投信</th><th>同步${word}天數</th><th>外資／投信${word}天數</th><th>區間漲跌</th><th>規模</th><th>產業</th><th>占成交量</th><th>短／中</th></tr></thead>
      <tbody>${items.map((x) => `<tr class="link" data-code="${esc(x.symbol)}">
        <td><b>${esc(x.symbol)}</b> ${esc(x.name)}</td>
        <td class="${cls(x.amt_e)}">${amt(x.amt_e)}</td>
        <td class="${cls(x.foreign_e)}">${amt(x.foreign_e)}</td><td class="${cls(x.trust_e)}">${amt(x.trust_e)}</td>
        <td>${side === "buy" ? x.buy_days : x.sell_days} / ${w.days}</td>
        <td>${x.foreign_days}／${x.trust_days}</td>
        <td class="${cls(x.chg)}">${pct(x.chg)}</td><td>${sizeTag(x)}</td>
        <td>${esc(x.industry || "—")}${sectorTag(x, counts)}</td>
        <td>${x.vol_share == null ? "—" : pct(x.vol_share, 1).replace("+", "")}</td>
        <td>${tl(x.trend)}</td></tr>`).join("") || `<tr><td colspan="11" class="muted">無</td></tr>`}</tbody>
    </table></div>${items.length ? sectorNote(items, false) : ""}`;
  };
  const tbl = isBoth ? tableBoth : table;
  const summary = isBoth
    ? `外資與投信區間累計同為買超 ${blk.count_buy} 檔、同為賣超 ${blk.count_sell} 檔（上市櫃普通股）`
    : `${esc(blk.name)}在上市櫃普通股合計 <span class="${cls(blk.total_e)}">${amt(blk.total_e)}</span>`;
  $("#inst").innerHTML = `
  <div class="card">
    <div class="ranges" id="instw">${d.windows.map((x, i) => `<button data-w="${i}" class="${i === instSel.w ? "on" : ""}">${esc(x.label)}</button>`).join("")}</div>
    <div class="ranges" id="instwho">${[["foreign", "外資"], ["trust", "投信"], ["both", "外資＋投信"]].filter(([k]) => w[k]).map(([k, n]) => `<button data-who="${k}" class="${k === instSel.who ? "on" : ""}">${n}</button>`).join("")}</div>
    <p class="small muted">${esc(w.start)} ～ ${esc(w.end)}（${w.days} 個交易日）・${summary}</p>
  </div>
  <div class="card" style="margin-top:12px"><h3>${isBoth ? "外資、投信同步買超" : esc(blk.name) + "買超"}前 ${blk.buy.length} 名</h3>${tbl(blk.buy, "buy")}</div>
  <div class="card" style="margin-top:12px"><h3>${isBoth ? "外資、投信同步賣超" : esc(blk.name) + "賣超"}前 ${blk.sell.length} 名</h3>${tbl(blk.sell, "sell")}</div>
  <p class="small muted">金額以每日買賣超股數 × 當日收盤估算；外資含外資自營商。占成交量＝區間淨買賣超股數 ÷ 區間成交股數。${isBoth ? "「外資＋投信」只列兩者區間累計同為買超（或同為賣超）的個股，依合計金額排序；同步天數＝同一天兩者都買超（或都賣超）的天數。" : ""}區間漲跌為區間第一天前一日收盤到最新收盤（還原權息）。
  法人買賣超是籌碼面參考，尚未回測驗證；外資常因指數調整、匯率、避險而大量進出，單一區間的買賣超不代表後續漲跌。點選個股查看完整分析。</p>`;
}
$("#inst").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-w], button[data-who]");
  if (b) {
    if (b.dataset.w != null) instSel.w = +b.dataset.w;
    if (b.dataset.who) instSel.who = b.dataset.who;
    try { localStorage.setItem("twtm.inst", JSON.stringify(instSel)); } catch {}
    renderInst();
    return;
  }
  const tr = e.target.closest("tr[data-code]");
  if (tr) openStock(tr.dataset.code);
});

/* ---------------- 長線參考：波浪理論＋景氣燈號 ---------------- */
let longtermLoaded = false;
async function loadLongterm() {
  if (longtermLoaded) return;
  longtermLoaded = true;
  try { renderLongterm(await getJSON("data/longterm.json")); }
  catch (e) { longtermLoaded = false; $("#longterm").innerHTML = `<p class="warnbox">無法載入：${esc(e.message)}</p>`; }
}
function renderLongterm(lt) {
  const w = lt.wave, b = lt.business || { items: [] };
  let html = "";
  if (w) {
    const active = w.scenarios.find((x) => x.active);
    html += `<div class="card">
      <div class="row"><h3>波浪理論：加權指數</h3><span class="small muted">數浪標註 ${esc(w.as_of)}・資料 ${esc(w.date)}</span></div>
      <p>${esc(w.summary)}</p>
      ${w.stale ? `<div class="warnbox">數浪標註日之後又出現新的轉折（${w.new_pivots.map((p) => `${p.date} ${p.type === "H" ? "高" : "低"} ${fmt(p.price, 0)}`).join("、")}），標註可能需要重新檢視。</div>` : ""}
      <div class="row" style="margin-top:6px"><span>目前收盤 <b class="num">${fmt(w.close)}</b></span>${active ? `<span class="badge ${active.name === "偏多" ? "attack" : active.name === "偏空" ? "defense" : "select"}">目前情境：${esc(active.name)}</span>` : ""}</div>
      <div class="ranges">${w.counts.map((c, i) => `<button data-c="${i}" class="${i ? "" : "on"}">${esc(c.short)}</button>`).join("")}</div>
      <p class="small muted" id="wcountnote"></p>
      <div class="chart huge" id="wchart"></div>
      <p class="small muted">週 K 線（2022 年起）。標記為數浪標註；轉折高低點由程式自動找出。</p>
    </div>
    <div class="two" style="margin-top:12px">
      <div class="card">${w.counts.map((c, i) => `<h3${i ? ' style="margin-top:14px"' : ""}>${esc(c.name)}${c.valid === false ? ' <span class="tag near">已失效</span>' : c.valid ? ' <span class="tag">仍成立</span>' : ""}</h3>
        ${c.source ? `<p class="small muted">${esc(c.source)}</p>` : ""}${c.valid === false ? `<p class="warnbox">${esc(c.invalid_text)}</p>` : ""}<pre class="wave">${esc(c.text)}</pre>`).join("")}</div>
      <div class="card"><h3>情境（依最新收盤自動判斷）</h3>
        ${w.scenarios.map((x) => `<div class="scen ${x.active ? "active" : ""}"><b>${esc(x.name)}</b>${x.active ? `<span class="tag">目前</span>` : ""}<div>${esc(x.text)}</div></div>`).join("")}</div>
    </div>
    <div class="two" style="margin-top:12px">
      <div class="card"><h3>關鍵價位</h3><div class="table-wrap"><table><thead><tr><th>價位</th><th>意義</th><th>距收盤</th></tr></thead><tbody>
        ${w.levels.map((l) => `<tr><td>${fmt(l.price, 0)}</td><td style="text-align:left;white-space:normal">${esc(l.label)}</td><td class="${cls(1 / (1 + l.dist) - 1)}">${pct(1 / (1 + l.dist) - 1)}</td></tr>`).join("")}
      </tbody></table></div>
      ${w.fib.map((f) => `<p class="small" style="margin:10px 0 2px"><b>費波那契回檔：${esc(f.name)}</b></p>
        <div class="table-wrap"><table><tbody>${f.levels.map((l) => `<tr><td>${(l.ratio * 100).toFixed(1)}%</td><td>${fmt(l.price, 0)}</td><td class="${cls(1 / (1 + l.dist) - 1)}">${pct(1 / (1 + l.dist) - 1)}</td></tr>`).join("")}</tbody></table></div>`).join("")}
      </div>
      <div class="card"><h3>主要轉折（漲跌 ≥ 20%）</h3><div class="table-wrap"><table><thead><tr><th>日期</th><th>高／低</th><th>點位</th><th>幅度</th></tr></thead><tbody>
        ${w.pivots_major.map((p) => `<tr><td>${esc(p.date)}</td><td>${p.type === "H" ? "高" : "低"}</td><td>${fmt(p.price, 0)}</td><td class="${cls(p.chg)}">${p.chg == null ? "—" : pct(p.chg)}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="small muted">數浪很主觀，同一段走勢可以有不同數法，常要事後才能確認。</p></div>
    </div>`;
  }
  const pr = lt.pe_river || { items: [] };
  const BAND_COLORS = ["#7b3fbf", "#2747a8", "#2e9e4f", "#e0b400", "#e07b00", "#c0392b"];
  html += `<div class="card" style="margin-top:12px"><h3>本益比河流圖（加權指數）</h3>`;
  if (!pr.items.length) {
    html += `<p class="warnbox">尚未取得大盤本益比資料。執行 <code>twtm valuation update</code>（每日更新已包含，第一次約 40 分鐘）後重新產生網站。</p>`;
  } else {
    html += `<div class="row"><span>目前本益比 <b class="num">${fmt(pr.pe, 1)}</b> 倍</span><span class="small muted">收盤 ${fmt(pr.close)}（${esc(pr.date)}）・隱含 EPS ${fmt(pr.eps, 0)} 點（${esc(pr.eps_date)} 財報基準）</span></div>
      <p class="small">${esc(pr.since.slice(0, 4))} 年以來：中位數 ${fmt(pr.pe_median, 1)} 倍、最低 ${fmt(pr.pe_min, 1)}、最高 ${fmt(pr.pe_max, 1)}；目前高於 ${(pr.pe_pct * 100).toFixed(0)}% 的月份。</p>
      <div class="chart huge" id="pechart"></div>
      <div class="small muted legend">${pr.multiples.map((m, i) => `<span style="color:${BAND_COLORS[i]}">━ ${m} 倍</span>`).join("　")}　<b>━ 加權指數（月底）</b></div>
      <div class="table-wrap"><table><thead><tr><th>本益比</th><th>對應指數（目前 EPS）</th><th>距收盤</th></tr></thead><tbody>
        ${pr.levels.map((l, i) => `<tr><td><span style="color:${BAND_COLORS[i]}">●</span> ${l.m} 倍</td><td>${fmt(l.price, 0)}</td><td class="${cls(l.dist)}">${pct(l.dist)}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="small muted">大盤本益比＝有獲利（有本益比）上市公司的總市值 ÷ 總盈餘（近四季 EPS，證交所個股本益比）；歷史股數以目前股本近似、不含已下市公司，與官方數字略有差異。
      EPS 是已公布的過去四季，會落後；獲利下修時整條河流會往下移。本益比適合判斷長線貴或便宜，不適合抓短線買賣點。</p>`;
  }
  html += `</div>`;
  html += `<div class="card" style="margin-top:12px"><h3>景氣對策信號（國發會）</h3>`;
  if (!b.items.length) {
    html += `<p class="warnbox">尚未取得景氣燈號資料。國發會網站擋雲端主機，請在家裡電腦取得：從國發會「景氣指標查詢系統」下載 CSV 後執行 <code>twtm macro import-ndc 檔案.csv</code>，或請本機 Claude Code 接上自動抓取（見 docs/claude-local-setup.md）。</p>`;
  } else {
    const last = b.items[b.items.length - 1];
    html += `<div class="row"><span><span class="bigbadge lt-${last.color}">${esc(last.light)}</span>　<b class="num">${last.score}</b> 分</span><span class="small muted">${esc(last.month)}</span></div>
      <div class="lights" title="近 ${b.items.length} 個月">${b.items.map((x) => `<span class="lt-${x.color}" title="${esc(x.month)} ${esc(x.light)} ${x.score} 分"></span>`).join("")}</div>
      <p class="small muted">近 ${b.items.length} 個月，由左到右。紅燈 45–38、黃紅燈 37–32、綠燈 31–23、黃藍燈 22–17、藍燈 16–9 分。</p>
      <div class="table-wrap"><table><thead><tr><th>月份</th><th>燈號</th><th>分數</th><th>領先指標</th><th>領先指標（不含趨勢）</th></tr></thead><tbody>
      ${b.items.slice(-12).reverse().map((x) => `<tr><td>${esc(x.month)}</td><td>${esc(x.light)}</td><td>${x.score}</td><td>${x.leading == null ? "—" : fmt(x.leading)}</td><td>${x.leading_notrend == null ? "—" : fmt(x.leading_notrend)}</td></tr>`).join("")}
      </tbody></table></div>`;
  }
  html += `<p class="small muted">景氣燈號為落後於股價的總經指標：股市常在藍燈時落底、在紅燈時見頂，適合當長線背景，不適合判斷短線進出。</p></div>`;
  $("#longterm").innerHTML = html;
  if (pr.items.length && window.LightweightCharts) {
    const chart = LightweightCharts.createChart($("#pechart"), {
      autoSize: true, layout: { background: { color: "transparent" }, textColor: css("--muted"), fontSize: 11 },
      grid: { vertLines: { color: css("--line") }, horzLines: { color: css("--line") } },
      rightPriceScale: { borderColor: css("--line"), mode: 1 }, timeScale: { borderColor: css("--line") },
      localization: { locale: "zh-TW" } });
    pr.multiples.forEach((m, i) => {
      const s = chart.addLineSeries({ color: BAND_COLORS[i], lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      s.setData(pr.items.map((x) => ({ time: x.t, value: x.bands[i] })));
    });
    const idx = chart.addLineSeries({ color: css("--text") || "#222", lineWidth: 2, priceLineVisible: false });
    idx.setData(pr.items.map((x) => ({ time: x.t, value: x.c })));
    chart.timeScale().fitContent();
    state.charts.push(chart);
  }
  if (w) {
    let wc = null;
    const draw = (which) => {
      if (wc) { try { wc.chart.remove(); } catch {} state.charts = state.charts.filter((c) => c !== wc.chart); }
      const ch = { ...w.chart, ma10: w.chart.t.map(() => null), ma20: w.chart.t.map(() => null), ma60: w.chart.t.map(() => null) };
      wc = drawChart($("#wchart"), ch);
      if (!wc) return;
      const cnt = w.counts[which];
      const note = $("#wcountnote");
      if (note) note.textContent = cnt.levels.length ? `虛線（彩色）為此數法的預估點位：${cnt.levels.map((l) => `${fmt(l.price, 0)} ${l.label}`).join("；")}` : "";
      const marks = cnt.labels.map((l) => {
        const i = w.chart.t.findIndex((t) => t >= l.date);
        if (i < 0) return null;
        const piv = (w.pivots_minor.concat(w.pivots_major)).find((p) => p.date === l.date);
        const top = piv ? piv.type === "H" : w.chart.c[i] >= w.chart.o[i];
        return { time: w.chart.t[i], position: top ? "aboveBar" : "belowBar", color: css("--accent"), shape: top ? "arrowDown" : "arrowUp", text: l.label };
      }).filter(Boolean).sort((a, b) => (a.time < b.time ? -1 : 1));
      wc.candles.setMarkers(marks);
      (w.levels || []).forEach((l) => wc.candles.createPriceLine({ price: l.price, color: css("--muted"), lineWidth: 1, lineStyle: 2, title: fmt(l.price, 0) }));
      cnt.levels.forEach((l) => wc.candles.createPriceLine({ price: l.price, color: css("--accent"), lineWidth: 1, lineStyle: 1, title: fmt(l.price, 0) }));
    };
    draw(0);
    document.querySelectorAll("#longterm .ranges button").forEach((btn) => btn.addEventListener("click", () => {
      document.querySelectorAll("#longterm .ranges button").forEach((o) => o.classList.toggle("on", o === btn));
      draw(btn.dataset.c);
    }));
  }
}

function renderSectors(rows) {
  $("#sectors").innerHTML = `<div class="table-wrap"><table>
    <thead><tr><th>產業</th><th>排名</th><th>分類</th><th>家數</th><th>站上20日線</th><th>站上季線</th><th>5日中位數</th><th>20日中位數</th><th>5日漲停</th></tr></thead>
    <tbody>${rows.map((r) => `<tr><td>${esc(r.industry)}</td><td>${r.rank}</td>
      <td class="${r.tier === "主流候選" ? "up" : r.tier === "弱勢" ? "down" : ""}">${esc(r.tier)}</td><td>${r.n}</td>
      <td>${pct(r.above_ma20, 0).replace("+", "")}</td><td>${pct(r.above_ma60, 0).replace("+", "")}</td>
      <td class="${cls(r.ret5)}">${pct(r.ret5)}</td><td class="${cls(r.ret20)}">${pct(r.ret20)}</td><td>${r.limit_up_5}</td></tr>`).join("")}</tbody></table></div>`;
}

$("#indices").addEventListener("click", (e) => {
  if (e.target.closest(".chip, .reasons")) return;      // 短中長線標籤：展開原因，不跳頁
  const card = e.target.closest(".card[data-sym]");
  if (card) location.hash = `#index/${encodeURIComponent(card.dataset.sym)}`;
});

/* ---------------- 指數詳細頁 ---------------- */
/* 依 Phase 2 研究結果標示訊號（reports/phase2-round2-summary.md） */
function sigTag(id) {
  if (/^M(4|5|6)/.test(id)) return `<span class="up">核心</span>`;
  if (/^(V|B)/.test(id)) return `<span class="muted">無預警力</span>`;
  return `<span class="muted">參考</span>`;
}
let detailChart = null;
const RANGES = [["3 個月", 66], ["6 個月", 130], ["1 年", 260]];

function renderIndexDetail(sym) {
  const x = state.market && state.market.indices.find((i) => i.symbol === sym);
  showTab("index");
  window.scrollTo(0, 0);
  if (!x) { $("#indexdetail").innerHTML = `<p class="warnbox">找不到指數 ${esc(sym)}</p>`; return; }
  const names = { short: ["短線", "1–10 日"], mid: ["中線", "2–12 週"], long: ["長線", "3–12 月"] };
  const w = x.weakness || {};
  const st = w.states || {};
  const stateRow = (ok, text) => `<li class="${ok ? "no" : "ok"}">${ok ? "成立" : "未成立"}：${esc(text)}</li>`;
  const hasVol = x.chart_long && x.chart_long.v && x.chart_long.v.some((v) => v);
  $("#indexdetail").innerHTML = `
  <div class="card">
    <div class="row"><h3 style="font-size:20px">${esc(x.name)}</h3><span class="small muted">${esc(x.date)}</span></div>
    <div class="row"><span class="price" style="font-size:28px">${fmt(x.close)}</span><span class="num ${cls(x.chg1)}" style="font-size:18px">${pct(x.chg1, 2)}</span></div>
    <div class="small muted num">5 日 <span class="${cls(x.chg5)}">${pct(x.chg5)}</span>・20 日 <span class="${cls(x.chg20)}">${pct(x.chg20)}</span>・60 日 <span class="${cls(x.chg60)}">${pct(x.chg60)}</span>・距一年高 ${pct(x.dd252)}</div>
    <div class="ranges">${RANGES.map(([l, n], i) => `<button data-n="${n}" class="${i === 1 ? "on" : ""}">${l}</button>`).join("")}</div>
    <div class="chart huge" id="dchart"></div>
    <div class="small muted legend"><span style="color:#c08a1e">━ 10 日線</span>　<span style="color:#8a5cf6">━ 20 日線</span>　<span style="color:#2b8fd6">━ 季線</span>　<span style="color:${SAR_UP}">• SAR 多</span>　<span style="color:${SAR_DOWN}">• SAR 空</span>${hasVol ? "　柱狀：成交量" : ""}</div>
  </div>
  <div class="three">${Object.entries(names).map(([k, [n, span]]) => `<div class="card">
      <h4>${n}<span class="chip ${trendCls(x.trend[k].label)}"><b>${esc(x.trend[k].label)}</b> ${esc(x.trend[k].score)}</span></h4>
      <div class="small muted">${span}</div>
      <ul class="reasons">${x.trend[k].reasons.map((r) => `<li class="${r.ok === null ? "na" : r.ok ? "ok" : "no"}">${esc(r.text)}</li>`).join("")}</ul>
    </div>`).join("")}</div>
  <div class="two" style="margin-top:12px">
    <div class="card"><h3>價格轉弱程度</h3>
      ${weakLine(w)}${sarLine(x.sar)}
      <ul class="states">
        ${stateRow(st.A, "收盤連續 3 日在 20 日線之下（跌破後站不回）")}
        ${stateRow(st.B, "5 日線在 20 日線之下")}
        ${stateRow(st.C, "20 日線下彎（低於 3 日前）")}
      </ul>
      <p class="small muted">0 項＝正常、1 項＝初步轉弱、2 項以上＝明顯轉弱、3 項連續 5 日＝趨勢惡化。這是唯一經過 2005 年以來回測驗證的警示指標。</p>
    </div>
    <div class="card"><h3>關鍵價位</h3>
      <div class="table-wrap"><table><thead><tr><th>位置</th><th>價格</th><th>距收盤</th></tr></thead><tbody>
      ${(x.levels || []).map((l) => `<tr><td>${esc(l.label)}${l.slope ? `<span class="muted small">（${esc(l.slope)}）</span>` : ""}</td><td>${fmt(l.price)}</td><td class="${cls(1 / (1 + l.dist) - 1)}">${pct(1 / (1 + l.dist) - 1)}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="small muted">距收盤：負值＝該價位在收盤之下（支撐），正值＝在收盤之上（壓力）。</p>
    </div>
  </div>
  ${x.signals ? `<div class="card" style="margin-top:12px"><h3>近 90 日觸發的訊號</h3>
    ${x.signals.length ? `<div class="table-wrap"><table><thead><tr><th>日期</th><th>訊號</th><th>研究結果</th><th>強度（ATR）</th></tr></thead><tbody>
      ${x.signals.map((g, i) => `<tr class="${i >= 12 ? "extra" : ""}" ${i >= 12 ? "hidden" : ""}><td>${esc(g.date)}</td><td style="text-align:left;white-space:normal">${esc(g.label)}</td>
        <td>${sigTag(g.id)}</td><td>${g.strength == null ? "—" : fmt(g.strength)}</td></tr>`).join("")}
    </tbody></table></div>
    ${x.signals.length > 12 ? `<button class="back" id="moresig">顯示全部 ${x.signals.length} 筆 ▾</button>` : ""}` : `<p class="muted">近 90 日沒有訊號</p>`}
    <p class="small muted">「核心」：跌破 20 日線後站不回、5 日線下穿 20 日線、20 日線下彎，研究中兩個市場、兩段期間都提高後續大回檔機率。「無預警力」：高檔跳空、假突破，研究中和隨機差不多。「參考」：單純跌破短均線、連續收低，訊號較雜。</p></div>` : ""}`;
  const ms = $("#moresig");
  if (ms) ms.addEventListener("click", () => { document.querySelectorAll("#indexdetail tr.extra").forEach((r) => (r.hidden = false)); ms.remove(); });
  const draw = (n) => {
    if (detailChart) { try { detailChart.chart.remove(); } catch {} state.charts = state.charts.filter((c) => c !== detailChart.chart); }
    detailChart = drawChart($("#dchart"), x.chart_long || x.chart, { volume: hasVol, bars: n });
  };
  draw(130);
  document.querySelectorAll(".ranges button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".ranges button").forEach((o) => o.classList.toggle("on", o === b));
    draw(+b.dataset.n);
  }));
}
$("#back").addEventListener("click", () => {
  history.replaceState(null, "", location.pathname);
  showTab("market");
});

/* ---------------- 網址路由：#index/TAIEX 指數詳細頁；#2330 個股 ---------------- */
function route() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (h.startsWith("index/")) renderIndexDetail(h.slice(6));
  else if (h) openStock(h);
  else showTab("market");
}
window.addEventListener("hashchange", route);

/* ---------------- 搜尋 ---------------- */
const q = $("#q"), sug = $("#suggest");
let selIdx = -1, matches = [];
q.addEventListener("input", () => {
  const s = q.value.trim().toUpperCase();
  if (!s || !state.index) { sug.hidden = true; return; }
  matches = state.index.filter(([c, n]) => c.startsWith(s) || n.toUpperCase().includes(s)).slice(0, 20);
  selIdx = -1;
  sug.innerHTML = matches.map(([c, n, mk, ind], i) => `<li data-i="${i}"><span><b>${esc(c)}</b> ${esc(n)}</span><span class="muted small">${mk === "TPEx" ? "上櫃" : "上市"} ${esc(ind)}</span></li>`).join("");
  sug.hidden = !matches.length;
});
q.addEventListener("keydown", (e) => {
  if (sug.hidden) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    selIdx = (selIdx + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length;
    sug.querySelectorAll("li").forEach((li, i) => li.classList.toggle("sel", i === selIdx));
  } else if (e.key === "Enter") {
    const m = matches[selIdx >= 0 ? selIdx : 0];
    if (m) openStock(m[0]);
  }
});
sug.addEventListener("click", (e) => { const li = e.target.closest("li"); if (li) openStock(matches[+li.dataset.i][0]); });
document.addEventListener("click", (e) => { if (!e.target.closest(".search")) sug.hidden = true; });

async function openStock(code) {
  sug.hidden = true; q.value = code; showTab("stock");
  history.replaceState(null, "", `#${code}`);
  const key = code.slice(0, 2);
  $("#stock").innerHTML = `<p class="muted">載入 ${esc(code)}…</p>`;
  try {
    state.shards[key] ||= await getJSON(`data/stocks/${key}.json`);
    const s = state.shards[key][code];
    if (!s) throw new Error("查無資料");
    renderStock(s);
  } catch (e) { $("#stock").innerHTML = `<p class="warnbox">無法載入 ${esc(code)}：${esc(e.message)}</p>`; }
}

/* ---------------- 個股 ---------------- */
function renderStock(s) {
  state.charts = state.charts.filter((c) => { try { return c.options() && true; } catch { return false; } });
  const sizeTxt = s.mcap_e != null ? `市值約 ${fmt(s.mcap_e, 0)} 億（第 ${s.mcap_rank} 名・${s.size}）` : s.capital_e != null ? `股本 ${fmt(s.capital_e, 1)} 億` : "市值 —";
  const it = s.inst;
  const instTxt = it ? `<div class="small muted">近 20 日法人：投信買超 ${it.trust_days20} 天${it.trust_streak ? `（連買 ${it.trust_streak} 天）` : ""}、累計 <span class="${cls(it.trust_amt20_e)}">${amt(it.trust_amt20_e)}</span>${it.trust_pct_cap20 != null ? `（占股本 ${pct(it.trust_pct_cap20, 2).replace("+", "")}）` : ""}・外資累計 <span class="${cls(it.foreign_amt20_e)}">${amt(it.foreign_amt20_e)}</span></div>` : "";
  $("#stock").innerHTML = `
  <div class="card">
    <div class="row"><h3>${esc(s.symbol)} ${esc(s.name)}</h3>
      <span class="small muted">${s.market === "TPEx" ? "上櫃" : "上市"}・${esc(s.industry || "—")}・${esc(s.date)}</span></div>
    <div class="row"><span class="price">${fmt(s.close)}</span><span class="num ${cls(s.chg1)}">${pct(s.chg1, 2)}</span></div>
    <div class="small muted num">5 日 <span class="${cls(s.chg5)}">${pct(s.chg5)}</span>・20 日 <span class="${cls(s.chg20)}">${pct(s.chg20)}</span>・60 日 <span class="${cls(s.chg60)}">${pct(s.chg60)}</span>・距一年高 ${pct(s.dd252)}</div>
    <div class="small muted">${sizeTxt}・20 日均成交 ${s.turnover20_e != null ? fmt(s.turnover20_e, 2) + " 億" : "—"}・ATR ${fmt(s.atr)}</div>
    ${instTxt}
    ${trendBlock(s.trend, "stk")}${weakLine(s.weakness)}${sarLine(s.sar)}
    <div class="chart big" id="schart"></div>
    <div class="small muted legend"><span style="color:#c08a1e">━ 10 日線</span>　<span style="color:#8a5cf6">━ 20 日線</span>　<span style="color:#2b8fd6">━ 季線</span>　<span style="color:${SAR_UP}">• SAR 多</span>　<span style="color:${SAR_DOWN}">• SAR 空</span></div>
  </div>
  <div class="two" style="margin-top:12px">
    <div class="card"><h3>策略檢查（主流動能波段）</h3>
      <ul class="checks">${s.checks.map((c) => `<li class="${c.ok === null ? "na" : c.ok ? "ok" : "no"}"><span class="stage">${esc(c.stage)}</span><span>${esc(c.text)}</span></li>`).join("")}</ul>
      <p class="small muted">大戶籌碼、大單、財務狀況尚未納入。規則尚未經過回測驗證。</p>
    </div>
    <div class="card"><h3>停損停利試算</h3>
      <div class="calc">
        <label>買進價<input id="entry" type="number" inputmode="decimal" step="0.01" placeholder="${fmt(s.close)}"></label>
        <label>交易資金（元）<input id="capital" type="number" inputmode="numeric" step="10000" placeholder="1000000"></label>
        <label>單筆風險（%）<input id="risk" type="number" inputmode="decimal" step="0.1" value="1"></label>
        <label>單檔上限（%）<input id="cap" type="number" inputmode="decimal" step="1" value="10"></label>
      </div>
      <div id="calcout"></div>
    </div>
  </div>
  <div class="card" style="margin-top:12px"><h3>目前價格以下的防守位置</h3>
    <div class="table-wrap"><table><thead><tr><th>位置</th><th>價格</th><th>距收盤</th></tr></thead>
    <tbody>${s.supports.filter((x) => x.price < s.close * 1.0001).slice(0, 10).map((x) =>
      `<tr><td>${esc(x.note)}</td><td>${fmt(x.price)}</td><td class="down">${pct(x.price / s.close - 1)}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">無</td></tr>`}</tbody></table></div>
  </div>`;
  const drawn = drawChart($("#schart"), s.chart, { volume: true });
  const recalc = () => { $("#calcout").innerHTML = calcStops(s, drawn); };
  ["entry", "capital", "risk", "cap"].forEach((id) => {
    const el = $(`#${id}`);
    try { const v = localStorage.getItem(`twtm.${id}.${id === "entry" ? s.symbol : "all"}`); if (v) el.value = v; } catch {}
    el.addEventListener("input", () => {
      try { localStorage.setItem(`twtm.${id}.${id === "entry" ? s.symbol : "all"}`, el.value); } catch {}
      recalc();
    });
  });
  recalc();
}

/* 台股升降單位 */
function tick(p) { return p < 10 ? 0.01 : p < 50 ? 0.05 : p < 100 ? 0.1 : p < 500 ? 0.5 : p < 1000 ? 1 : 5; }
const floorTick = (p) => { const t = tick(p); return Math.floor(p / t + 1e-9) * t; };
const ceilTick = (p) => { const t = tick(p); return Math.ceil(p / t - 1e-9) * t; };

/* 依策略第五階段：原始停損 → 缺口／均線移動停損；停利以 R 倍數與等幅測量作參考 */
function calcStops(s, drawn) {
  const entry = parseFloat($("#entry").value) || s.close;
  const capital = parseFloat($("#capital").value) || 0;
  const riskPct = (parseFloat($("#risk").value) || 1) / 100;
  const capPct = Math.min((parseFloat($("#cap").value) || 10) / 100, 1);
  const atr = s.atr || s.close * 0.03;
  const buf = 0.3 * atr;
  const notes = [];

  // 1. 原始停損：買進價下方最近的結構支撐（缺口、突破位、轉折低點、20／60 日線），在 3 ATR 以內
  const below = s.supports.filter((x) => x.price < entry * 0.995 && x.price >= entry - 3 * atr && x.kind !== "ma10");
  let initial, basis;
  if (below.length) {
    const sup = below[0];
    initial = floorTick(sup.price - buf);
    basis = `${sup.note} ${fmt(sup.price)} 再扣 0.3 ATR`;
  } else {
    initial = floorTick(entry - 2 * atr);
    basis = "3 ATR 內沒有結構支撐，採用 2 ATR";
    notes.push("結構支撐離買進價過遠，停損較寬，建議降低部位。");
  }
  const risk = entry - initial;
  if (risk / entry > 0.1) notes.push(`停損距離 ${pct(risk / entry)}，超過 10%，風險偏高。`);

  // 2. 移動停損：股價已高於買進價時，取未回補缺口／上揚的 20 日線；
  //    10 日線只在「上揚、連 2 日收在其上、已獲利 1R 以上」時才使用（避免機械式上移）
  let trail = initial, trailBasis = "尚未獲利，維持原始停損";
  if (s.close > entry) {
    const cands = [];
    s.supports.filter((x) => x.kind === "gap" && x.price < s.close && x.price > initial).forEach((x) => cands.push([x.price - buf, `${x.note}`]));
    if (s.ma20_rising && s.ma.ma20 < s.close) cands.push([s.ma.ma20 - buf, "上揚的 20 日線"]);
    if (s.ma10_rising && s.last2_above_ma10 && s.close - entry >= risk && s.ma.ma10 < s.close) cands.push([s.ma.ma10 - buf, "上揚的 10 日線（已獲利 1R 以上）"]);
    const best = cands.filter(([p]) => p > initial).sort((a, b) => b[0] - a[0])[0];
    if (best) { trail = floorTick(best[0]); trailBasis = `${best[1]} 再扣 0.3 ATR`; }
    else trailBasis = "尚無更高的有效防守位置";
  }
  const broken = s.close < trail;

  // 3. 停利參考
  const t2 = ceilTick(entry + 2 * risk), t3 = ceilTick(entry + 3 * risk);
  const bo = (s.patterns || []).find((p) => p.type === "A" && p.range_low);
  const mm = bo ? ceilTick(bo.level + (bo.level - bo.range_low)) : null;

  // 4. 部位試算
  let size = "";
  if (capital > 0 && risk > 0) {
    const sharesByRisk = capital * riskPct / risk;
    const sharesByCap = capital * capPct / entry;
    const capped = sharesByCap < sharesByRisk;
    const shares = Math.floor(Math.min(sharesByRisk, sharesByCap));
    const amt = shares * entry;
    const loss = shares * risk;
    const lots = Math.floor(shares / 1000);
    const qty = lots >= 1 ? `${lots.toLocaleString()} 張` + (shares % 1000 >= 100 ? `＋${shares % 1000} 股` : "") : `${shares.toLocaleString()} 股（零股）`;
    size = `<div><div class="k">建議部位（風險 ${pct(riskPct, 1).replace("+", "")}・單檔上限 ${pct(capPct, 0).replace("+", "")}）</div><div class="v">${qty}</div>
      <div class="d">約 ${fmt(amt, 0)} 元（占資金 ${pct(amt / capital, 1).replace("+", "")}）；停損時虧損約 ${fmt(loss, 0)} 元（未計手續費與跳空）${capped ? "。<b>受單檔上限限制</b>：依風險可買更多，但單檔不超過上限" : ""}</div></div>`;
  }

  // 把停損畫在圖上
  if (drawn) {
    (drawn.lines || []).forEach((l) => drawn.candles.removePriceLine(l));
    drawn.lines = [
      drawn.candles.createPriceLine({ price: entry, color: css("--accent"), lineWidth: 1, lineStyle: 2, title: "買進" }),
      drawn.candles.createPriceLine({ price: trail, color: css("--down"), lineWidth: 1, lineStyle: 0, title: "停損" }),
      drawn.candles.createPriceLine({ price: t2, color: css("--up"), lineWidth: 1, lineStyle: 2, title: "2R" }),
    ];
  }

  return `<div class="out">
      <div><div class="k">原始停損</div><div class="v down">${fmt(initial)}</div><div class="d">${esc(basis)}（${pct(initial / entry - 1)}）</div></div>
      <div><div class="k">目前移動停損</div><div class="v down">${fmt(trail)}</div><div class="d">${esc(trailBasis)}</div></div>
      <div><div class="k">停利參考 2R ／ 3R</div><div class="v up">${fmt(t2)} ／ ${fmt(t3)}</div><div class="d">每 1R ＝ ${fmt(risk)}（${pct(risk / entry)}）</div></div>
      ${mm ? `<div><div class="k">等幅測量目標</div><div class="v up">${fmt(mm)}</div><div class="d">突破位 ${fmt(bo.level)} ＋ 整理區高度</div></div>` : ""}
      ${s.sar ? `<div><div class="k">SAR 停損參考</div><div class="v" style="color:${s.sar.up ? SAR_UP : SAR_DOWN}">${fmt(s.sar.next)}</div><div class="d">${s.sar.up ? "多頭：盤中跌破即翻空" : "目前為空頭（SAR 在股價上方），不建議進場"}；僅供參考，尚未回測</div></div>` : ""}
      ${size}
    </div>
    ${broken ? `<div class="warnbox">收盤 ${fmt(s.close)} 已跌破移動停損 ${fmt(trail)}：依規則應評估出場。</div>` : ""}
    ${notes.map((n) => `<div class="warnbox">${esc(n)}</div>`).join("")}
    <p class="small muted" style="margin-top:10px">出場優先順序：</p>
    <ol class="exit">
      <li>原始停損：收盤跌破，代表進場理由失效</li>
      <li>缺口防守：關鍵突破缺口以收盤價失守，重新評估</li>
      <li>均線防守：趨勢均線失守，視情況減碼或出場</li>
      <li>族群退潮：所屬產業轉弱（見產業強弱），即使個股未跌破也要留意</li>
    </ol>
    <p class="small muted">停利以移動停損為主，2R／3R 與等幅測量只是參考。以收盤價判斷，不因盤中觸及就出場。</p>`;
}

/* ---------------- 啟動 ---------------- */
(async () => {
  try {
    state.market = await getJSON("data/market.json");
    renderMarket(state.market);
  } catch (e) { $("#env").innerHTML = `<p class="warnbox">無法載入市場資料：${esc(e.message)}</p>`; }
  try { state.index = await getJSON("data/stocks/index.json"); } catch {}
  if (location.hash) route();
})();
