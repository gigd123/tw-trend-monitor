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
TWSE_INST_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
TPEX_INST_URL = "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"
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


# ---------------- 三大法人買賣超（個股）----------------

def fetch_twse_inst(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("twse", "GET", TWSE_INST_URL, params={
        "date": d.strftime("%Y%m%d"), "selectType": "ALLBUT0999", "response": "json"}).content


def fetch_tpex_inst(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("tpex", "GET", TPEX_INST_URL, params={
        "type": "Daily", "sect": "EW", "date": d.strftime("%Y/%m/%d"), "response": "json"}).content


def _inst_row(code, foreign, trust, dealer, total, d, source, fetched_at):
    code = str(code).strip()
    if not CODE_RE.match(code):
        return None
    return {"symbol": code, "trade_date": d, "foreign_net": foreign, "trust_net": trust,
            "dealer_net": dealer, "total_net": total, "source": source, "fetched_at": fetched_at}


def parse_twse_inst(body: bytes, fetched_at: str) -> list[dict]:
    """T86：欄位依名稱對應（外資＝不含外資自營商＋外資自營商）。"""
    try:
        j = json.loads(body)
    except json.JSONDecodeError as e:
        raise ParseError("證交所三大法人回應不是 JSON") from e
    if j.get("stat") != "OK" or not j.get("data"):
        return []
    f = {k.strip(): i for i, k in enumerate(j["fields"])}
    need = ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數", "三大法人買賣超股數"]
    if missing := [k for k in need if k not in f]:
        raise ParseError(f"證交所三大法人缺欄位 {missing}")
    fd = f.get("外資自營商買賣超股數")
    ds = j.get("date") or ""
    d = f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}"
    out = []
    for r in j["data"]:
        foreign = (num(r[f["外陸資買賣超股數(不含外資自營商)"]]) or 0) + ((num(r[fd]) or 0) if fd is not None else 0)
        row = _inst_row(r[f["證券代號"]], foreign, num(r[f["投信買賣超股數"]]), num(r[f["自營商買賣超股數"]]),
                        num(r[f["三大法人買賣超股數"]]), d, "twse", fetched_at)
        if row:
            out.append(row)
    return out


def parse_tpex_inst(body: bytes, fetched_at: str) -> list[dict]:
    """櫃買三大法人明細：欄名重複，依固定分組位置讀取並以合計欄驗證。

    分組：外資(不含自營) 2-4、外資自營 5-7、外資合計 8-10、投信 11-13、
    自營(自行) 14-16、自營(避險) 17-19、自營合計 20-22、三大法人合計 23。
    """
    try:
        j = json.loads(body)
    except json.JSONDecodeError as e:
        raise ParseError("櫃買三大法人回應不是 JSON") from e
    tables = j.get("tables") or []
    if not tables or not tables[0].get("data"):
        return []
    t = tables[0]
    if len(t["fields"]) != 24 or t["fields"][0].strip() != "代號":
        raise ParseError(f"櫃買三大法人欄位格式改變（{len(t['fields'])} 欄）")
    d = roc_to_iso(t["date"])
    out, bad = [], 0
    for r in t["data"]:
        foreign, trust, dealer, total = num(r[10]), num(r[13]), num(r[22]), num(r[23])
        if None not in (foreign, trust, dealer, total) and abs(foreign + trust + dealer - total) > 1:
            bad += 1
            continue
        row = _inst_row(r[0], foreign, trust, dealer, total, d, "tpex", fetched_at)
        if row:
            out.append(row)
    if bad > max(5, len(t["data"]) // 20):
        raise ParseError(f"櫃買三大法人合計不符 {bad} 筆，欄位位置可能改變")
    return out
