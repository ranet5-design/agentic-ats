"""Create blank relevance-labelling sheets for two human annotators.

    python eval/make_label_sheet.py          # after python eval/run_eval.py has produced eval/results/qrels.tsv

Writes eval/labels/human_A.tsv and human_B.tsv with every pooled (query, resume) pair in a different random
order per annotator and NO system scores or ranks (to avoid anchoring). Each annotator fills the 'grade'
column independently:  3 = strong match, 2 = good match, 1 = partial, 0 = not relevant.
When both files are complete, re-run eval/run_eval.py: it detects them and uses the human labels.
"""
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
src = ROOT / "eval" / "results" / "qrels.tsv"
out = ROOT / "eval" / "labels"
out.mkdir(parents=True, exist_ok=True)
rows = list(csv.DictReader(open(src, encoding="utf-8"), delimiter="\t"))
for who, seed in (("A", 1), ("B", 2)):
    rs = rows[:]
    random.Random(seed).shuffle(rs)
    with open(out / f"human_{who}.tsv.template", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["qid", "candidate_id", "resume_file_hint", "grade"])
        for r in rs:
            w.writerow([r["qid"], r["candidate_id"], f"data/resumes/{r['candidate_id']}_*", ""])
print(f"wrote {len(rows)} pairs per annotator to {out} (rename *.template to .tsv once filled in)")
