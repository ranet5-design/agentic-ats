# Model card: layout-parser-pymupdf

| Field | Value |
|---|---|
| Version | pymupdf-1.x |
| Task | document_parsing |
| Licence | AGPL-3.0 |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Ingestion module owner (Agentic ATS team) |

## What it does
Extracts text blocks with bounding boxes, font size and colour from digital PDFs (PyMuPDF) and paragraphs/tables from DOCX (python-docx); orders blocks column-aware (detects a left sidebar); separates hidden text (white or <3pt); detects sections, dates, degree, contact fields and attaches span/page/bbox/confidence to each.

## Training data
Rule-based; no training data. Section aliases and regexes were written against public resume conventions and checked on resumes outside the golden set.

## Evaluation
Golden set of 50 resumes: name 1.00, email 1.00, phone 1.00, years (±0.25) 1.00, degree 1.00, grad year 1.00, positions 1.00, section set 0.82, section order 0.82. p95 parse time: {"pdf": 13.7, "docx": 256.4, "scan": 9833.1} ms.

## Known limits
Date ranges must look like 'Mon YYYY - Mon YYYY/Present'; non-English resumes, tables-as-images, and creative layouts (multi-column beyond a sidebar) are not handled; section order differs from visual order on two-column PDFs (sidebar read last, by design).

_Generated from eval/results/summary.json (2026-11-27T02:16:27). Live p95 latency: GET /api/v1/models._
