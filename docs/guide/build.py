"""Build the FIT Instructions Guide (PDF) from docs/guide/content.html with WeasyPrint.

    python docs/guide/build.py

Writes "docs/FIT Instructions Guide.pdf" and the copy inside the app ("app/assets/FIT Instructions
Guide.pdf", served by Help → Download the FIT Instructions Guide). The table of contents is made from every
<h1>/<h2> with an id, and WeasyPrint fills in the page numbers. Rebuild it whenever the content or the
version changes (tests/release_400_test.py checks the two copies match and carry the current version).
"""
import html
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "FIT Instructions Guide.pdf"
APP_COPY = ROOT / "app" / "assets" / "FIT Instructions Guide.pdf"


def version() -> str:
    m = re.search(r'__version__ = "([^"]+)"', (ROOT / "app" / "__init__.py").read_text())
    return m.group(1)


def toc(content: str) -> str:
    items = []
    for level, hid, text in re.findall(r'<h([12]) id="([^"]+)">(.*?)</h\1>', content, re.S):
        text = re.sub(r"<[^>]+>", "", text).strip()
        cls = "ch" if level == "1" else "sec"
        items.append(f'<li class="{cls}"><a href="#{hid}">{text}</a></li>')
    return '<section class="toc"><h1 id="contents">Contents</h1><ol>' + "".join(items) + "</ol></section>"


def build() -> Path:
    from weasyprint import HTML
    v = version()
    content = (HERE / "content.html").read_text(encoding="utf-8").replace("{{VERSION}}", v)
    month = date.today().strftime("%B %Y")
    cover = f"""<section class="cover">
  <div class="band"><div class="k">FIT – Firearms Inventory Tracker</div>
    <div class="t">FIT Instructions Guide</div>
    <div class="s">Installing, setting up, using and looking after FIT</div></div>
  <div class="body">
    <p>This guide covers every edition of FIT {v}: the Windows, Mac, Linux and Android apps and the Docker
       version for a home server or NAS.</p>
    <p>It explains how to choose and install an edition, set it up, use every screen, make reports, keep
       backups, move your data between devices, keep FIT secure, update it and solve problems. A glossary at
       the back explains the technical words.</p>
    <div class="eds"><span>Windows</span><span>Mac</span><span>Linux</span><span>Android</span><span>Docker</span></div>
  </div>
  <div class="foot">FIT {v} · {html.escape(month)} · github.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker<br>
    FIT is free software under the MIT License. Created by DarkShadow-1 &amp; Claude.</div>
</section>"""
    doc = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>FIT Instructions Guide</title>'
           f'<meta name="author" content="DarkShadow-1 &amp; Claude"><meta name="description" content="FIT {v}">'
           f'</head><body>{cover}{toc(content)}{content}</body></html>')
    HTML(string=doc, base_url=str(HERE)).write_pdf(OUT, stylesheets=[str(HERE / "guide.css")])
    shutil.copyfile(OUT, APP_COPY)
    return OUT


if __name__ == "__main__":
    out = build()
    print(f"Wrote {out.relative_to(ROOT)} and {APP_COPY.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")
    sys.exit(0)
