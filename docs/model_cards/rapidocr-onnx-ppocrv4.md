# Model card: rapidocr-onnx-ppocrv4

| Field | Value |
|---|---|
| Version | PP-OCRv4 (rapidocr 1.3) |
| Task | ocr |
| Licence | Apache-2.0 |
| Runtime | local/onnx |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Ingestion module owner (Agentic ATS team) |

## What it does
OCR fallback for pages without a text layer (scanned resumes). PP-OCRv4 detection + recognition run through ONNX Runtime on CPU, followed by unigram word-segmentation to restore dropped spaces (app/parsing/ocr_fix.py).

## Training data
Pretrained by PaddleOCR on public multilingual OCR datasets (see PaddleOCR model zoo). Not fine-tuned. The spacing-repair lexicon is built from non-golden digital resumes and the job descriptions only.

## Evaluation
Scans in the golden set (n=10): {"name": 1.0, "email": 1.0, "phone": 1.0, "years_experience(+/-0.25)": 1.0, "degree": 1.0, "grad_year": 1.0, "positions": 1.0, "sections(set)": 1.0, "sections(order)": 1.0}. p95 OCR parse time 4704.6 ms per resume.

## Known limits
Slow relative to text extraction (seconds per page on CPU); occasional character confusions (e.g. 'lslamabad'); handwriting and very low-resolution scans untested; spacing repair can mis-split rare proper nouns.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._
