import json
import re
from datetime import date

import pytest

from twtm.site import calendar as cal


def _events():
    return {ev.id: ev for ev in cal.load_events()[1]}


def test_events_file_is_valid():
    updated, events = cal.load_events()
    assert updated and len(events) > 50
    for ev in events:
        assert ev.raw["sourceUrl"].startswith("https://")
        assert ev.category in cal.CATEGORIES


@pytest.mark.parametrize("d,t,expect", [
    (date(2027, 3, 10), "08:30", (date(2027, 3, 10), "21:30")),   # 美東標準時間（夏令 3/14 開始）
    (date(2027, 4, 13), "08:30", (date(2027, 4, 13), "20:30")),   # 夏令時間
    (date(2027, 11, 5), "08:30", (date(2027, 11, 5), "20:30")),   # 夏令（11/7 結束）
    (date(2027, 11, 10), "08:30", (date(2027, 11, 10), "21:30")),  # 標準時間
    (date(2027, 1, 27), "14:00", (date(2027, 1, 28), "03:00")),   # FOMC 落在台北隔天
    (date(2027, 3, 17), "14:00", (date(2027, 3, 18), "02:00")),
])
def test_to_taipei_handles_dst(d, t, expect):
    assert cal.to_taipei(d, t, "America/New_York") == expect


def test_fomc_is_placed_on_taipei_date_and_tooltip_shows_both_times():
    ev = _events()["2027-01-fomc"]
    assert ev.tpe_date == date(2027, 1, 28)
    assert cal.when_text(ev) == "台北 1/28（四） 03:00（美東 1/27（三） 14:00）"


def test_settlement_moves_past_holiday_and_is_tentative():
    ev = _events()["2027-09-tw-settle"]
    assert ev.raw["date"] == "2027-09-16"          # 9/15 第三個星期三是中秋節
    assert ev.raw["status"] == "tentative"


def test_validation_rejects_bad_events(tmp_path):
    base = {"id": "x", "date": "2027-01-01", "category": "us-fed", "title": "t", "shortLabel": "s",
            "description": "d", "importance": "high", "sourceName": "n", "sourceUrl": "https://a", "status": "confirmed"}
    for bad in ({"category": "nope"}, {"sourceUrl": "http://a"}, {"status": "maybe"}, {"title": ""}):
        p = tmp_path / "e.json"
        p.write_text(json.dumps({"events": [base | bad]}), encoding="utf-8")
        with pytest.raises(cal.EventError):
            cal.load_events(p)
    p.write_text(json.dumps({"events": [base, base]}), encoding="utf-8")
    with pytest.raises(cal.EventError):
        cal.load_events(p)


def test_build_outputs_public_pages_only(tmp_path):
    res = cal.build(tmp_path, today=date(2026, 12, 26), base_url="https://example.test")
    assert {"2026-12", "2027-01"} <= set(res["months"])
    idx = (tmp_path / "calendar" / "index.html").read_text(encoding="utf-8")
    assert "2026 年 12 月財經行事曆" in idx and 'href="/calendar/2027-01/"' in idx
    jan = (tmp_path / "calendar" / "2027-01" / "index.html").read_text(encoding="utf-8")
    assert '<link rel="canonical" href="https://example.test/calendar/2027-01/">' in jan
    assert "FOMC" in jan and "台北 1/28（四） 03:00" in jan
    json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', jan, re.S).group(1))
    # 隔離：公開頁與其資源只引用 /calendar/ 底下的檔案，不碰私人頁面或資料
    for f in (tmp_path / "calendar").rglob("*"):
        if f.suffix in (".html", ".js", ".css"):
            text = f.read_text(encoding="utf-8")
            for bad in ("/data/", "app.js", "style.css", "vendor/", "market.json", "stocks/"):
                assert bad not in text, f"{f.name} 引用了 {bad}"
            for ref in re.findall(r'(?:src|href)="(/[^"]*)"', text):
                assert ref == "/" or ref.startswith(("/calendar/", "/market/")), ref   # 只連到公開頁
    robots = (tmp_path / "robots.txt").read_text()
    assert robots.startswith("User-agent: *\nAllow: /\n") and "/app" not in robots and "Disallow" not in robots
    sitemap = (tmp_path / "sitemap.xml").read_text()
    assert "https://example.test/calendar/2027-01/" in sitemap and "/data/" not in sitemap
    assert sitemap.count("<loc>") == len(res["months"]) + 2      # 首頁＋/calendar/＋各月份
    assert "<loc>https://example.test/</loc>" in sitemap


