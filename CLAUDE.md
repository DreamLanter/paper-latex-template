# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Overview

This repository contains a reusable Chinese academic LaTeX template (`paper-latex-template/`), a full paper built on that template (`causal-tree-crdt-latex/`), and a Python 3 reference implementation + reproducible experiment suite (`causal-tree-crdt-latex/experiments/`) for the Causal Tree CRDT paper.

## Common Commands

### Building LaTeX Documents

Both `paper-latex-template/` and `causal-tree-crdt-latex/` **require XeLaTeX + Biber** (`pdfLaTeX` is explicitly rejected by `youthpaper.cls` via `\ifXeTeX`). Always run build commands from inside the target document directory so `latexmkrc` and relative paths (`youthpaper.cls`, `references.bib`, `figures/`) resolve properly:

```bash
# Recommended one-step build (reads local latexmkrc: $pdf_mode = 5, xelatex + biber)
cd paper-latex-template && latexmk main.tex
cd causal-tree-crdt-latex && latexmk main.tex

# Force full rebuild
latexmk -g main.tex

# Manual build sequence
xelatex main.tex && biber main && xelatex main.tex && xelatex main.tex

# Clean intermediate build files while keeping main.pdf (which is tracked in git)
latexmk -c main.tex

# Full clean including main.pdf
latexmk -C main.tex
```

Note on fonts: `youthpaper.cls` defaults to `auto` font resolution—native Windows fonts first, then `/mnt/c/Windows/Fonts/simsun.ttc` (WSL), then TeX Live `Fandol` + `TeX Gyre Termes`—avoiding `mktextfm` bitmap lookups on Linux. Pass `winfonts` or `fandolfonts` to `\documentclass[...]{youthpaper}` to force a specific font set.

### Running the Python Reference Implementation & Experiments

`causal-tree-crdt-latex/experiments/` uses Python 3 standard library only (tested with Python 3.13.5; no `pytest`, linter, or third-party dependencies are configured).

```bash
# Run the full verification & benchmark suite (overwrites causal-tree-crdt-latex/experiments/results.json)
python3 causal-tree-crdt-latex/experiments/run_experiments.py

# Run a single verification or benchmark workload without executing the whole suite
PYTHONPATH=causal-tree-crdt-latex/experiments python3 -c "import run_experiments; print(run_experiments.verify_minimal_counterexamples())"
PYTHONPATH=causal-tree-crdt-latex/experiments python3 -c "import run_experiments; print(run_experiments.run_convergence_fuzz_suite())"
PYTHONPATH=causal-tree-crdt-latex/experiments python3 -c "import run_experiments; print(run_experiments.run_scaling_benchmarks())"
PYTHONPATH=causal-tree-crdt-latex/experiments python3 -c "import run_experiments; print(run_experiments.run_serialization_and_tombstone_study())"
```

Note: `run_scaling_benchmarks()` executes the unindexed `O(W^2)` baseline merge up to `W = 4402` (~20 s per replicate at the largest size), so prefer invoking `verify_minimal_counterexamples()` or `run_convergence_fuzz_suite()` for fast validation during development.

## Architecture & Key Coupling

### 1. Shared Document Class (`youthpaper.cls` and `latexmkrc`)

`paper-latex-template/youthpaper.cls` and `causal-tree-crdt-latex/youthpaper.cls` (as well as both `latexmkrc` files) are **copied independently rather than symlinked**. Edits to the document class in one directory do not propagate to the other unless explicitly synced.

Key behaviors of `youthpaper.cls` (built on `ctexart` with `zihao=5,UTF8`):
- **Class options**: `zerointro` (default, numbers sections starting at `0 引言`) vs `oneintro`; `notoc` (default) vs `toc`; `refcenter` (default) vs `refleft`; `nobibdoi` (default) vs `bibdoi`; `winfonts` / `fandolfonts`.
- **Page & typography layout**: A4 geometry with `top=2.54cm`, `left=3.17cm`, `right=3.17cm`, `bottom=2.25cm`, `footskip=0.50cm` (keeps footer baseline at `1.75cm` from bottom without overlapping body text), `linespread{1.2381}` (`15.60pt` baseline matching the Word spec's `312 dxa` grid), and `fancyhdr` running header with thin-thick double rule.
- **Metadata & content macros**: `\paperrunningheader`, `\papertitle`, `\paperauthor`, `\paperaffiliation`, `\makepapertitle`, `cnabstract`, `\cnkeywords`, optional `\makeclcline` / `\makeenfrontmatter` / `enabstract` / `\enkeywords`, `\makepapertoc`, `yptablebody` + `\tablenote` / `\tablesource`, math operator `\st` (`s.t.`), and `\appendix` (switches section/figure/table/equation numbering to `附录 A`, `表 A1`, `图 A1`, `(A1)`).
- **Bibliography**: Configured via `biblatex` (`style=gb7714-2015, gbnamefmt=lowercase, gbalign=left, gbpub=false, maxbibnames=3, minbibnames=3`) with compacted English initials (`\bibinitdelim` emptied), italicized *et al.*, `\cite`/`\upcite`/`\supercite` for superscript `[N]`, and `\parencite`/`\inlinecite` for inline `[N]`.

### 2. Paper-to-Experiment Coupling (`causal-tree-crdt-latex/`)

- `causal-tree-crdt-latex/main.tex` extends `youthpaper` with `amsthm`, `algorithm2e`, `pgfplots`, and `xcolor`.
- `experiments/causal_tree.py` is the executable counterpart of the algorithms and invariants in `main.tex`:
  - `SiteIndex` (`(clock, uuid)` total order, control site `0`, cross-revision remapping).
  - `Weave` (local insertion `insert_local`, linear baseline merge `integrate_baseline`, indexed binary-lifting LCA merge `integrate_indexed`, and 6-invariant `validate()`).
  - `CausalTree` (combining `SiteIndex` + `Weave`, cross-revision absolute weft superset check) and `CausalTreeString` (visibility cache, `O(1)` index-to-atom and `O(V)` atom-to-index lookup, anchor + chain + tombstone edits).
  - Three wire encoders (`encode_unmapped_uuid_fixed`, `encode_mapped_fixed`, `encode_compact_varint`/`decode_compact_varint`).
- **Manual sync requirement**: Quantitative results in `causal-tree-crdt-latex/main.tex` (Section 3.4 counterexamples, `tab:fuzz-results`, `fig:perf-scaling`, `tab:encoding-size`, and `fig:tombstone-churn`) are transcribed from `experiments/results.json`, not imported automatically. After changing `causal_tree.py` or `run_experiments.py`, re-run `run_experiments.py`, update the tables/`pgfplots` coordinates in `main.tex`, and recompile `main.pdf`.
- `.gitignore` excludes intermediate LaTeX build artifacts (`*.aux`, `*.bbl`, `*.bcf`, `*.log`, `*.xdv`, etc.), while `main.pdf` in both directories and `experiments/results.json` are committed to git.
