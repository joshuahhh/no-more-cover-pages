# no-more-cover-pages

Detects and removes service-added cover pages from PDFs in your [Zotero](https://www.zotero.org/) library.

Catches cover pages from: ResearchGate, HAL, JSTOR, ACM Digital Library, Taylor & Francis, eScholarship, and Project MUSE.

PRs welcome to add more (but provide examples for testing plz!).

## Usage

```
uvx no-more-cover-pages
```

(You need [uv](https://docs.astral.sh/uv/getting-started/installation/).)

This runs a **dry run** by default — it scans `~/Zotero/storage/`, reports what it finds, and opens an HTML preview with thumbnails of every first page it wants to remove. No files are modified.

To actually remove the cover pages (originals are sent to system Trash):

```
uvx no-more-cover-pages --apply
```

Custom storage path:

```
uvx no-more-cover-pages --storage /path/to/zotero/storage
```
