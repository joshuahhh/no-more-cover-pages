"""Detect and remove service-added cover pages from Zotero PDFs.

Scans all multi-page PDFs under ~/Zotero/storage/ for known
cover-page patterns and optionally removes the first page.

Dry-run by default — pass --apply to actually modify files (originals
are sent to system Trash).
"""

import argparse
import base64
import html
import sys
import tempfile
import webbrowser
from pathlib import Path

import fitz  # PyMuPDF
from send2trash import send2trash
from tqdm import tqdm


DEFAULT_STORAGE = Path.home() / "Zotero" / "storage"


# ---------------------------------------------------------------------------
# Detectors — (label, required_strings)
#
# All strings must be present on page 1 for a match.
# Use multiple entries with the same label for OR-style alternatives.
# ---------------------------------------------------------------------------

DETECTORS: list[tuple[str, list[str]]] = [
    (
        "ResearchGate",
        [
            "researchgate.net/publication",
            "See discussions, stats, and author profiles",
        ],
    ),
    (
        "HAL Archive",
        [
            "HAL Id:",
            "HAL is a multi-disciplinary open access",
        ],
    ),
    (
        "JSTOR",
        [
            "jstor.org",
            "Your use of the JSTOR archive",
        ],
    ),
    (
        "ACM Digital Library",
        [
            "dl.acm.org/doi",
            "Latest updates",
        ],
    ),
    (
        "Taylor & Francis",
        [
            "tandfonline.com",
            "This article was downloaded by",
        ],
    ),
    (
        "Taylor & Francis",
        [
            "tandfonline.com",
            "Full Terms & Conditions",
        ],
    ),
    (
        "eScholarship",
        [
            "escholarship.org",
            "Powered by the California Digital Library",
        ],
    ),
    (
        "Project MUSE",
        [
            "muse.jhu.edu",
            "For additional information about this article",
        ],
    ),
]


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------


def scan_pdf(pdf_path: Path) -> str | None:
    """Return the detector label if the first page is a cover page, else None."""
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return None

    if len(doc) < 2:
        doc.close()
        return None

    text = doc[0].get_text()
    doc.close()

    for label, required_strings in DETECTORS:
        if all(s in text for s in required_strings):
            return label
    return None


def render_first_page_thumbnail(pdf_path: Path, width: int = 300) -> str:
    """Render page 0 as a PNG and return a base64 data-URI string."""
    doc = fitz.open(pdf_path)
    page = doc[0]
    zoom = width / page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    png_bytes = pix.tobytes("png")
    doc.close()
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode()


def generate_preview_html(results: list[tuple[str, Path, str]], storage: Path) -> Path:
    """Build a self-contained HTML file with thumbnails grouped by detector."""
    grouped: dict[str, list[tuple[Path, str]]] = {}
    for label, pdf_path, _ in results:
        grouped.setdefault(label, []).append((pdf_path, pdf_path.name))

    cards_html = []
    for label in sorted(grouped):
        cards_html.append(f"<h2>{html.escape(label)} ({len(grouped[label])})</h2>")
        cards_html.append('<div class="grid">')
        for pdf_path, filename in sorted(grouped[label], key=lambda x: x[1]):
            try:
                data_uri = render_first_page_thumbnail(pdf_path)
            except Exception:
                data_uri = ""
            rel = pdf_path.relative_to(storage)
            cards_html.append(
                f'<div class="card">'
                f'<img src="{data_uri}" alt="{html.escape(filename)}">'
                f'<p title="{html.escape(str(rel))}">{html.escape(filename)}</p>'
                f"</div>"
            )
        cards_html.append("</div>")

    page = f"""\
<!DOCTYPE html>
<html><head>
<meta charset="utf-8">
<title>Cover Pages to Remove ({len(results)} PDFs)</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; background: #f5f5f5; }}
  h1 {{ color: #333; }}
  h2 {{ color: #555; margin-top: 2rem; border-bottom: 1px solid #ccc; padding-bottom: .3rem; }}
  .grid {{ display: flex; flex-wrap: wrap; gap: 1rem; }}
  .card {{
    background: white; border: 1px solid #ddd; border-radius: 6px;
    padding: .5rem; width: 300px; box-shadow: 0 1px 3px rgba(0,0,0,.1);
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .card img {{ width: 100%; border-radius: 3px; }}
  .card p {{
    font-size: .75rem; color: #666; margin: .4rem 0 0;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }}
</style>
</head><body>
<h1>Cover pages to remove ({len(results)} PDFs)</h1>
<p>These first pages were detected as service-added cover pages.
Review the thumbnails below, then run with <code>--apply</code> to remove them.</p>
{"".join(cards_html)}
</body></html>"""

    fd, path = tempfile.mkstemp(suffix=".html", prefix="cover-pages-preview-")
    Path(path).write_text(page)
    return Path(path)


def remove_first_page(pdf_path: Path) -> None:
    """Save modified PDF to temp file, trash original, move new file in."""
    doc = fitz.open(pdf_path)
    doc.delete_pages(0)

    # Write to a temp file in the same directory (ensures same filesystem for rename)
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".pdf", dir=pdf_path.parent)
    try:
        doc.save(tmp_path, incremental=False, deflate=True, garbage=4)
        doc.close()
        send2trash(str(pdf_path))
        Path(tmp_path).rename(pdf_path)
    except Exception:
        doc.close()
        Path(tmp_path).unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Detect and remove service-added cover pages from Zotero PDFs."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually remove cover pages (default is dry-run).",
    )
    parser.add_argument(
        "--storage",
        type=Path,
        default=DEFAULT_STORAGE,
        help="Path to Zotero storage dir (default: ~/Zotero/storage).",
    )
    args = parser.parse_args()

    dry_run = not args.apply
    storage = args.storage

    if not storage.is_dir():
        print(f"Error: storage directory not found: {storage}", file=sys.stderr)
        sys.exit(1)

    if dry_run:
        print(
            "DRY RUN — no files will be modified. Pass --apply to remove cover pages.\n"
        )
    else:
        print("APPLYING changes. Originals will be moved to Trash.\n")

    pdfs = sorted(storage.rglob("*.pdf"))

    results: list[tuple[str, Path, str]] = []  # (label, path, action)

    for pdf_path in tqdm(pdfs, desc="Scanning", unit="pdf"):
        label = scan_pdf(pdf_path)
        if label is None:
            continue

        if dry_run:
            action = "would remove page 1"
        else:
            try:
                remove_first_page(pdf_path)
                action = "REMOVED page 1 (original trashed)"
            except Exception as e:
                action = f"ERROR: {e}"

        results.append((label, pdf_path, action))

    # Summary
    print(f"\n{'=' * 60}")
    print(f"SUMMARY: {len(results)} cover pages detected\n")

    by_label: dict[str, int] = {}
    for label, _, _ in results:
        by_label[label] = by_label.get(label, 0) + 1

    for label in sorted(by_label, key=lambda k: -by_label[k]):
        print(f"  {label:25s} {by_label[label]:3d}")

    if dry_run and results:
        print("\nGenerating preview ...")
        preview_path = generate_preview_html(results, storage)
        print(f"Preview saved to {preview_path}")
        webbrowser.open(preview_path.as_uri())
        print("Re-run with --apply to remove these cover pages.")


if __name__ == "__main__":
    main()
