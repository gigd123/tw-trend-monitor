"""大盤籌碼：融資融券、借券賣出（證交所、櫃買中心）與選擇權 Put/Call 比、
台指期大額交易人未沖銷部位（期交所）。

- 證交所 MI_MARGN（selectType=ALL）：信用交易統計（融資張數、融資金額）＋個股融資融券餘額。
- 證交所 TWT93U：信用額度總量管制餘額表，個股借券賣出當日餘額（股）。
- 櫃買 margin/balance：個股融資融券餘額＋合計（張、融資金仟元）。
- 櫃買 margin/sbl：個股借券賣出當日餘額（股）。
- 期交所 pcRatioDown：每日 Put/Call 比（CSV；一次最多約一個月）。
- 期交所 largeTraderFutDown：期貨大額交易人未沖銷部位（CSV；所有契約，不能只查單一契約）。
期交所兩個 CSV 端點都只保留最近 3 年。
"""

from __future__ import annotations

import csv
import io
import json
from datetime import date

from . import ParseError
from ..http import Fetcher
from .stocks import CODE_RE
from .twse import num, roc_to_iso

TWSE_MARGIN_URL = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
TWSE_SBL_URL = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U"
TPEX_MARGIN_URL = "https://www.tpex.org.tw/www/zh-tw/margin/balance"
TPEX_SBL_URL = "https://www.tpex.org.tw/www/zh-tw/margin/sbl"
PCR_URL = "https://www.taifex.com.tw/cht/3/pcRatioDown"
LARGE_TRADER_URL = "https://www.taifex.com.tw/cht/3/largeTraderFutDown"


def _json(body: bytes, what: str) -> dict:
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise ParseError(f"{what}回應不是 JSON") from e


def _int(v) -> int | None:
    x = num(v)
    return None if x is None else int(x)


# ---------------- 抓取 ----------------