def test_month_grid_covers_whole_month():
    _, events = cal.load_events()
    g = cal.month_grid(2027, 2, events, date(2027, 2, 1))
    assert g.count("<tr>") == 1 + 5          # 表頭＋5 週（2027/2/1 是星期一）
    assert 'class="day today"' in g
    assert g.count('data-cat="tw-holiday"') >= 7


def test_private_index_is_noindex():
    text = (cal.WEB_CAL.parent / "app" / "index.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex, nofollow">' in text


def test_new_categories_present_and_times():
    evs = _events()
    tsmc = evs["2027-01-tsmc"]
    assert tsmc.category == "tw-company" and tsmc.tpe_time == "14:00" and tsmc.tpe_date == date(2027, 1, 14)
    assert evs["2027-01-us-pce"].tpe_date == date(2027, 1, 28) and evs["2027-01-us-pce"].tpe_time == "21:30"
    assert evs["2027-01-tw-gdp"].raw["date"] == "2027-01-29"
    assert evs["2027-02-ecb"].category == "intl-cb" and evs["2027-02-ecb"].tpe_time is None
    cats = {e.category for e in evs.values()}
    assert {"intl-cb", "tw-data", "tw-company"} <= cats


def test_homepage_week_view(tmp_path):
    cal.build(tmp_path, today=date(2027, 1, 13), base_url="https://example.test")
    home = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'data-view="week"' in home and 'data-week="2027-01-11"' in home
    assert "<title>台股一週大事｜" in home and "本週大事（1/11–1/17）" in home
    assert '<link rel="canonical" href="https://example.test/">' in home
    assert home.count('class="wday') == 7 and "台積電法說會" in home and "美國 CPI" in home
    assert '/app' not in home
    wk = json.loads((tmp_path / "calendar" / "week.json").read_text(encoding="utf-8"))
    fomc = next(e for e in wk["events"] if e["id"] == "2027-01-fomc")
    assert fomc["d"] == "2027-01-28" and fomc["t"] == "03:00" and "美東" in fomc["when"]
    month = (tmp_path / "calendar" / "2027-01" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/" data-view="week">週</a>' in month and 'href="/calendar/" data-view="month" aria-current=page>月' in month
    assert 'localStorage.getItem("cal.view")==="month"' in home


def test_homepage_has_search_console_tag(tmp_path):
    cal.build(tmp_path, today=date(2026, 12, 26), base_url="https://example.test")
    head = (tmp_path / "index.html").read_text(encoding="utf-8").split("</head>")[0]
    assert '<meta name="google-site-verification" content="qJtW7rI0q537tzqqCrM4AReYxaGUYZ6omobn7GS3-6I">' in head


def test_week_heading_and_start():
    t = date(2027, 1, 13)
    assert cal.week_start(t) == date(2027, 1, 11) and cal.week_start(date(2027, 1, 17)) == date(2027, 1, 11)
    assert cal.week_heading(date(2027, 1, 18), t).startswith("下週大事")
    assert cal.week_heading(date(2027, 2, 1), t) == "2027 年 2/1–2/7 大事"


def test_clean_output_removes_legacy_private_files(tmp_path):
    from twtm.site.export import clean_output
    for f in ("data/market.json", "app.js", "style.css", "vendor/x.js", "index.html", "app/data/a.json",
              "calendar/keep.txt", "app/app.js"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    clean_output(tmp_path)
    left = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert left == ["app/app.js", "calendar/keep.txt"]
