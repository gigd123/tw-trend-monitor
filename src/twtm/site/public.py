"""公開頁共用：網站導覽、robots.txt、sitemap.xml。

網站根目錄（首頁 /、/calendar/、/market/）是公開的；私人網站全部在 /app/ 底下，由 Cloudflare Access
保護並帶 noindex。robots.txt 不列出任何私人路徑。
"""

from __future__ import annotations

from html import escape
from pathlib import Path

PUBLIC_PREFIXES = ("/calendar/", "/market/")
NAV = (("/", "一週大事"), ("/market/", "市場總覽"), ("/market/inst/", "法人買賣"))


def site_nav(current: str) -> str:
    """公開頁上方的導覽列（twtm site build 會同時產生這三頁）。"""
    items = []
    for href, label in NAV:
        here = ' aria-current="page"' if href == current else ""
        items.append(f'<a href="{href}"{here}>{escape(label)}</a>')
    return f'<nav class="site" aria-label="網站導覽">{"".join(items)}</nav>'


def public_urls(out: Path) -> list[str]:
    """out 底下所有公開頁面的路徑（/calendar/…、/market/…）。"""
    out = Path(out)
    paths = ["/"] if (out / "index.html").exists() else []
    for prefix in PUBLIC_PREFIXES:
        root = out / prefix.strip("/")
        for f in sorted(root.rglob("index.html")) if root.exists() else []:
            rel = f.parent.relative_to(out).as_posix()
            paths.append(f"/{rel}/")
    return paths


def write_robots_sitemap(out: Path, base: str, lastmod: str) -> list[str]:
    out = Path(out)
    base = base.rstrip("/")
    paths = public_urls(out)
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{escape(base + p)}</loc><lastmod>{escape(lastmod)}</lastmod></url>\n" for p in paths)
        + "</urlset>\n", encoding="utf-8")
    return paths
