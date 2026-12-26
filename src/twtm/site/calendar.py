"""財經行事曆（對外公開頁）。

資料：web/calendar/events.json（人工維護，只收官方來源的日期）。
輸出：<out>/calendar/index.html（本月）與 <out>/calendar/YYYY-MM/index.html（每月一頁，利於搜尋），
以及根目錄 robots.txt、sitemap.xml。

公開頁只引用 /calendar/ 底下的檔案（calendar.css、calendar.js），不讀 /data/ 或私人頁面的任何資源；
Cloudflare Access 只需對 /calendar/*、/robots.txt、/sitemap.xml 設定 Bypass。

時間：事件存原始時區（timeLocal＋timeZone），建置時用 zoneinfo 換算成台北時間（夏令時間由 tz 資料庫處理），
月曆依「台北日期」擺放（例如美東 14:00 的 FOMC 會落在台北隔天 03:00）。
"""

from __future__ import annotations

import html
import json
import os
import shutil
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .public import site_nav, write_robots_sitemap

WEB_CAL = Path(__file__).resolve().parents[3] / "web" / "calendar"
TPE = ZoneInfo("Asia/Taipei")
SITE_NAME = "台股一週大事"
DISCLAIMER = "本頁日期整理自各官方機構公告，僅供參考，實際以官方公布為準。本站不提供任何投資建議。"
DEFAULT_SITE_URL = "https://tw-trend-monitor.pages.dev"
# Google Search Console 擁有權驗證碼（公開資訊，不是密鑰）；移除後驗證會失效
GOOGLE_SITE_VERIFICATION = "qJtW7rI0q537tzqqCrM4AReYxaGUYZ6omobn7GS3-6I"

# 類別：顯示名稱、地區（篩選用）
CATEGORIES = {
    "us-fed": ("美國央行", "us"),
    "us-data": ("美國數據", "us"),
    "intl-cb": ("其他央行", "intl"),
    "tw-cbc": ("台灣央行", "tw"),
    "tw-data": ("台灣數據", "tw"),
    "tw-futures": ("台指期結算", "tw"),
    "tw-holiday": ("台股開休市", "tw"),
    "tw-rule": ("台股制度", "tw"),
    "tw-company": ("台積電法說會", "tw"),
}
REGIONS = {"us": "美國", "intl": "國際", "tw": "台灣"}
IMPORTANCE = ("high", "medium", "low")
STATUS = ("confirmed", "tentative")
TZ_NAMES = {"America/New_York": "美東", "Asia/Taipei": "台北", "Europe/Berlin": "歐洲中部", "Asia/Tokyo": "東京", "America/Los_Angeles": "美西"}
WEEKDAYS = "一二三四五六日"
REQUIRED = ("id", "date", "category", "title", "shortLabel", "description", "importance", "sourceName",
            "sourceUrl", "status")


class EventError(ValueError):
    pass


@dataclass(frozen=True)
class Event:
    raw: dict
    tpe_date: date            # 台北日期（月曆擺放位置）
    tpe_time: str | None      # 台北時間 HH:MM；沒有時間的事件為 None
    orig_date: date
    orig_time: str | None
    tz: str

    @property
    def id(self) -> str:
        return self.raw["id"]

    @property
    def category(self) -> str:
        return self.raw["category"]

    @property
    def region(self) -> str:
        return CATEGORIES[self.category][1]


def to_taipei(d: date, time_local: str | None, tz: str) -> tuple[date, str | None]:
    if not time_local:
        return d, None
    h, m = (int(x) for x in time_local.split(":"))
    local = datetime(d.year, d.month, d.day, h, m, tzinfo=ZoneInfo(tz))
    t = local.astimezone(TPE)
    return t.date(), t.strftime("%H:%M")


