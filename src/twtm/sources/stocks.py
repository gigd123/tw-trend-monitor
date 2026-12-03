"""全市場個股日行情與公司基本資料。

- 上市：TWSE afterTrading/MI_INDEX?type=ALLBUT0999（一天一個請求，含 ETF，不含權證）
- 上櫃：TPEx afterTrading/otc?type=EW（一天一個請求）
- 公司基本資料：TWSE OpenAPI t187ap03_L、TPEx OpenAPI mopsfin_t187ap03_O（產業別、實收資本額）

漲跌價差是相對「參考價」計算的；除權息日參考價 ≠ 前日收盤，
由此推得除權息調整（不需要另外抓除權息表，上市櫃一致）。
"""

from __future__ import annotations

import json
import re
from datetime import date

from . import ParseError
from ..http import Fetcher
from .twse import num, roc_to_iso

TWSE_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
TPEX_URL = "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc"
TWSE_INFO_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
TPEX_INFO_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"

# 4 碼股票、4 碼＋字母（特別股）、00 開頭 ETF（00679B、006208）；排除權證等其他 6 碼
CODE_RE = re.compile(r"^(\d{4}|\d{4}[A-Z]|00\d{2,4}[A-Z]?)$")

# 證交所／櫃買中心產業別代碼
INDUSTRIES = {
    "01": "水泥工業", "02": "食品工業", "03": "塑膠工業", "04": "紡織纖維", "05": "電機機械",
    "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙工業", "10": "鋼鐵工業", "11": "橡膠工業",
    "12": "汽車工業", "14": "建材營造", "15": "航運業", "16": "觀光餐旅", "17": "金融保險",
    "18": "貿易百貨", "19": "綜合", "20": "其他", "21": "化學工業", "22": "生技醫療",
    "23": "油電燃氣", "24": "半導體業", "25": "電腦及週邊設備", "26": "光電業", "27": "通信網路",
    "28": "電子零組件", "29": "電子通路", "30": "資訊服務", "31": "其他電子", "32": "文化創意",
    "33": "農業科技", "34": "電子商務", "35": "綠能環保", "36": "數位雲端", "37": "運動休閒",
    "38": "居家生活", "80": "管理股票", "91": "存託憑證",
}


def _sign(s: str) -> int | None:
    """證交所漲跌欄是 HTML（<p ...>+</p>）；回傳 +1、-1、0，不比價（X）回傳 None。"""
    t = re.sub(r"<[^>]+>", "", str(s)).strip()
    if t.startswith("X"):
        return None
    if t.startswith("+"):
        return 1
    if t.startswith("-"):
        return -1
    return 0


def _quote(code, name, o, h, l, c, vol, amt, change, market, d, fetched_at) -> dict | None:
    code = str(code).strip()
    if not CODE_RE.match(code):
        return None
    close = num(c)
    return {
        "symbol": code, "name": str(name).strip(), "market": market, "trade_date": d,
        "open": num(o), "high": num(h), "low": num(l), "close": close,
        "volume": int(num(vol) or 0), "turnover": num(amt),
        "change": change, "fetched_at": fetched_at,
    }


def parse_twse_daily(body: bytes, fetched_at: str) -> list[dict]:
    try:
        j = json.loads(body)
    except json.JSONDecodeError as e:
        raise ParseError("證交所回應不是 JSON（可能是 WAF 安全頁）") from e
    if str(j.get("stat", "")).upper() != "OK":
        return []                       # 休市日或查無資料
    d = date(int(j["date"][:4]), int(j["date"][4:6]), int(j["date"][6:])).isoformat()
    for t in j.get("tables", []):
        if t and "證券代號" in (t.get("fields") or []):
            f = {k: i for i, k in enumerate(t["fields"])}
            out = []
            for r in t["data"]:
                s = _sign(r[f["漲跌(+/-)"]])
                diff = num(r[f["漲跌價差"]])
                change = None if s is None or diff is None else s * diff
                q = _quote(r[f["證券代號"]], r[f["證券名稱"]], r[f["開盤價"]], r[f["最高價"]],
                           r[f["最低價"]], r[f["收盤價"]], r[f["成交股數"]], r[f["成交金額"]],
                           change, "TWSE", d, fetched_at)
                if q:
                    out.append(q)
            return out
    raise ParseError("證交所全部個股行情：找不到行情表；端點可能改版")


def parse_tpex_daily(body: bytes, fetched_at: str) -> list[dict]:
    try:
        j = json.loads(body)
    except json.JSONDecodeError as e:
        raise ParseError("櫃買中心回應不是 JSON") from e
    tables = j.get("tables") or []
    if not tables or not tables[0].get("data"):
        return []
    t = tables[0]
    d = roc_to_iso(t["date"])
    f = {k.strip(): i for i, k in enumerate(t["fields"])}
    need = ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "成交股數", "成交金額(元)"]
    if missing := [k for k in need if k not in f]:
        raise ParseError(f"櫃買全部個股行情缺欄位 {missing}")
    up_i, dn_i = f.get("次日漲停價"), f.get("次日跌停價")
    out = []
    for r in t["data"]:
        ch = str(r[f["漲跌"]]).strip()
        # 除權息當天漲跌欄是文字（除息、除權、除權息），不給數字
        change = None if ch.startswith("X") or ch.startswith("除") or set(ch) <= {"-"} else num(ch)
        q = _quote(r[f["代號"]], r[f["名稱"]], r[f["開盤"]], r[f["最高"]], r[f["最低"]],
                   r[f["收盤"]], r[f["成交股數"]], r[f["成交金額(元)"]], change, "TPEx", d,
                   fetched_at)
        if q:
            # 次日漲跌停價以「隔天的參考價」計算；兩者中間值≈隔天參考價（用來推得隔天除權息）
            up = num(r[up_i]) if up_i is not None else None
            dn = num(r[dn_i]) if dn_i is not None else None
            q["next_ref"] = (up + dn) / 2 if up and dn and up < 9999 and dn > 0.011 else None
            out.append(q)
    return out


def parse_company_info(body: bytes, market: str) -> list[dict]:
    rows = json.loads(body)
    out = []
    for r in rows:
        if market == "TWSE":
            code, name, ind, cap = r.get("公司代號"), r.get("公司簡稱"), r.get("產業別"), r.get("實收資本額")
        else:
            code, name, ind = r.get("SecuritiesCompanyCode"), r.get("CompanyAbbreviation"), r.get("SecuritiesIndustryCode")
            cap = r.get("Paidin.Capital.NTDollars") or r.get("PaidinCapital")
        code = str(code or "").strip()
        if not code:
            continue
        ind = str(ind or "").strip().zfill(2) if ind else ""
        out.append({"symbol": code, "short_name": str(name or "").strip(), "market": market,
                    "industry_code": ind, "industry": INDUSTRIES.get(ind, ind or "其他"),
                    "capital": num(str(cap)) if cap not in (None, "") else None})
    return out


def fetch_twse_daily(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("twse", "GET", TWSE_URL, params={
        "date": d.strftime("%Y%m%d"), "type": "ALLBUT0999", "response": "json"}).content


def fetch_tpex_daily(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("tpex", "GET", TPEX_URL, params={
        "date": d.strftime("%Y/%m/%d"), "type": "EW", "response": "json"}).content


def fetch_company_info(fetcher: Fetcher, market: str) -> bytes:
    src, url = ("twse", TWSE_INFO_URL) if market == "TWSE" else ("tpex", TPEX_INFO_URL)
    return fetcher.request(src, "GET", url).content
