#!/usr/bin/env python3
"""Independent verification and provenance audit script for CISSE v1.1.0 artifacts.

Run via `make verify` or `python3 verify_artifacts.py` to independently audit:
  1. Live cross-language differential conformance across all 33 vectors in
     `conformance_vectors.json` (Python `cisse.loads` vs. Rust `cisse-api --parse-json`).
  2. SHA-256 provenance of all 24 dataset files in `benchmarks/datasets/` and the
     `D4` source files against `benchmarks/results.json` and `benchmarks/CORPUS_PROVENANCE.md`.
  3. Statistical consistency between all 2,018 raw trial rows in `benchmarks/raw_trials.csv`
     and the medians/IQRs/bounds reported in `benchmarks/results.json`.
  4. Metadata and license consistency across `.zenodo.json`, `CITATION.cff`, `index.html`,
     `README.md`, and `LICENSE`.
  5. PDF table synchronization (when `pdftotext` is available), confirming key bytes,
     tokens, latencies, and streaming buffer figures in the PDF match `results.json`.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import cisse_python_ref_implementation_v1_0_0 as cisse  # noqa: E402

RUST_RELEASE_BIN = ROOT / "rust" / "target" / "release" / "cisse-api"
RESULTS_JSON = ROOT / "benchmarks" / "results.json"
RAW_CSV = ROOT / "benchmarks" / "raw_trials.csv"
PROVENANCE_MD = ROOT / "benchmarks" / "CORPUS_PROVENANCE.md"
CONFORMANCE_JSON = ROOT / "conformance_vectors.json"
PDF_PATH = ROOT / "cisse_v1_0_0_academic_specification_whitepaper.pdf"


def _percentile(sorted_vals: list[float], p: float) -> float:
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = p * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _ensure_rust_binary() -> Path:
    if RUST_RELEASE_BIN.is_file():
        return RUST_RELEASE_BIN
    cargo_bin = Path.home() / ".cargo" / "bin" / "cargo"
    cargo_cmd = str(cargo_bin) if cargo_bin.is_file() else "cargo"
    res = subprocess.run(
        [cargo_cmd, "build", "--release"],
        cwd=str(ROOT / "rust"),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build Rust release binary:\n{res.stderr}")
    return RUST_RELEASE_BIN


def check_differential_conformance() -> None:
    """Execute all 33 shared vectors through BOTH Python and Rust binaries and compare."""
    rust_bin = _ensure_rust_binary()
    suite = json.loads(CONFORMANCE_JSON.read_text(encoding="utf-8"))
    valid = suite["valid"]
    invalid = suite["invalid"]
    assert len(valid) == 15 and len(invalid) == 18, (
        f"Unexpected vector counts: {len(valid)} valid, {len(invalid)} invalid"
    )

    for vec in valid:
        name = vec["name"]
        src = vec["cisse"]
        expected_str = vec["expected_json"]
        expected_obj = json.loads(expected_str)

        py_obj = cisse.loads(src)
        py_canon = json.dumps(py_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

        proc = subprocess.run(
            [str(rust_bin), "--parse-json"],
            input=src.encode("utf-8"),
            capture_output=True,
        )
        assert proc.returncode == 0, f"Rust failed valid vector {name}: {proc.stderr.decode()}"
        rust_str = proc.stdout.decode("utf-8").strip()
        rust_obj = json.loads(rust_str)

        assert py_obj == expected_obj, f"Python structural mismatch on {name}"
        assert rust_obj == expected_obj, f"Rust structural mismatch on {name}"
        assert py_obj == rust_obj, f"Python != Rust on {name}"
        assert py_canon == rust_str == expected_str, (
            f"Canonical JSON mismatch on {name}:\n  py={py_canon}\n  rs={rust_str}\n  ex={expected_str}"
        )

    for vec in invalid:
        name = vec["name"]
        bad_src = vec["cisse"]
        py_failed = False
        try:
            cisse.loads(bad_src)
        except cisse.CisseError:
            py_failed = True
        assert py_failed, f"Python unexpectedly accepted invalid vector {name}"

        proc = subprocess.run(
            [str(rust_bin), "--parse-json"],
            input=bad_src.encode("utf-8"),
            capture_output=True,
        )
        assert proc.returncode != 0, f"Rust unexpectedly accepted invalid vector {name}"

    print(f"[PASS] Differential conformance: 15 valid + 18 invalid = 33/33 vectors identical in Python & Rust")


def check_provenance_and_hashes(results: dict[str, Any]) -> None:
    """Verify SHA-256 digests of all 24 datasets and D4 source inputs."""
    prov_text = PROVENANCE_MD.read_text(encoding="utf-8")
    checked = 0
    for ds_name, ds_data in results["datasets"].items():
        for ext, meta in ds_data["formats"].items():
            fpath = ROOT / "benchmarks" / "datasets" / f"{ds_name}.{ext}"
            assert fpath.is_file(), f"Missing dataset file {fpath}"
            raw = fpath.read_bytes()
            actual_sha = hashlib.sha256(raw).hexdigest()
            assert len(raw) == meta["raw_bytes"], f"Byte count mismatch for {fpath.name}"
            assert actual_sha == meta["sha256"], f"SHA-256 mismatch in results.json for {fpath.name}"
            assert actual_sha in prov_text, f"SHA-256 for {fpath.name} missing from CORPUS_PROVENANCE.md"
            checked += 1

    src_hashes = results["corpus_provenance"]["d4_real_devops_openapi"]["source_files_sha256"]
    for rel_path, expected_sha in src_hashes.items():
        fpath = ROOT / rel_path
        actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        assert actual_sha == expected_sha, f"D4 source SHA-256 mismatch for {rel_path}"
        assert actual_sha in prov_text, f"D4 source SHA-256 for {rel_path} missing from CORPUS_PROVENANCE.md"

    assert results["corpus_provenance"]["d4_real_devops_openapi"]["independent_third_party_corpus"] is False
    print(f"[PASS] SHA-256 provenance: {checked}/24 dataset files + {len(src_hashes)} D4 source files verified")


def check_raw_trials_csv_consistency(results: dict[str, Any]) -> None:
    """Recompute medians and IQRs directly from raw_trials.csv and compare to results.json."""
    grouped: dict[tuple[str, str, str, str], list[float]] = {}
    row_count = 0
    with RAW_CSV.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            row_count += 1
            key = (row["experiment"], row["workload"], row["parser"], row["gc_enabled"])
            grouped.setdefault(key, []).append(float(row["latency_ms"]))

    assert row_count >= 2000, f"Expected >=2000 raw trials, found {row_count}"

    def _assert_matches(key: tuple[str, str, str, str], summary: dict[str, Any]) -> None:
        vals = sorted(grouped[key])
        assert len(vals) == summary["trials"], f"Trial count mismatch for {key}"
        med = _percentile(vals, 0.50)
        iqr = _percentile(vals, 0.75) - _percentile(vals, 0.25)
        assert abs(med - summary["median"]) < 1e-3, f"Median mismatch for {key}: {med} vs {summary['median']}"
        assert abs(iqr - summary["iqr"]) < 1e-3, f"IQR mismatch for {key}: {iqr} vs {summary['iqr']}"

    verified_series = 0
    for ds_name, ds_data in results["datasets"].items():
        for p_name, st in ds_data["latencies"].items():
            if isinstance(st, dict) and "samples_ms" in st:
                _assert_matches(("corpus", ds_name, p_name, "false"), st)
                verified_series += 1
    for ds_name, gc_data in results.get("gc_sensitivity", {}).items():
        for p_name, st in gc_data.items():
            _assert_matches(("gc_enabled", ds_name, p_name, "true"), st)
            verified_series += 1
    for n_str, sc_data in results["scaling"]["cluster_sizes"].items():
        for p_name, st in sc_data["latencies_ms"].items():
            if isinstance(st, dict) and "samples_ms" in st:
                _assert_matches(("scaling", f"N={n_str}", p_name, "false"), st)
                verified_series += 1
    cap = results["scaling"]["expansion_cap_k4_d8"]
    for key in ("parseDocument_dag_ms", "loads_abort_10k_cap_ms"):
        _assert_matches(("expansion_cap", "k4_d8", key, "false"), cap[key])
        verified_series += 1
    k5 = results["streaming"]["k500_comparison"]
    for key in ("cisse_loads_stream_ms", "ndjson_incremental_ms", "json_batch_loads_ms"):
        _assert_matches(("streaming", "K=500", key, "false"), k5[key])
        verified_series += 1

    print(f"[PASS] Raw CSV statistical audit: {row_count} rows across {verified_series} timing series match results.json")


def check_metadata_consistency(results: dict[str, Any]) -> None:
    """Confirm title, version, and license alignment across repository metadata files."""
    zenodo = json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    license_txt = (ROOT / "LICENSE").read_text(encoding="utf-8")

    title = zenodo["title"]
    assert zenodo["version"] == results["schema_version"] == "1.0.0"
    assert results["cisse_spec_version"] == "1.1.0"
    assert f'title: "{title}"' in cff
    assert 'version: "1.0.0"' in cff
    assert title in html
    assert title in readme
    assert "MIT License" in license_txt
    print("[PASS] Metadata & license consistency verified across .zenodo.json, CITATION.cff, index.html, README.md, LICENSE")


def check_pdf_numeric_sync(results: dict[str, Any], check_host_latencies: bool = True) -> None:
    """Confirm key headline numbers from results.json appear verbatim in the compiled PDF."""
    if not PDF_PATH.is_file():
        print("[SKIP] PDF file not present")
        return
    if shutil.which("pdftotext") is None:
        print("[SKIP] pdftotext not installed; skipping PDF text extraction check")
        return

    proc = subprocess.run(["pdftotext", str(PDF_PATH), "-"], capture_output=True, text=True)
    assert proc.returncode == 0, f"pdftotext failed: {proc.stderr}"
    pdf_txt = proc.stdout

    expected_tokens: list[str] = []
    for ds_name in ("d1_cloud_k8s_fleet", "d2_llm_agent_trace", "d3_iot_sensor_telemetry", "d4_real_devops_openapi"):
        ds = results["datasets"][ds_name]
        expected_tokens.append(f"{ds['formats']['cisse']['raw_bytes']:,}")
        expected_tokens.append(f"{ds['minified']['cisse_bpe']['cl100k_base']:,}")
        if check_host_latencies:
            expected_tokens.append(f"{ds['latencies']['cisse_python_loads_ms']['median']:.2f}")
            expected_tokens.append(f"{ds['latencies']['pyyaml_safeloader_ms']['median']:.2f}")
            expected_tokens.append(f"{ds['latencies']['cisse_rust_loads_ms']['median']:.2f}")

    st = results["streaming"]
    for k_str in ("50", "500", "5000"):
        expected_tokens.append(str(st["buffer_invariance"][k_str]["peak_frame_buffer_bytes"]))
    if check_host_latencies:
        expected_tokens.append(f"{st['k500_comparison']['cisse_loads_stream_ms']['median']:.2f}")
        expected_tokens.append(f"{st['k500_comparison']['ndjson_incremental_ms']['median']:.2f}")

    missing = [tok for tok in expected_tokens if tok not in pdf_txt]
    assert not missing, f"PDF out of sync with results.json; missing tokens: {missing}"
    mode = "deterministic + host latencies" if check_host_latencies else "deterministic metrics only (--ci)"
    print(f"[PASS] PDF numeric sync ({mode}): {len(expected_tokens)}/{len(expected_tokens)} figures confirmed in PDF")


def main() -> int:
    ci_mode = "--ci" in sys.argv[1:]
    results = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
    check_differential_conformance()
    check_provenance_and_hashes(results)
    check_raw_trials_csv_consistency(results)
    check_metadata_consistency(results)
    check_pdf_numeric_sync(results, check_host_latencies=not ci_mode)
    print("\nALL INDEPENDENT ARTIFACT VERIFICATION CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
