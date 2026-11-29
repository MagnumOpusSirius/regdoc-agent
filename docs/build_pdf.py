"""Render docs/GUIDE.md to docs/RegDoc_Agent_Guide.pdf with headless Chrome.

    .venv/bin/pip install markdown
    .venv/bin/python docs/build_pdf.py
"""

import subprocess
import sys
from pathlib import Path

import markdown

HERE = Path(__file__).parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CSS = """
@page { size: Letter; margin: 0.75in 0.8in; }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 10.5pt;
       line-height: 1.5; color: #1f2328; }
h1 { font-size: 22pt; margin: 0 0 6pt; color: #0b3d91; }
h2 { font-size: 15pt; margin: 22pt 0 6pt; padding-bottom: 3pt; border-bottom: 1.5px solid #0b3d91;
     color: #0b3d91; break-after: avoid; }
h2:not(:first-of-type) { break-before: page; }
h3 { font-size: 12pt; margin: 14pt 0 4pt; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.8pt; background: #f2f4f7;
       padding: 1px 4px; border-radius: 3px; }
pre { background: #f6f8fa; border: 1px solid #d8dee4; border-radius: 5px; padding: 8pt 10pt;
      overflow-x: hidden; white-space: pre-wrap; word-break: break-word; break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 8.3pt; line-height: 1.4; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; font-size: 9.3pt; break-inside: auto; }
tr { break-inside: avoid; }
th { background: #eaf0fb; text-align: left; }
th, td { border: 1px solid #d0d7de; padding: 4pt 6pt; vertical-align: top; }
blockquote { margin: 8pt 0; padding: 4pt 12pt; border-left: 4px solid #0b3d91; background: #f3f6fc;
             color: #333; }
hr { border: none; border-top: 1px solid #d0d7de; margin: 14pt 0; }
"""


def main() -> None:
    body = markdown.markdown((HERE / "GUIDE.md").read_text(), extensions=["tables", "fenced_code"])
    html = HERE / "GUIDE.html"
    html.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>RegDoc Agent Guide</title>"
                    f"<style>{CSS}</style></head><body>{body}</body></html>")
    out = HERE / "RegDoc_Agent_Guide.pdf"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={out}", html.as_uri()], check=True, capture_output=True)
    html.unlink()
    print(f"wrote {out}")


if __name__ == "__main__":
    sys.exit(main())
