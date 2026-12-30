# CISSE v1.1.0 Benchmark Corpus Provenance & Experimental Manifest

**Manuscript Version:** `v1.0.0` (CISSE Wire Specification `v1.1.0`)
**Statistical Summary & Environment JSON:** [`benchmarks/results.json`](results.json)
**Raw Trial Observations (2,018 rows):** [`benchmarks/raw_trials.csv`](raw_trials.csv)
**Generator & Harness:** [`benchmarks/run_benchmarks.py`](run_benchmarks.py) (`make bench`)

---

## 1. Execution Environment & Statistical Protocol

| Component | Exact Value |
|---|---|
| Host CPU | `Intel(R) Core(TM) i5-8365U CPU @ 1.60GHz` (8 logical cores) |
| Host Memory | `15.29 GiB` RAM |
| Operating System | `Linux-6.12.95+deb12-amd64-x86_64-with-glibc2.36` |
| Python Runtime | `3.12.13` |
| Rust Compiler | `rustc 1.94.0 (4a4ef493e 2026-03-02)` (`--release`) |
| `PyYAML` | `6.0.3` (`SafeLoader` & C `LibYAML` `CSafeLoader`) |
| `pyhocon` | `0.3.63` |
| `tiktoken` | `0.14.0` (`cl100k_base` & `o200k_base`) |
| Timing Protocol | `31` measured trials after `5` warm-ups on `D1`–`D4` (`15`/`3` for `pyhocon`); `21`/`4` on scaling, cap, and streaming; medians + IQR (`p75 - p25`); non-parametric 95% bootstrap CIs (`2,000` resamples, seed `42`); GC-enabled sensitivity check on `D1` and `D4`; `tracemalloc` peak/retained heap profiling. |

---

## 2. Corpus Origins, Licenses, and Conversion Rules

| Corpus | Category | Origin & Source Artifacts | License | Conversion & Equivalence Notes |
|---|---|---|---|---|
| **`D1`** (`d1_cloud_k8s_fleet.*`) | Parametric synthetic | `build_d1_cloud_k8s_fleet(100)` in `benchmarks/run_benchmarks.py` | MIT | 100 workloads sharing 3 templates via `#@id` (CISSE), inline `&`/`*` anchors (YAML), `${templates.*}` (HOCON), or inlined trees (JSON/TOML/XML). TOML omits `1` `null` (`bastion_proxy`); YAML & TOML allocate `1` native `datetime`. |
| **`D2`** (`d2_llm_agent_trace.*`) | Parametric synthetic | `build_d2_llm_agent_trace(100)` in `benchmarks/run_benchmarks.py` | MIT | 100 string-heavy agent turns with escaped quotes and zero block reuse. TOML omits `96` `null` fields (`fallback_session` + 95 `error: null`); YAML & TOML allocate `100` native `datetime` objects. |
| **`D3`** (`d3_iot_sensor_telemetry.*`) | Parametric synthetic | `build_d3_iot_sensor_telemetry(120)` in `benchmarks/run_benchmarks.py` | MIT | 120 LoRaWAN sensor packets with zero block reuse and `0` `null` fields. CISSE tags `WD:`, `RL{...}`, `INT{...}`; YAML & TOML allocate `120` native `datetime` objects. |
| **`D4`** (`d4_real_devops_openapi.*`) | Author-curated in-repository bundle (`independent_third_party_corpus: false`, zero loop repetition) | Assembled directly from [`rust/openapi_v3.yaml`](../rust/openapi_v3.yaml) and the 5 distinct DevSecOps examples `cisseExamples[8..12]` in [`cisse_python_ref_implementation_v1_0_0.py`](../cisse_python_ref_implementation_v1_0_0.py) — **not** collected from external third-party projects | MIT | OpenAPI paths/schemas projected into route/schema lists; single-key PascalCase entity wrappers flattened with explicit `entity_kind` and scalar-first key ordering so all 5 typed formats (CISSE, JSON, YAML, HOCON, TOML) decode to an identical tree with `0` omitted `null`s and `0` `datetime` normalizations. |

### Source File SHA-256 Digests (`D4` inputs)
* `rust/openapi_v3.yaml`: `d63688e609dc8ea8fc98096b0fa3e9a34c7d2ceaf084399da3c0f7808ea22a0d`
* `cisse_python_ref_implementation_v1_0_0.py`: `b59379c93ed7b3f687a0d7369663bc3278767a443ed48e61973603aaaa44b681`

### Equivalence & Construct-Validity Notes
* `cisse.loads()[-1]` and `json.loads()` are asserted equal **directly without normalization**.
* Because `yaml.SafeLoader` and `tomllib.loads` instantiate native Python `datetime` objects for unquoted ISO-8601 timestamps (and `pyhocon` returns `ConfigTree` mappings), `verify_semantic_equivalence()` normalizes `ConfigTree -> dict` and `datetime -> UTC ISO-8601 string ('YYYY-MM-DDTHH:MM:SSZ')` before asserting deep equality, and logs exact counts in `results.json`.
* `xml.etree.ElementTree` keeps all attributes and text nodes as untyped `str` values without numeric/boolean coercion.
* Rust `cisse_rs::loads` allocates native Rust `BTreeMap`/`Vec`/`String` values in-process, whereas `PyYAML CSafeLoader` parses in C (`libyaml`) and allocates CPython `PyObject`s across the C-API.