def fetch_twse_margin(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("twse", "GET", TWSE_MARGIN_URL, params={
        "date": d.strftime("%Y%m%d"), "selectType": "ALL", "response": "json"}).content


def fetch_twse_sbl(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("twse", "GET", TWSE_SBL_URL, params={
        "date": d.strftime("%Y%m%d"), "response": "json"}).content


def fetch_tpex_margin(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("tpex", "GET", TPEX_MARGIN_URL, params={
        "date": d.strftime("%Y/%m/%d"), "response": "json"}).content


def fetch_tpex_sbl(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("tpex", "GET", TPEX_SBL_URL, params={
        "date": d.strftime("%Y/%m/%d"), "response": "json"}).content


def fetch_pcr(fetcher: Fetcher, start: date, end: date) -> bytes:
    return fetcher.request("taifex", "POST", PCR_URL, data={
        "queryStartDate": start.strftime("%Y/%m/%d"), "queryEndDate": end.strftime("%Y/%m/%d")}).content


def fetch_large_trader(fetcher: Fetcher, start: date, end: date) -> bytes:
    return fetcher.request("taifex", "POST", LARGE_TRADER_URL, data={
        "queryStartDate": start.strftime("%Y/%m/%d"), "queryEndDate": end.strftime("%Y/%m/%d")}).content


# ---------------- 融資融券 ----------------

def parse_twse_margin(body: bytes) -> tuple[str | None, dict | None, dict[str, dict]]:
    """回傳 (日期, 市場合計, {代號: {margin_lots, short_lots}})。無資料時日期為 None。

    市場合計：margin_lots（融資餘額，張）、short_lots（融券餘額，張）、margin_amt_k（融資金額，仟元）。
    """
    j = _json(body, "證交所融資融券")
    if j.get("stat") != "OK" or not j.get("tables"):
        return None, None, {}
    ds = j.get("date") or ""
    d = f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}"
    summary, stocks = None, {}
    for t in j["tables"]:
        title, rows = t.get("title") or "", t.get("data") or []
        if "信用交易統計" in title:
            by = {r[0].strip(): r for r in rows}
            try:
                summary = {"margin_lots": _int(by["融資(交易單位)"][5]),
                           "short_lots": _int(by["融券(交易單位)"][5]),
                           "margin_amt_k": num(by["融資金額(仟元)"][5])}
            except (KeyError, IndexError) as e:
                raise ParseError("證交所信用交易統計格式改變") from e
        elif "融資融券彙總" in title:
            f = [x.strip() for x in t["fields"]]
            if len(f) < 13 or f[0] != "代號" or f[6] != "今日餘額" or f[12] != "今日餘額":
                raise ParseError(f"證交所融資融券彙總欄位改變：{f}")
            for r in rows:
                code = r[0].strip()
                if CODE_RE.match(code):
                    stocks[code] = {"margin_lots": _int(r[6]), "short_lots": _int(r[12])}
    if summary is None:
        raise ParseError("證交所融資融券缺少信用交易統計")
    return d, summary, stocks


def parse_tpex_margin(body: bytes) -> tuple[str | None, dict | None, dict[str, dict]]:
    j = _json(body, "櫃買融資融券")
    tables = j.get("tables") or []
    if not tables or not tables[0].get("data"):
        return None, None, {}
    t = tables[0]
    f = [x.strip() for x in t["fields"]]
    if len(f) < 15 or f[0] != "代號" or f[6] != "資餘額" or f[14] != "券餘額":
        raise ParseError(f"櫃買融資融券欄位改變：{f}")
    d = roc_to_iso(t["date"])
    stocks = {}
    for r in t["data"]:
        code = r[0].strip()
        if CODE_RE.match(code):
            stocks[code] = {"margin_lots": _int(r[6]), "short_lots": _int(r[14])}
    by = {r[1].strip(): r for r in t.get("summary") or []}
    try:
        summary = {"margin_lots": _int(by["合計(張)"][6]), "short_lots": _int(by["合計(張)"][14]),
                   "margin_amt_k": num(by["融資金(仟元)"][6])}
    except (KeyError, IndexError) as e:
        raise ParseError("櫃買融資融券缺少合計列") from e
    return d, summary, stocks


# ---------------- 借券賣出 ----------------

def parse_twse_sbl(body: bytes) -> tuple[str | None, int | None, dict[str, int]]:
    """回傳 (日期, 合計借券賣出餘額股數, {代號: 股數})。"""
    j = _json(body, "證交所借券賣出")
    if j.get("stat") != "OK" or not j.get("data"):
        return None, None, {}
    f = [x.strip() for x in j["fields"]]
    if len(f) < 13 or f[0] != "代號" or f[12] != "當日餘額":
        raise ParseError(f"證交所借券賣出欄位改變：{f}")
    ds = j.get("date") or ""
    d = f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}"
    total, stocks = None, {}
    for r in j["data"]:
        code = r[0].strip()
        if r[1].strip() == "合計":
            total = _int(r[12])
        elif CODE_RE.match(code):
            stocks[code] = _int(r[12]) or 0
    if total is None:
        total = sum(stocks.values())
    return d, total, stocks


def parse_tpex_sbl(body: bytes) -> tuple[str | None, int | None, dict[str, int]]:
    j = _json(body, "櫃買借券賣出")
    tables = j.get("tables") or []
    if not tables or not tables[0].get("data"):
        return None, None, {}
    t = tables[0]
    f = [x.strip() for x in t["fields"]]
    if len(f) < 13 or f[0] != "股票代號" or f[12] != "當日餘額":
        raise ParseError(f"櫃買借券賣出欄位改變：{f}")
    stocks = {}
    for r in t["data"]:
        code = r[0].strip()
        if CODE_RE.match(code):
            stocks[code] = _int(r[12]) or 0
    return roc_to_iso(t["date"]), sum(stocks.values()), stocks


# ---------------- 期交所 CSV ----------------

def _csv_rows(body: bytes, what: str) -> list[list[str]]:
    text = body.decode("cp950", errors="replace")
    head = text.lstrip()[:200].lower()
    if head.startswith("<") or "<html" in head:
        if "alert(" in text:
            from .taifex import OutOfWindow
            raise OutOfWindow(f"期交所{what}：日期錯誤（超出 3 年視窗或區間過長）")
        raise ParseError(f"期交所{what}回應 HTML，不是 CSV")
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    return rows


def _iso(s: str) -> str:
    y, m, d = s.split("/")
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def parse_pcr(body: bytes, fetched_at: str) -> list[dict]:
    rows = _csv_rows(body, "Put/Call 比")
    if not rows:
        return []
    h = rows[0]
    if len(h) < 7 or h[0] != "日期" or "未平倉量比率" not in h[6]:
        raise ParseError(f"期交所 Put/Call 比欄位改變：{h}")
    out = []
    for r in rows[1:]:
        if len(r) < 7 or r[0].count("/") != 2:
            continue
        out.append({"trade_date": _iso(r[0]), "put_vol": _int(r[1]), "call_vol": _int(r[2]),
                    "vol_ratio": num(r[3]), "put_oi": _int(r[4]), "call_oi": _int(r[5]),
                    "oi_ratio": num(r[6]), "source": "taifex", "fetched_at": fetched_at})
    return out


def parse_large_trader(body: bytes, fetched_at: str, contracts=("TX",)) -> list[dict]:
    """只保留指定契約（預設 TX：臺股期貨，含小台 /4、微台 /20 換算）。"""
    rows = _csv_rows(body, "大額交易人")
    if not rows:
        return []
    h = rows[0]
    if len(h) < 10 or h[0] != "日期" or "前十大交易人賣方" not in h[8]:
        raise ParseError(f"期交所大額交易人欄位改變：{h}")
    out = []
    for r in rows[1:]:
        if len(r) < 10 or r[1] not in contracts:   # 檔尾說明列等
            continue
        out.append({"trade_date": _iso(r[0]), "contract": r[1], "month": r[3], "trader_type": int(r[4]),
                    "top5_buy": _int(r[5]), "top5_sell": _int(r[6]), "top10_buy": _int(r[7]),
                    "top10_sell": _int(r[8]), "market_oi": _int(r[9]),
                    "source": "taifex", "fetched_at": fetched_at})
    return out