def load_events(path: Path | None = None) -> tuple[str, list[Event]]:
    data = json.loads((path or WEB_CAL / "events.json").read_text(encoding="utf-8"))
    out, seen = [], set()
    for e in data["events"]:
        if missing := [k for k in REQUIRED if not e.get(k)]:
            raise EventError(f"{e.get('id', '?')} 缺欄位 {missing}")
        if e["id"] in seen:
            raise EventError(f"重複的 id：{e['id']}")
        seen.add(e["id"])
        if e["category"] not in CATEGORIES:
            raise EventError(f"{e['id']} 類別不明：{e['category']}")
        if e["importance"] not in IMPORTANCE or e["status"] not in STATUS:
            raise EventError(f"{e['id']} importance／status 不正確")
        if not e["sourceUrl"].startswith("https://"):
            raise EventError(f"{e['id']} 來源網址必須是 https")
        tz = e.get("timeZone") or "Asia/Taipei"
        d = date.fromisoformat(e["date"])
        td, tt = to_taipei(d, e.get("timeLocal"), tz)
        out.append(Event(e, td, tt, d, e.get("timeLocal"), tz))
    out.sort(key=lambda x: (x.tpe_date, x.tpe_time or "", IMPORTANCE.index(x.raw["importance"]), x.id))
    return data.get("updated", ""), out


# ---------------- HTML ----------------

def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _md(d: date) -> str:
    return f"{d.month}/{d.day}（{WEEKDAYS[d.weekday()]}）"


def when_text(ev: Event) -> str:
    """tooltip 的時間行：台北時間＋原始時區時間。"""
    if not ev.tpe_time:
        return f"{_md(ev.tpe_date)}，全日"
    if ev.tz == "Asia/Taipei":
        return f"台北 {_md(ev.tpe_date)} {ev.tpe_time}"
    name = TZ_NAMES.get(ev.tz, ev.tz)
    return f"台北 {_md(ev.tpe_date)} {ev.tpe_time}（{name} {_md(ev.orig_date)} {ev.orig_time}）"


def _detail(ev: Event) -> str:
    r = ev.raw
    tent = '<p class="tent">預計日期，以官方公告為準</p>' if r["status"] == "tentative" else ""
    return (f'<strong class="t-title">{_e(r["title"])}</strong>'
            f'<span class="t-when">{_e(when_text(ev))}</span>'
            f'<span class="t-desc">{_e(r["description"])}</span>{tent}'
            f'<a class="t-src" href="{_e(r["sourceUrl"])}" target="_blank" rel="noopener">資料來源：{_e(r["sourceName"])}</a>')


def _chip(ev: Event, uid: str) -> str:
    r = ev.raw
    cls = f'chip c-{ev.category} imp-{r["importance"]}' + (" tentative" if r["status"] == "tentative" else "")
    time = f'<span class="ct">{ev.tpe_time}</span>' if ev.tpe_time else ""
    return (f'<li class="ev" data-cat="{ev.category}" data-region="{ev.region}">'
            f'<button type="button" class="{cls}" aria-describedby="{uid}" aria-expanded="false">'
            f'{time}{_e(r["shortLabel"])}</button>'
            f'<div class="tip" role="tooltip" id="{uid}">{_detail(ev)}</div></li>')


