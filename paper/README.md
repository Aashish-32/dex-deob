# Paper

`dex-deob-paper.pdf` is a paper-style write-up of the evaluation (IEEE conference format).

| File | What it is |
|---|---|
| `main.tex` | LaTeX source |
| `figures.py` | draws every figure in `fig/` from the numbers in `docs/` |
| `IEEEtran.cls` | IEEE template (V1.8b, from CTAN) |

Every number comes from `docs/RESULTS.md`, `docs/model_comparison.md`,
`docs/cluster_ci.md` and `docs/baseline.md`.

Build:

```bash
python figures.py fig
pdflatex main.tex && pdflatex main.tex
```
