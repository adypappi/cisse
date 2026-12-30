# CISSE v1.1.0: Design, Parsing Complexity, and Empirical Evaluation of a Compact Textual Data Format

CISSE (*Comprehensive Intuitive Simple Structured Exchange*) is a textual data format with standard-library Python and Rust parsers, built-in resource limits, and acyclic block references (`#@id`). It targets operator-edited manifests, security policies, and structured text payloads where comments, calendar dates, explicit `null`, and reusable blocks are needed without adopting a full YAML loader.

## Repository Layout

- **Python 3.12 Reference Module** ([`cisse_python_ref_implementation_v1_0_0.py`](cisse_python_ref_implementation_v1_0_0.py) — **884 core SLOC** / 1,108 lines + embedded examples; filename retained from `v1.0.0` for import compatibility):
  - Standard library only; ten scalar types (`DGT`, `CHR`, `BLN`, `INT`, `RL`, `DT`, `TST`, `WD`, `STR`, `NUL`), `#` and `//` comments, `,` or `|` separators, typed arrays (`INT{...}`, `RL{...}`), and acyclic `#@id` references.
  - `SecurityPolicy` enforcing `maxBytes`, `maxDepth`, `maxItems`, `maxStringBytes`, `maxExpandedNodes`, duplicate-key rejection, and materialization-time `ProjectionBudget`.
  - Projection helpers `to_json(data)` and `to_hocon(data)`.
- **Safe Rust Crate & OpenAPI v3.0.3 Service** ([`rust/`](rust/) — `cisse_rs`, `#![forbid(unsafe_code)]`, **1,773 core SLOC** + 444 HTTP/CLI SLOC, standard library only):
  - Library API (`loads`, `loads_bytes`, `dumps`), `--bench` harness, and minimal blocking HTTP/1.1 service (`cisse-api`) exposing `rust/openapi_v3.yaml` with explicit fixed-length request framing (`431`/`501`/`411`/`400`/`413`).
- **LLM Tooling** ([`cisse_ai.py`](cisse_ai.py) — **649 SLOC**, [`ai_agent_example.py`](ai_agent_example.py)):
  - Complete general CISSE v1.1.0 GBNF grammar (`CISSE_GBNF_GRAMMAR`, verified for non-terminal closure in `test_cisse_ai.py`) and fixed-schema `LL(1)` GBNF generator (`CisseAIGrammar.build_entity_gbnf`).
  - Incremental frame reader (`StreamingCisseParser` / `loads_stream`) holding peak working buffer memory at $\Theta(B_{\max} + B_{\text{defs}})$ with `CisseError` propagation.
- **Conformance Suite & Empirical Artifacts**:
  - [`conformance_vectors.json`](conformance_vectors.json): 33 shared valid and adversarial test vectors loaded and executed directly from the same JSON file by both `test_cisse.py` and `rust/tests/cisse_tests.rs`, plus live cross-language differential verification via [`verify_artifacts.py`](verify_artifacts.py) (enforced on CI via `.github/workflows/ci.yml`).
  - [`benchmarks/`](benchmarks/): Benchmark harness ([`run_benchmarks.py`](benchmarks/run_benchmarks.py)), full statistical report ([`results.json`](benchmarks/results.json)), all **2,018 raw trial observations** ([`raw_trials.csv`](benchmarks/raw_trials.csv)), and provenance/SHA-256 manifest ([`CORPUS_PROVENANCE.md`](benchmarks/CORPUS_PROVENANCE.md)) across `D1`–`D3` (synthetic), `D4` (author-curated in-repository OpenAPI + DevSecOps bundle; not an external third-party dataset), cluster scaling ($N \in \{20, 100, 500\}$), `tracemalloc` heap profiling, GC-enabled sensitivity checks, $k=4, d=8$ amplification cap checks, and streaming vs. NDJSON benchmarks.
  - [`cisse_v1_0_0_academic_specification_whitepaper.pdf`](cisse_v1_0_0_academic_specification_whitepaper.pdf): Technical report (**Manuscript v1.0.0**, specifying **CISSE v1.1.0**, 19 pages).
  - [`figures/`](figures/): Data-driven vector `.svg` and `.pdf` diagrams generated directly from `benchmarks/results.json`.

## Summary of Empirical Findings (and Trade-Offs)

All figures below come from [`benchmarks/results.json`](benchmarks/results.json) (Intel Core i5-8365U, Linux 6.12.95, Python 3.12.13, `rustc` 1.94.0, `PyYAML` 6.0.3, `pyhocon` 0.3.63, `tiktoken` 0.14.0):

- **Where CISSE helps:** On factored manifests (`D1`), `#@id` reuse reduces minified UTF-8 bytes by `45.9%` and offline `tiktoken cl100k_base` tokens by `40.4%` over minified JSON. In pure Python, `cisse.loads()` runs `4.8x`–`6.2x` faster than `PyYAML SafeLoader` and `29.2x`–`41.6x` faster than `pyhocon` with `2.8x`–`3.6x` lower transient parse peak memory (`tracemalloc`).
- **Where existing formats win:** On unfactored flat payloads (`D2`–`D4`), minified CISSE is near BPE token parity with minified JSON (`-2.1%` to `+4.1%` depending on explicit tags), pure-Python `tomllib` parses `1.8x`–`2.0x` faster than `cisse.loads()`, C `json.loads()` runs `26x`–`57x` faster than pure-Python CISSE (and `2.9x`–`4.4x` faster than Rust `cisse_rs`), `PyYAML` retains less post-parse heap on anchored documents due to shared mutable dicts, and incremental C NDJSON uses `60x` less CPU time than pure-Python `loads_stream` (`4.5` vs. `269.4 µs`/frame).

## Quick Start

```bash
make test        # Run 24 Python tests and 7 Rust tests (both executing conformance_vectors.json directly)
make bench       # Regenerate D1-D4 datasets and run full statistical benchmarks -> results.json & raw_trials.csv
make verify      # Independent audit: 33/33 Python-vs-Rust differential check, SHA-256 provenance, CSV stats, PDF sync
make figures     # Render data-driven vector .svg/.pdf figures from benchmarks/results.json
make whitepaper  # Compile the 19-page technical report PDF via LuaLaTeX (requires .tex source)
make doc         # Render Python pydoc and build Rust API docs
make clean       # Clean Python caches and Rust build artifacts
```

## Citation

```bibtex
@article{djiguiba2026cisse,
  title       = {CISSE v1.1.0: Design, Parsing Complexity, and Empirical Evaluation of a Compact Textual Data Format},
  author      = {Djiguiba, Antimb{\'e} O. and Mallet, B. Y. and Konat{\'e}, L. K.},
  journal     = {Sysetele / Adypappi Research Technical Report},
  year        = {2026},
  month       = {December},
  url         = {https://github.com/adypappi/cisse},
  institution = {Sysetele / Adypappi Research \& Development, Paris-Saclay, France}
}
```