def month_grid(y: int, m: int, events: list[Event], today: date) -> str:
    first = date(y, m, 1)
    start = first - timedelta(days=(first.weekday() + 1) % 7)   # 週日起始
    by_day: dict[date, list[Event]] = {}
    for ev in events:
        by_day.setdefault(ev.tpe_date, []).append(ev)
    rows, d = [], start
    while True:
        cells = []
        for _ in range(7):
            cls = ["day"]
            if d.month != m:
                cls.append("other")
            if d.weekday() >= 5:
                cls.append("wkend")
            if d == today:
                cls.append("today")
            evs = by_day.get(d, []) if d.month == m else []
            chips = "".join(_chip(ev, f"tip-{ev.id}") for ev in evs)
            label = f"{d.month} 月 {d.day} 日" + ("（今天）" if d == today else "")
            cells.append(f'<td class="{" ".join(cls)}"><span class="dnum" aria-label="{label}">{d.day}</span>'
                         + (f'<ul class="chips">{chips}</ul>' if chips else "") + "</td>")
            d += timedelta(days=1)
        rows.append("<tr>" + "".join(cells) + "</tr>")
        if d.month != m and d > first:
            break
    head = "".join(f'<th scope="col"{" class=wkend" if w in "六日" else ""}>{w}</th>' for w in "日一二三四五六")
    return (f'<table class="cal" aria-label="{y} 年 {m} 月月曆"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def agenda(events: list[Event], today: date) -> str:
    """手機版：依日期排列的清單，詳細資訊直接展開。"""
    if not events:
        return '<p class="empty">這個月份的事件尚未整理。</p>'
    by_day: dict[date, list[Event]] = {}
    for ev in events:
        by_day.setdefault(ev.tpe_date, []).append(ev)
    out = []
    for d, evs in by_day.items():
        items = "".join(
            f'<li class="ev" data-cat="{ev.category}" data-region="{ev.region}">'
            f'<span class="dot c-{ev.category}" aria-hidden="true"></span><div>{_detail(ev)}</div></li>' for ev in evs)
        out.append(f'<li class="aday{" today" if d == today else ""}"><h3>{_md(d)}{"・今天" if d == today else ""}</h3>'
                   f'<ul>{items}</ul></li>')
    return f'<ol class="agenda">{"".join(out)}</ol>'


def _jsonld(events: list[Event], page_url: str) -> str:
    items = []
    for ev in events:
        r = ev.raw
        start = (datetime.combine(ev.tpe_date, datetime.strptime(ev.tpe_time, "%H:%M").time(), TPE).isoformat()
                 if ev.tpe_time else ev.tpe_date.isoformat())
        items.append({
            "@type": "Event", "name": r["title"], "startDate": start, "description": r["description"],
            "eventStatus": "https://schema.org/EventScheduled",
            "eventAttendanceMode": "https://schema.org/OnlineEventAttendanceMode",
            "location": {"@type": "VirtualLocation", "url": r["sourceUrl"]},
            "organizer": {"@type": "Organization", "name": r["sourceName"], "url": r["sourceUrl"]},
        })
    doc = {"@context": "https://schema.org", "@type": "ItemList", "url": page_url,
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "item": it} for i, it in enumerate(items)]}
    return json.dumps(doc, ensure_ascii=False).replace("</", "<\\/")


def _short_labels(events: list[Event]) -> str:
    """網頁標題用：這段期間有哪些代表性事件。"""
    names = (("us-fed", "FOMC"), ("us-data", "美國 CPI"), ("tw-cbc", "台灣央行"), ("tw-company", "台積電法說會"),
             ("tw-futures", "台指期結算"), ("intl-cb", "歐日央行"), ("tw-holiday", "台股休市"))
    cats = {ev.category for ev in events}
    cpi = any("CPI" in ev.raw["shortLabel"] and ev.category == "us-data" for ev in events)
    seen = [n for c, n in names if c in cats and (c != "us-data" or cpi)]
    return "、".join(seen[:4]) or "重要財經事件"


def _filters() -> str:
    return ('<div class="filters" role="group" aria-label="篩選">'
            + '<button type="button" class="f on" data-region="all" aria-pressed="true">全部</button>'
            + "".join(f'<button type="button" class="f" data-region="{k}" aria-pressed="false">{v}</button>'
                      for k, v in REGIONS.items())
            + '<span class="sep" aria-hidden="true"></span>'
            + "".join(f'<button type="button" class="f cat" data-cat="{k}" aria-pressed="true">'
                      f'<span class="dot c-{k}" aria-hidden="true"></span>{v}</button>'
                      for k, (v, _) in CATEGORIES.items())
            + "</div>")


