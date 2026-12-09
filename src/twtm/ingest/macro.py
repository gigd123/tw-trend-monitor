"""月資料（景氣燈號等）的保存與匯入。

目前提供 CSV 匯入：從國發會「景氣指標查詢系統」或政府資料開放平臺下載的 CSV，
欄位名稱只要包含以下關鍵字就能辨識：
- 月份：「年月」「日期」「時間」「月份」或 Date
- 景氣對策信號綜合分數：「綜合分數」或「景氣對策信號」
- （選填）領先指標綜合指數：「領先指標綜合指數」
- （選填）領先指標不含趨勢指數：「領先指標不含趨勢」
月份格式接受 2026-10、2026/10、202610、115年10月、115/10。

自動抓取（國發會擋雲端 IP）請在本機實作，輸出寫入 macro_monthly，series 名稱見 SERIES。
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
from pathlib import Path

from .. import db, utc_now_iso

SERIES = {
    "ndc_signal_score": ("綜合分數", "景氣對策信號"),
    "ndc_leading_index": ("領先指標綜合指數",),
    "ndc_leading_notrend": ("領先指標不含趨勢",),
}
MONTH_KEYS = ("年月", "日期", "時間", "月份", "date")


def parse_month(s: str) -> str | None:
    s = str(s).strip()
    m = re.match(r"^(\d{2,3})\s*[年/-]\s*(\d{1,2})", s)          # 民國 115年10月、115/10
    if m and len(m.group(1)) <= 3 and int(m.group(1)) < 200:
        return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}"
    m = re.match(r"^(\d{4})\s*[-/年]?\s*(\d{1,2})", s)            # 2026-10、2026/10、202610、2026年10月
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    return None


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp950", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("無法辨識 CSV 編碼")


def parse_ndc_csv(raw: bytes) -> list[dict]:
    rows = list(csv.reader(io.StringIO(_decode(raw))))
    hdr_i = next((i for i, r in enumerate(rows)
                  if any(any(k.lower() in c.lower() for k in MONTH_KEYS) for c in r)
                  and any("分數" in c or "信號" in c or "指標" in c for c in r)), None)
    if hdr_i is None:
        raise ValueError("找不到標題列（需要包含月份與景氣對策信號／綜合分數欄位）")
    header = [c.strip() for c in rows[hdr_i]]
    month_col = next(i for i, c in enumerate(header) if any(k.lower() in c.lower() for k in MONTH_KEYS))
    cols = {}
    for series, keys in SERIES.items():
        for i, c in enumerate(header):
            if any(k in c for k in keys) and i != month_col and i not in cols.values():
                cols[series] = i
                break
    if "ndc_signal_score" not in cols:
        raise ValueError(f"找不到景氣對策信號綜合分數欄位：{header}")
    out = []
    now = utc_now_iso()
    for r in rows[hdr_i + 1:]:
        if len(r) <= month_col:
            continue
        month = parse_month(r[month_col])
        if not month:
            continue
        for series, i in cols.items():
            v = r[i].strip().replace(",", "") if i < len(r) else ""
            try:
                val = float(v)
            except ValueError:
                continue
            out.append({"series": series, "month": month, "value": val, "source": "ndc_csv",
                        "fetched_at": now})
    return out


def import_csv(conn: sqlite3.Connection, path: Path) -> int:
    rows = parse_ndc_csv(Path(path).read_bytes())
    n = db.upsert(conn, "macro_monthly", rows, ("series", "month"))
    conn.commit()
    return n
