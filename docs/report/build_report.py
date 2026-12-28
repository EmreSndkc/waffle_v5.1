"""
Final raporlarını (cse311.md, cse321.md) baskıya hazır A4 PDF'e çevirir.

    pip install -r docs/requirements-docs.txt
    python docs/report/build_report.py

PDF için Google Chrome gerekir; başka bir yerdeyse CHROME değişkeniyle yolu verilir.
Mimari, sınıf ve veri modeli diyagramları okunabilsin diye yatay sayfaya konur.
"""
import html
import os
import re
import shutil
import subprocess
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
DOCS, REPO = HERE.parent, HERE.parent.parent
TEAM = "Emre Sandıkçı (EmreSndkc), Burak Zöngür (brkznqr), Mehmet Emin Özkanca (eminozkanca), Mehmet Berke Eyigün (Berkegn)"
PULL_REQUESTS = "Twenty-five pull requests were merged by the release of v1.1 on 28 December."
CHROME = os.environ.get("CHROME") or next(
    path for path in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chrome"),
    ) if path and Path(path).exists()
)
LANDSCAPE = ("architecture.svg", "class.svg", "er.svg")

CSS = """
@page { size: A4; margin: 2cm 2cm 1.8cm; @bottom-center { content: counter(page); font: 9.5pt Helvetica, Arial, sans-serif; } }
@page land { size: A4 landscape; margin: 1cm 1cm 1.2cm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 11pt; line-height: 1.42; color: #111; margin: 0; }
h1 { font-size: 20pt; margin: 0 0 4pt; }
h1 ~ p { margin-bottom: 4pt; }
h2 ~ p { margin-bottom: 8pt; }
h2 { font-size: 15pt; margin: 20pt 0 7pt; border-bottom: 1.5pt solid #1d3f7a; padding-bottom: 2pt; color: #1d3f7a; break-after: avoid; }
h3 { font-size: 12pt; margin: 13pt 0 4pt; break-after: avoid; }
ul { margin: 0 0 8pt; padding-left: 16pt; }
li { margin-bottom: 3pt; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 11pt; font-size: 10pt; line-height: 1.35; }
th, td { border: 0.75pt solid #888; padding: 3pt 6pt; text-align: left; vertical-align: top; }
th { background: #e6ecf7; }
tr { break-inside: avoid; }
thead { display: table-header-group; }
code { font-family: Menlo, Consolas, "DejaVu Sans Mono", monospace; font-size: 0.9em; }
pre { background: #f5f5f5; border: 0.75pt solid #bbb; padding: 6pt 8pt; line-height: 1.32; white-space: pre-wrap; break-inside: avoid; margin: 4pt 0 10pt; }
pre code { font-size: 10pt; }
pre.file { break-inside: auto; box-decoration-break: clone; }
figure { margin: 6pt 0 12pt; text-align: center; break-inside: avoid; }
figure img { width: 100%; }
figure.photo img { width: 15.2cm; }
figure.small { margin: 0 0 7pt; }
figure.land { page: land; break-before: page; break-after: page; margin: 0; }
figure.land img { width: auto; max-width: 100%; height: 17.3cm; }
figcaption { font-size: 10.5pt; font-weight: bold; margin-top: 4pt; }
"""


def figure(match) -> str:
    caption, src = match.group(1), match.group(2)
    name = Path(src).name
    kind = "land" if name in LANDSCAPE else "photo" if "github/" in src else ""
    if not caption:
        kind += " small"
    text = f"<figcaption>{caption}</figcaption>" if caption else ""
    return f'<figure class="{kind.strip()}"><img src="{src}" alt="">{text}</figure>'


def to_html(source: Path) -> str:
    text = source.read_text(encoding="utf-8").replace("@@TEAM@@", TEAM).replace("@@PRS@@", PULL_REQUESTS)
    body = markdown.markdown(text, extensions=["tables", "fenced_code"])
    body = re.sub(r'<p><img alt="([^"]*)" src="([^"]*)" ?/?></p>', figure, body)
    return re.sub(
        r"<p>@@FILE:(.+?)@@</p>",
        lambda m: f'<pre class="file"><code>{html.escape((REPO / m.group(1)).read_text(encoding="utf-8").rstrip())}</code></pre>',
        body,
    )


def build(source: Path, out: Path):
    page = HERE / f"_{source.stem}.html"
    page.write_text(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{out.stem}</title>'
        f'<base href="{DOCS.as_uri()}/"><style>{CSS}</style><body>{to_html(source)}</body></html>',
        encoding="utf-8",
    )
    try:
        subprocess.run(
            [CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out}", page.as_uri()],
            check=True, capture_output=True,
        )
    finally:
        page.unlink()
    print("Yazıldı:", out.name)


if __name__ == "__main__":
    build(HERE / "cse311.md", HERE / "CSE311_Final_Report.pdf")
    build(HERE / "cse321.md", HERE / "CSE321_Final_Report.pdf")