def _views(current: str) -> str:
    """週／月切換。"""
    items = (("week", "/", "週"), ("month", "/calendar/", "月"))
    return ('<div class="views" role="group" aria-label="顯示方式">'
            + "".join(f'<a href="{h}" data-view="{k}"{" aria-current=page" if k == current else ""}>{n}</a>'
                      for k, h, n in items)
            + "</div>")


def _sources_html(events: list[Event]) -> str:
    sources = sorted({(ev.raw["sourceName"], ev.raw["sourceUrl"]) for ev in events})
    return "".join(f'<li><a href="{_e(u)}" target="_blank" rel="noopener">{_e(n)}</a></li>' for n, u in sources)


def _head(title: str, desc: str, url: str, ld: str) -> str:
    return f"""<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<meta name="description" content="{_e(desc)}">
<meta name="robots" content="index, follow">
<meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}">
<link rel="canonical" href="{_e(url)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{_e(title)}">
<meta property="og:description" content="{_e(desc)}">
<meta property="og:url" content="{_e(url)}">
<meta property="og:site_name" content="{_e(SITE_NAME)}">
<meta name="theme-color" content="#f6f7f9" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#14171c" media="(prefers-color-scheme: dark)">
<link rel="stylesheet" href="/calendar/calendar.css">
<script type="application/ld+json">{ld}</script>"""


def _footer(events: list[Event], updated: str) -> str:
    return f"""<footer>
  <h2>資料來源</h2>
  <ul class="sources">{_sources_html(events) or "<li>—</li>"}</ul>
  <p class="disc">{_e(DISCLAIMER)}</p>
  <p class="upd">資料整理日期：{_e(updated)}</p>
</footer>"""


# ---------------- 週檢視（首頁） ----------------

def week_start(d: date) -> date:
    """週一起始。"""
    return d - timedelta(days=d.weekday())


def event_record(ev: Event) -> dict:
    """首頁週檢視用的精簡事件（已換算台北時間），瀏覽器依此重新排出任一週。"""
    r = ev.raw
    return {"id": ev.id, "d": ev.tpe_date.isoformat(), "t": ev.tpe_time, "cat": ev.category, "region": ev.region,
            "label": r["shortLabel"], "title": r["title"], "when": when_text(ev), "desc": r["description"],
            "imp": r["importance"], "tent": r["status"] == "tentative", "src": r["sourceName"], "url": r["sourceUrl"]}


def _week_item(ev: Event) -> str:
    r = ev.raw
    time = ev.tpe_time or "全日"
    cls = f"wev imp-{r['importance']}" + (" tentative" if r["status"] == "tentative" else "")
    tent = '<span class="tent">預計日期，以官方公告為準</span>' if r["status"] == "tentative" else ""
    return (f'<li class="ev {cls}" data-cat="{ev.category}" data-region="{ev.region}">'
            f'<span class="wt">{_e(time)}</span><span class="dot c-{ev.category}" aria-hidden="true"></span>'
            f'<div class="wbody"><strong>{_e(r["title"])}</strong>'
            f'<span class="t-when">{_e(when_text(ev))}</span><span class="t-desc">{_e(r["description"])}</span>{tent}'
            f'<a class="t-src" href="{_e(r["sourceUrl"])}" target="_blank" rel="noopener">資料來源：{_e(r["sourceName"])}</a>'
            f'</div></li>')


def week_html(mon: date, events: list[Event], today: date) -> str:
    by_day: dict[date, list[Event]] = {}
    for ev in events:
        by_day.setdefault(ev.tpe_date, []).append(ev)
    days = []
    for i in range(7):
        d = mon + timedelta(days=i)
        evs = by_day.get(d, [])
        body = (f'<ul>{"".join(_week_item(ev) for ev in evs)}</ul>' if evs
                else '<p class="none">無重大事件</p>')
        cls = "wday" + (" today" if d == today else "") + (" wkend" if d.weekday() >= 5 else "")
        days.append(f'<li class="{cls}" data-date="{d.isoformat()}"><h3>{_md(d)}{"・今天" if d == today else ""}</h3>{body}</li>')
    return f'<ol class="week">{"".join(days)}</ol>'


