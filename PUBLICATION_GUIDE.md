# CISSE v1.1.0 Publication & Archival Guide

**Author:** Dr. Ing. Antimbé O. Djiguiba (`infracloud@sysetele.com`)
**Co-Authors:** Ing. B. Y. Mallet, Ing. L. K. Konaté
**Institution:** Sysetele / Adypappi Research & Development, Paris-Saclay, France
**Document:** `cisse_v1_0_0_academic_specification_whitepaper.pdf` (Manuscript `v1.0.0`, CISSE Specification `v1.1.0`, 19 pages)

---

## Executive Summary

This guide outlines the publication and archival steps for:

> **"CISSE v1.1.0: Design, Parsing Complexity, and Empirical Evaluation of a Compact Textual Data Format"**

---

## Pathway 1: Permanent DOI & Indexing via Zenodo

Zenodo (operated by CERN) mints citable Digital Object Identifiers (**DOI**) harvested by Google Scholar, OpenAIRE, and DataCite.

### Deposit Steps

1. Go to [https://zenodo.org/deposit/new](https://zenodo.org/deposit/new) (or use the local automation script with `.zenodo.json`).
2. Upload `cisse_v1_0_0_academic_specification_whitepaper.pdf`.
3. Fill in metadata from `.zenodo.json`:
   - **Resource type:** `Publication` > `Preprint`
   - **Title:** `CISSE v1.1.0: Design, Parsing Complexity, and Empirical Evaluation of a Compact Textual Data Format`
   - **Version:** `1.0.0`
   - **Authors:** `Djiguiba, Antimbé O.`; `Mallet, B. Y.`; `Konaté, L. K.` (*Sysetele / Adypappi Research & Development, Paris-Saclay, France*)
   - **License:** `Creative Commons Attribution 4.0 International (CC-BY-4.0)`
   - **Related identifiers:** `https://github.com/adypappi/cisse` (`isSupplementTo`)
4. Save and publish to mint the permanent DOI.

---

## Pathway 2: Preprint Submission to arXiv

- **Subject Classifications:**
  - **Primary:** `cs.PL` (Programming Languages) or `cs.SE` (Software Engineering)
  - **Cross-List:** `cs.SE` / `cs.PL` / `cs.AI`
- **Source Package:** Prepare a `.tar.gz` archive containing `cisse_v1_0_0_academic_specification_whitepaper.tex` and `figures/*.pdf`.

---

## Pathway 3: GitHub Pages & Google Scholar Metadata

Activate **Settings > Pages > Branch: `main` / root** on `https://github.com/adypappi/cisse` so `index.html` is served at `https://adypappi.github.io/cisse/`. Highwire Press and Dublin Core metadata tags are already embedded in `index.html`:

```html
<meta name="citation_title" content="CISSE v1.1.0: Design, Parsing Complexity, and Empirical Evaluation of a Compact Textual Data Format">
<meta name="citation_author" content="Djiguiba, Antimbé O.">
<meta name="citation_publication_date" content="2026/12/30">
<meta name="citation_pdf_url" content="https://adypappi.github.io/cisse/cisse_v1_0_0_academic_specification_whitepaper.pdf">
```

---

## Pathway 4: Suitable Peer-Reviewed Venues

| Venue | Publisher | Scope Fit |
|---|---|---|
| **Software: Practice and Experience (SPE)** | Wiley | Practical language designs, parser implementations, empirical comparisons |
| **Journal of Systems and Software (JSS)** | Elsevier | Empirical evaluations, benchmark methodology, systems tooling |
| **Science of Computer Programming (SCP)** | Elsevier | Language specifications, conformance suites, reference implementations |
| **ACM SIGPLAN SLE** | ACM | Software language engineering, grammars, parsing and tooling |

---

## Ready-to-Use Citation Blocks

### BibTeX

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

### APA 7th Edition

> Djiguiba, A. O., Mallet, B. Y., & Konaté, L. K. (2026). CISSE v1.1.0: Design, Parsing Complexity, and Empirical Evaluation of a Compact Textual Data Format. Sysetele / Adypappi Research & Development. https://github.com/adypappi/cisse

---

## Prepared Artifacts in Repository

1. **`cisse_v1_0_0_academic_specification_whitepaper.pdf`**: 19-page technical report compiled with LuaLaTeX (`0` errors, `0` overfull warnings).
2. **`benchmarks/results.json` & `benchmarks/raw_trials.csv`**: Full statistical summary and all 2,018 raw trial observations.
3. **`benchmarks/CORPUS_PROVENANCE.md`**: Environment specs, corpus origins, licenses, and SHA-256 digests.
4. **`index.html`**, **`.zenodo.json`**, **`CITATION.cff`**: Synchronized archival and citation metadata.
5. **`cisse_ai.py`** & **`ai_agent_example.py`**: Tested GBNF grammar and incremental frame reader.