---

## 3. Generated Dataset SHA-256 Digests (`benchmarks/datasets/`)

| File | Bytes | SHA-256 |
|---|---:|---|
| `d1_cloud_k8s_fleet.cisse` | 20,058 | `58fe72a9a378938dc578ca9d5aa410d69fc502cb1b663befca5b4602a58baa76` |
| `d1_cloud_k8s_fleet.conf` | 23,345 | `5c042d9b32dad045d49dea3ba76bcd03d76871cc9603a76c4c90ef958d28380f` |
| `d1_cloud_k8s_fleet.yaml` | 23,034 | `d9eeb183e41e7753a232661081bb8b462923b0a65c2841598a07f24ecc59f42a` |
| `d1_cloud_k8s_fleet.toml` | 33,906 | `8d8c70a425afbd929c0f74585d2fd8c9ca1f749cbc2fea8cdf13c254b2d2e938` |
| `d1_cloud_k8s_fleet.xml` | 35,672 | `dbe444ea0d059e991289e774422622858b7615078494b8ddb1ffc4961607477d` |
| `d1_cloud_k8s_fleet.json` | 57,792 | `e08b0f60718b6c8672e4e7b3318883107138c1869f6c9720b8ac15fec76240e2` |
| `d2_llm_agent_trace.cisse` | 28,870 | `4b6011f793795b552ae53ace5c06710661d50bb64b923ed4c22fc272caa94184` |
| `d2_llm_agent_trace.conf` | 28,817 | `126e027abb306d2ff08ae78a8ed0c397dd55d44844086daf0c15dc96959013f8` |
| `d2_llm_agent_trace.yaml` | 32,112 | `5ed6c371f01b6288b4ed0842b4f5a2229d4eac66bca19002767eb3f0d6720cb6` |
| `d2_llm_agent_trace.toml` | 28,553 | `f48e52ee3160626b0fa66be855a532b56a240f00db22f80c002b57b22a2f7e83` |
| `d2_llm_agent_trace.xml` | 32,445 | `af35aa0a691b40ee40ebcf645936c4d2c9f13838dbef101cf6bbdfae4947d6b7` |
| `d2_llm_agent_trace.json` | 43,190 | `5150de9c22263929f8d3ed0f2271ade24465ab6614755e74a48cf5dbc067dc83` |
| `d3_iot_sensor_telemetry.cisse` | 29,366 | `6d5f415465e5e1c10c254217baf57d053cfa22fb72c880ae1166077b53b0bfd0` |
| `d3_iot_sensor_telemetry.conf` | 28,976 | `b07af5c1f360ffd341cf6e1212fd7ea6e85a58e473da5690a4ef992c2cc38649` |
| `d3_iot_sensor_telemetry.yaml` | 31,743 | `82805e17e77c601abc4288428203d14b59e17ec7c4f1265b79f47f73f515ddc0` |
| `d3_iot_sensor_telemetry.toml` | 30,686 | `7838f67ddf01296e7f72c055c01a8f795fc38c01e242ab5072ff78765d50eca0` |
| `d3_iot_sensor_telemetry.xml` | 37,565 | `5631a2ecbb415ca437c3e4b8eef44d236b51d50f4c4538187fa116283582284d` |
| `d3_iot_sensor_telemetry.json` | 53,133 | `61e96830bc4e3c16a2b618f9ec6245846a977436bea36201932ca3bf66c530bd` |
| `d4_real_devops_openapi.cisse` | 13,952 | `4367be0fe810af0f1004d3e8133b623122b21b4b50b415e9d87f21748bdc8665` |
| `d4_real_devops_openapi.conf` | 14,718 | `1d1549511c6c44299ab93f667416f2a49897486a92b92bc218650a6944a9b123` |
| `d4_real_devops_openapi.yaml` | 10,602 | `199b3d432988e88dacc09ebf71e5664a7b42cba6ed86255404b0c72e80fd9d55` |
| `d4_real_devops_openapi.toml` | 10,298 | `034e02fa8ee8f2a9bdd24b09c3658a36d14d300fb471e3eb8ba5fac231381c9c` |
| `d4_real_devops_openapi.xml` | 13,645 | `672854718152d20f1db16c27c8e664d77d0a58a91df49fb1b8b0363cb0ed82d5` |
| `d4_real_devops_openapi.json` | 15,806 | `903876676d2aec76975df6732fdac2ef063c29293e1a904801e49cef2e81af3b` |

## 4. Independent Verification Command

```bash
make test && make bench && make figures && make verify
```

This runs all 24 Python tests and 7 Rust tests (both executing `conformance_vectors.json` directly), regenerates all 24 dataset files, verifies cross-format equivalence, runs all latency/heap/GC/scaling/cap/streaming benchmarks, exports `benchmarks/results.json` and `benchmarks/raw_trials.csv`, regenerates all data-driven figures, and runs [`verify_artifacts.py`](../verify_artifacts.py) to audit differential Python-vs.-Rust conformance, SHA-256 digests, CSV-to-JSON recomputation, and PDF numeric consistency. Automated CI runs are configured in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml).