def week_heading(mon: date, today: date) -> str:
    sun = mon + timedelta(days=6)
    rng = f"{mon.month}/{mon.day}–{sun.month}/{sun.day}"
    if mon == week_start(today):
        return f"本週大事（{rng}）"
    if mon == week_start(today) + timedelta(days=7):
        return f"下週大事（{rng}）"
    if mon == week_start(today) - timedelta(days=7):
        return f"上週大事（{rng}）"
    return f"{mon.year} 年 {rng} 大事"


def render_week(mon: date, events: list[Event], *, today: date, updated: str, site_url: str) -> str:
    url = site_url.rstrip("/") + "/"
    week_events = [ev for ev in events if mon <= ev.tpe_date <= mon + timedelta(days=6)]
    title = f"{SITE_NAME}｜本週 {_short_labels(week_events)}｜台北時間"
    desc = ("每週整理影響台股的重要財經事件：FOMC 利率決策、美國 CPI、非農、PCE、GDP、歐洲與日本央行、"
            "台灣央行理監事會、台灣 CPI 與出口、台指期結算日、台股休市日、台積電法說會。時間皆換算為台北時間，附官方來源。")
    first = events[0].tpe_date.isoformat() if events else ""
    last = events[-1].tpe_date.isoformat() if events else ""
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
{_head(title, desc, url, _jsonld(week_events, url))}
<script>/* 上次選了「月」就直接開月曆（記在瀏覽器） */try{{if(localStorage.getItem("cal.view")==="month")location.replace("/calendar/")}}catch(e){{}}</script>
</head>
<body data-view="week" data-week="{mon.isoformat()}" data-first="{first}" data-last="{last}">
<header class="top">
  <a class="brand" href="/">{_e(SITE_NAME)}</a>
  {site_nav("/")}
  <div class="headrow"><h1 id="wtitle">{_e(week_heading(mon, today))}</h1>{_views("week")}</div>
  <p class="sub">影響台股與國際股市的重要日期。所有時間皆為<strong>台北時間（UTC+8）</strong>，附原始時區時間與官方來源。</p>
  <nav class="months" aria-label="切換週次">
    <button type="button" class="nav" data-step="-1">‹ 上一週</button>
    <button type="button" class="nav" data-step="0">本週</button>
    <button type="button" class="nav" data-step="1">下一週 ›</button>
  </nav>
  {_filters()}
</header>
<main>
  <section id="weekbox" aria-live="polite">{week_html(mon, events, today)}</section>
  <p class="note">標示「預計日期」的事件依官方規則推算，以官方公告為準。完整月份請切換到「月」。</p>
