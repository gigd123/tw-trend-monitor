"""公開頁共用：網站導覽、robots.txt、sitemap.xml。

公開路徑只有 /calendar/ 與 /market/；其他頁面由 Cloudflare Access 保護，也不寫進 robots.txt。
"""

from __future__ import annotations

from html import escape
from pathlib import Path

PUBLIC_PREFIXES = ("/calendar/", "/market/")
NAV = (("/market/", "市場總覽"), ("/market/inst/", "法人買賣"), ("/calendar/", "財經行事曆"))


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
    paths = []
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
    allow = "".join(f"Allow: {p}\n" for p in PUBLIC_PREFIXES if any(x.startswith(p) for x in paths))
    (out / "robots.txt").write_text(f"User-agent: *\n{allow}Disallow: /\n\nSitemap: {base}/sitemap.xml\n",
                                    encoding="utf-8")
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{escape(base + p)}</loc><lastmod>{escape(lastmod)}</lastmod></url>\n" for p in paths)
        + "</urlset>\n", encoding="utf-8")
    return paths