</main>
{_footer(events, updated)}
<script src="/calendar/calendar.js" defer></script>
</body>
</html>
"""


def render_month(y: int, m: int, events: list[Event], *, today: date, months: list[str], updated: str,
                 site_url: str, is_index: bool, nav_html: str = "") -> str:
    key = f"{y}-{m:02d}"
    month_events = [ev for ev in events if (ev.tpe_date.year, ev.tpe_date.month) == (y, m)]
    path = "/calendar/" if is_index else f"/calendar/{key}/"
    url = site_url.rstrip("/") + path
    title = f"{y} 年 {m} 月財經行事曆｜{_short_labels(month_events)}｜台北時間"
    desc = (f"{y} 年 {m} 月影響台股與國際股市的重要日期：FOMC 利率決策、美國 CPI、非農、PCE、GDP、"
            "歐洲與日本央行、台灣央行理監事會、台灣 CPI 與出口、台指期結算日、台股休市日、台積電法說會。"
            "時間皆換算為台北時間，附官方來源。")
    i = months.index(key) if key in months else -1
    prev_k = months[i - 1] if i > 0 else None
    next_k = months[i + 1] if 0 <= i < len(months) - 1 else None
    cur_k = f"{today.year}-{today.month:02d}"
    nav = "".join([
        f'<a class="nav" href="/calendar/{prev_k}/" rel="prev">‹ {int(prev_k[5:])} 月</a>' if prev_k else "<span></span>",
        f'<a class="nav cur" href="/calendar/">本月</a>' if key != cur_k else '<span class="nav here">本月</span>',
        f'<a class="nav" href="/calendar/{next_k}/" rel="next">{int(next_k[5:])} 月 ›</a>' if next_k else "<span></span>",
    ])
    filters = _filters()
    has_tent = any(ev.raw["status"] == "tentative" for ev in month_events)
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
{_head(title, desc, url, _jsonld(month_events, url))}
</head>
<body data-month="{key}" data-months="{_e(",".join(months))}"{' data-index="1"' if is_index else ""}>
<header class="top">
  <a class="brand" href="/">{_e(SITE_NAME)}</a>
  {nav_html}
  <div class="headrow"><h1>{y} 年 {m} 月財經行事曆</h1>{_views("month")}</div>
  <p class="sub">影響台股與國際股市的重要日期。所有時間皆為<strong>台北時間（UTC+8）</strong>，詳細資訊中附原始時區時間與官方來源。</p>
  <nav class="months" aria-label="切換月份">{nav}</nav>
  {filters}
</header>
<main>
  <section class="grid-view" aria-label="月曆">{month_grid(y, m, month_events, today)}</section>
  <section class="list-view" aria-label="事件清單">{agenda(month_events, today)}</section>
  {'<p class="note">虛線框的事件為預計日期（依官方規則推算），以官方公告為準。</p>' if has_tent else ""}
</main>
{_footer(month_events, updated)}
<script src="/calendar/calendar.js" defer></script>
</body>
</html>
"""


def site_url() -> str:
    return os.environ.get("TWTM_SITE_URL", DEFAULT_SITE_URL).rstrip("/")


def build(out: Path, today: date | None = None, base_url: str | None = None) -> dict:
    """產生公開行事曆；回傳產生的月份。out 是網站根目錄（site/）。"""
    out = Path(out)
    today = today or datetime.now(TPE).date()
    base = (base_url or site_url()).rstrip("/")
    updated, events = load_events()
    cal = out / "calendar"
    cal.mkdir(parents=True, exist_ok=True)
    for name in ("calendar.css", "calendar.js", "events.json"):
        shutil.copyfile(WEB_CAL / name, cal / name)
    cur = (today.year, today.month)
    nxt = (today.year + (today.month == 12), today.month % 12 + 1)
    keys = {(ev.tpe_date.year, ev.tpe_date.month) for ev in events} | {cur, nxt}
    months = [f"{y}-{m:02d}" for y, m in sorted(keys)]
    nav_html = site_nav("/")
    for y, m in sorted(keys):
        page = render_month(y, m, events, today=today, months=months, updated=updated, site_url=base,
                            is_index=False, nav_html=nav_html)
        (cal / f"{y}-{m:02d}").mkdir(exist_ok=True)
        (cal / f"{y}-{m:02d}" / "index.html").write_text(page, encoding="utf-8")
    (cal / "index.html").write_text(
        render_month(*cur, events, today=today, months=months, updated=updated, site_url=base, is_index=True,
                     nav_html=nav_html),
        encoding="utf-8")
    mon = week_start(today)
    (cal / "week.json").write_text(
        json.dumps({"updated": updated, "events": [event_record(ev) for ev in events]}, ensure_ascii=False,
                   separators=(",", ":")), encoding="utf-8")
    (out / "index.html").write_text(render_week(mon, events, today=today, updated=updated, site_url=base),
                                    encoding="utf-8")
    write_robots_sitemap(out, base, today.isoformat())
    return {"months": months, "events": len(events)}
