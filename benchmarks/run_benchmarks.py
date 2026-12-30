"""Reproducible cross-format benchmark runner across 6 textual formats (CISSE, HOCON, YAML, TOML, XML, JSON).

Addresses methodological rigor, semantic/type equivalence verification, exact BPE tokenization
(OpenAI `tiktoken` `cl100k_base` and `o200k_base`), and native Rust (`cisse_rs`) measurement.

Datasets generated under `benchmarks/datasets/`:
- Parametric synthetic workloads (`D1`–`D3`, testing specific structural regimes):
  1. `d1_cloud_k8s_fleet.{cisse,conf,yaml,toml,xml,json}` (100 microservice workloads with shared templates)
  2. `d2_llm_agent_trace.{cisse,conf,yaml,toml,xml,json}` (100 string-heavy LLM tool turns, nullable errors, zero reuse)
  3. `d3_iot_sensor_telemetry.{cisse,conf,yaml,toml,xml,json}` (120 numeric/temporal sensor packets, zero reuse)
- In-repository heterogeneous configuration bundle (`D4`, authored inside this repository without procedural loop repetition; not an external third-party production dataset):
  4. `d4_real_devops_openapi.{cisse,conf,yaml,toml,xml,json}` (heterogeneous bundle combining
     `rust/openapi_v3.yaml` and the 5 DevSecOps/IaC policy examples `cisseExamples[8..12]` from
     `cisse_python_ref_implementation_v1_0_0.py`, all under MIT license).

Exports full machine-readable results and environment metadata to `benchmarks/results.json`.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import csv
import gc
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import random
import re
import statistics
import subprocess
import sys
import time
import tomllib
import tracemalloc
from typing import Any
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape
import zlib

import yaml

try:
    from pyhocon import ConfigFactory as HoconConfigFactory
    from pyhocon import ConfigTree
except ImportError:  # pragma: no cover
    HoconConfigFactory = None
    ConfigTree = None

try:
    import tiktoken

    _ENC_CL100K = tiktoken.get_encoding("cl100k_base")
    _ENC_O200K = tiktoken.get_encoding("o200k_base")
except ImportError:  # pragma: no cover
    tiktoken = None
    _ENC_CL100K = None
    _ENC_O200K = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import cisse_ai  # noqa: E402
import cisse_python_ref_implementation_v1_0_0 as cisse  # noqa: E402

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
RESULTS_JSON_PATH = Path(__file__).resolve().parent / "results.json"
RAW_TRIALS_CSV_PATH = Path(__file__).resolve().parent / "raw_trials.csv"
RUST_RELEASE_BIN = ROOT / "rust" / "target" / "release" / "cisse-api"


def build_d1_cloud_k8s_fleet(n: int = 100) -> dict[str, str]:
    """Dataset 1 (parametric synthetic): Cloud-native fleet manifest (100 service workloads with shared blocks)."""
    services = ("ledger-api", "sepa-worker", "fraud-scorer", "audit-sink", "fx-router")
    zones = ("eu-west-1a", "eu-west-1b", "eu-west-1c", "eu-central-1a")

    cisse_entries = []
    hocon_entries = []
    yaml_entries = []
    json_entries = []
    toml_entries = []
    xml_entries = []

    for i in range(n):
        svc = services[i % len(services)]
        zone = zones[i % len(zones)]
        replicas = 2 + (i % 5)
        cpu_m = 250 + (i % 4) * 250
        canary = "true" if (i % 7 == 0) else "false"
        canary_bool = i % 7 == 0

        # Unnamed entities `[id: 0 | ...]` ensure 100% structural isomorphism (`cisse.loads()[-1] == json.loads()`)
        cisse_entries.append(
            f'    [id: {i} | service: "{svc}" | zone: "{zone}" | '
            f"replicas: {replicas} | cpu_m: {cpu_m} | canary: {canary} | "
            f"deployed_on: 20261215 | ports: #@tlsPorts | probe: #@httpProbe | security: #@restrictedSec]"
        )
        hocon_entries.append(
            f"    {{ id = {i}, service = {svc}, zone = {zone}, "
            f"replicas = {replicas}, cpu_m = {cpu_m}, canary = {canary}, "
            f'deployed_on = "20261215", ports = ${{templates.tlsPorts}}, '
            f"probe = ${{templates.httpProbe}}, security = ${{templates.restrictedSec}} }}"
        )
        if i == 0:
            yaml_entries.append(
                f"    - id: {i}\n"
                f"      service: {svc}\n"
                f"      zone: {zone}\n"
                f"      replicas: {replicas}\n"
                f"      cpu_m: {cpu_m}\n"
                f"      canary: {canary}\n"
                f"      deployed_on: '20261215'\n"
                f"      ports: &tlsPorts [443, 8443, 9090]\n"
                f"      probe: &httpProbe\n"
                f"        path: /readyz\n"
                f"        interval_sec: 10\n"
                f"        timeout_sec: 2\n"
                f"        retries: '3'\n"
                f"      security: &restrictedSec\n"
                f"        non_root: true\n"
                f"        uid: 65532\n"
                f"        read_only_fs: true\n"
                f"        seccomp: RuntimeDefault"
            )
        else:
            yaml_entries.append(
                f"    - id: {i}\n"
                f"      service: {svc}\n"
                f"      zone: {zone}\n"
                f"      replicas: {replicas}\n"
                f"      cpu_m: {cpu_m}\n"
                f"      canary: {canary}\n"
                f"      deployed_on: '20261215'\n"
                f"      ports: *tlsPorts\n"
                f"      probe: *httpProbe\n"
                f"      security: *restrictedSec"
            )
        json_entries.append(
            {
                "id": i,
                "service": svc,
                "zone": zone,
                "replicas": replicas,
                "cpu_m": cpu_m,
                "canary": canary_bool,
                "deployed_on": "20261215",
                "ports": [443, 8443, 9090],
                "probe": {"path": "/readyz", "interval_sec": 10, "timeout_sec": 2, "retries": "3"},
                "security": {
                    "non_root": True,
                    "uid": 65532,
                    "read_only_fs": True,
                    "seccomp": "RuntimeDefault",
                },
            }
        )
        toml_entries.append(
            "[[Fleet.workloads]]\n"
            f"id = {i}\n"
            f'service = "{svc}"\n'
            f'zone = "{zone}"\n'
            f"replicas = {replicas}\n"
            f"cpu_m = {cpu_m}\n"
            f"canary = {canary}\n"
            'deployed_on = "20261215"\n'
            "ports = [443, 8443, 9090]\n"
            'probe = { path = "/readyz", interval_sec = 10, timeout_sec = 2, retries = "3" }\n'
            'security = { non_root = true, uid = 65532, read_only_fs = true, seccomp = "RuntimeDefault" }\n'
        )
        xml_entries.append(
            f'    <Workload id="{i}" service="{svc}" zone="{zone}" replicas="{replicas}" '
            f'cpu_m="{cpu_m}" canary="{canary}" deployed_on="20261215">'
            "<Ports><Port>443</Port><Port>8443</Port><Port>9090</Port></Ports>"
            '<Probe path="/readyz" interval_sec="10" timeout_sec="2" retries="3"/>'
            '<Security non_root="true" uid="65532" read_only_fs="true" seccomp="RuntimeDefault"/>'
            "</Workload>"
        )

    cisse_doc = (
        "# Cloud-native Kubernetes 1.37 fleet manifest (D1 parametric synthetic dataset)\n"
        "#@tlsPorts INT{443, 8443, 9090}\n"
        '#@httpProbe [path: "/readyz" | interval_sec: 10 | timeout_sec: 2 | retries: DGT: 3]\n'
        "#@restrictedSec [non_root: true | uid: 65532 | read_only_fs: true | seccomp: WD: RuntimeDefault]\n\n"
        "[Fleet:\n"
        "  cluster: WD: prod_eu_finops |\n"
        '  k8s_version: "1.37.3" |\n'
        "  generated_at: 2026-12-28T02:00:00Z |\n"
        "  bastion_proxy: null |\n"
        "  workloads: {\n"
        + ",\n".join(cisse_entries)
        + "\n  }\n]\n"
    )

    yaml_doc = (
        "# Cloud-native Kubernetes 1.37 fleet manifest (D1 parametric synthetic dataset)\n"
        "Fleet:\n"
        "  cluster: prod_eu_finops\n"
        "  k8s_version: '1.37.3'\n"
        "  generated_at: 2026-12-28T02:00:00Z\n"
        "  bastion_proxy: null\n"
        "  workloads:\n"
        + "\n".join(yaml_entries)
        + "\n"
    )

    json_doc = json.dumps(
        {
            "Fleet": {
                "cluster": "prod_eu_finops",
                "k8s_version": "1.37.3",
                "generated_at": "2026-12-28T02:00:00Z",
                "bastion_proxy": None,
                "workloads": json_entries,
            }
        },
        indent=2,
    )

    toml_doc = (
        "# Cloud-native Kubernetes 1.37 fleet manifest (D1; TOML v1.0 lacks null and omits bastion_proxy)\n"
        "[Fleet]\n"
        'cluster = "prod_eu_finops"\n'
        'k8s_version = "1.37.3"\n'
        "generated_at = 2026-12-28T02:00:00Z\n\n"
        + "\n".join(toml_entries)
    )

    xml_doc = (
        '<Fleet cluster="prod_eu_finops" k8s_version="1.37.3" generated_at="2026-12-28T02:00:00Z">\n'
        '  <BastionProxy nil="true"/>\n'
        "  <Workloads>\n"
        + "\n".join(xml_entries)
        + "\n  </Workloads>\n</Fleet>\n"
    )

    hocon_doc = (
        "# Cloud-native Kubernetes 1.37 fleet manifest (D1 in HOCON)\n"
        "templates {\n"
        "  tlsPorts = [443, 8443, 9090]\n"
        '  httpProbe { path = "/readyz", interval_sec = 10, timeout_sec = 2, retries = "3" }\n'
        "  restrictedSec { non_root = true, uid = 65532, read_only_fs = true, seccomp = RuntimeDefault }\n"
        "}\n"
        "Fleet {\n"
        "  cluster = prod_eu_finops\n"
        '  k8s_version = "1.37.3"\n'
        '  generated_at = "2026-12-28T02:00:00Z"\n'
        "  bastion_proxy = null\n"
        "  workloads = [\n"
        + "\n".join(hocon_entries)
        + "\n  ]\n}\n"
    )

    return {
        "cisse": cisse_doc,
        "conf": hocon_doc,
        "yaml": yaml_doc,
        "json": json_doc,
        "toml": toml_doc,
        "xml": xml_doc,
    }


def build_d2_llm_agent_trace(n: int = 100) -> dict[str, str]:
    """Dataset 2 (parametric synthetic): LLM multi-agent RAG trace (100 turns, string-heavy, zero block reuse)."""
    tools = ("search_kb", "sql_query", "verify_policy", "cite_document", "summarize_diff")

    cisse_turns = []
    hocon_turns = []
    yaml_turns = []
    json_turns = []
    toml_turns = []
    xml_turns = []

    for i in range(n):
        tool = tools[i % len(tools)]
        prompt_tokens = 320 + (i * 17) % 900
        output_tokens = 64 + (i * 13) % 240
        latency_ms = round(42.5 + (i % 19) * 11.25, 2)
        score = round(0.78 + (i % 20) * 0.01, 2)
        cached_bool = i % 3 == 0
        cached_str = "true" if cached_bool else "false"
        has_err = i % 17 == 16
        err_val = f"timeout_after_{1500 + i}ms" if has_err else None
        sec = i % 60
        minute = (10 + i // 60) % 60
        ts = f"2026-12-28T01:{minute:02d}:{sec:02d}Z"
        query_text = f'Verify clause #{i + 1} in "ISO-27001 / SecOps" & return JSON summary'
        escaped_cisse = query_text.replace("\\", "\\\\").replace('"', '\\"')
        escaped_xml = xml_escape(query_text, {'"': "&quot;"})

        err_cisse = f'"{err_val}"' if err_val is not None else "null"
        err_yaml = err_val if err_val is not None else "null"

        cisse_turns.append(
            f"    [step: {i} | tool: WD: {tool} | at: {ts} | "
            f'query: "{escaped_cisse}" | prompt_tok: {prompt_tokens} | '
            f"out_tok: {output_tokens} | latency_ms: {latency_ms} | "
            f"confidence: {score} | cache_hit: {cached_str} | error: {err_cisse} | "
            f"citations: {{doc-{i:03d}-a, doc-{i:03d}-b}}]"
        )
        hocon_turns.append(
            f'    {{ step = {i}, tool = {tool}, at = "{ts}", '
            f'query = "{escaped_cisse}", prompt_tok = {prompt_tokens}, '
            f"out_tok = {output_tokens}, latency_ms = {latency_ms}, "
            f"confidence = {score}, cache_hit = {cached_str}, error = {err_cisse}, "
            f"citations = [doc-{i:03d}-a, doc-{i:03d}-b] }}"
        )
        yaml_turns.append(
            f"    - step: {i}\n"
            f"      tool: {tool}\n"
            f"      at: {ts}\n"
            f"      query: '{query_text}'\n"
            f"      prompt_tok: {prompt_tokens}\n"
            f"      out_tok: {output_tokens}\n"
            f"      latency_ms: {latency_ms}\n"
            f"      confidence: {score}\n"
            f"      cache_hit: {cached_str}\n"
            f"      error: {err_yaml}\n"
            f"      citations: [doc-{i:03d}-a, doc-{i:03d}-b]"
        )
        json_turns.append(
            {
                "step": i,
                "tool": tool,
                "at": ts,
                "query": query_text,
                "prompt_tok": prompt_tokens,
                "out_tok": output_tokens,
                "latency_ms": latency_ms,
                "confidence": score,
                "cache_hit": cached_bool,
                "error": err_val,
                "citations": [f"doc-{i:03d}-a", f"doc-{i:03d}-b"],
            }
        )
        toml_err_line = f'error = "{err_val}"\n' if err_val is not None else ""
        toml_turns.append(
            "[[AgentSession.turns]]\n"
            f"step = {i}\n"
            f'tool = "{tool}"\n'
            f"at = {ts}\n"
            f'query = "{escaped_cisse}"\n'
            f"prompt_tok = {prompt_tokens}\n"
            f"out_tok = {output_tokens}\n"
            f"latency_ms = {latency_ms}\n"
            f"confidence = {score}\n"
            f"cache_hit = {cached_str}\n"
            f"{toml_err_line}"
            f'citations = ["doc-{i:03d}-a", "doc-{i:03d}-b"]\n'
        )
        xml_err = f'error="{err_val}"' if err_val is not None else 'error_nil="true"'
        xml_turns.append(
            f'    <Turn step="{i}" tool="{tool}" at="{ts}" query="{escaped_xml}" '
            f'prompt_tok="{prompt_tokens}" out_tok="{output_tokens}" latency_ms="{latency_ms}" '
            f'confidence="{score}" cache_hit="{cached_str}" {xml_err}>'
            f"<Citation>doc-{i:03d}-a</Citation><Citation>doc-{i:03d}-b</Citation>"
            "</Turn>"
        )

    cisse_doc = (
        "// LLM Multi-Agent RAG & Tool-Invocation Trace (D2 parametric synthetic dataset — zero block reuse)\n"
        "[AgentSession:\n"
        '  session_id: "sess-20261228-rag-audit" |\n'
        "  model_family: WD: workflow_agent_v2 |\n"
        "  temperature: RL: 0.15 |\n"
        "  fallback_session: null |\n"
        "  turns: {\n"
        + ",\n".join(cisse_turns)
        + "\n  }\n]\n"
    )
    yaml_doc = (
        "# LLM Multi-Agent RAG & Tool-Invocation Trace (D2 parametric synthetic dataset)\n"
        "AgentSession:\n"
        "  session_id: sess-20261228-rag-audit\n"
        "  model_family: workflow_agent_v2\n"
        "  temperature: 0.15\n"
        "  fallback_session: null\n"
        "  turns:\n"
        + "\n".join(yaml_turns)
        + "\n"
    )
    json_doc = json.dumps(
        {
            "AgentSession": {
                "session_id": "sess-20261228-rag-audit",
                "model_family": "workflow_agent_v2",
                "temperature": 0.15,
                "fallback_session": None,
                "turns": json_turns,
            }
        },
        indent=2,
    )
    toml_doc = (
        "# D2 in TOML v1.0 (TOML omits fallback_session=null and 94 error=null fields)\n"
        "[AgentSession]\n"
        'session_id = "sess-20261228-rag-audit"\n'
        'model_family = "workflow_agent_v2"\n'
        "temperature = 0.15\n\n"
        + "\n".join(toml_turns)
    )
    xml_doc = (
        '<AgentSession session_id="sess-20261228-rag-audit" model_family="workflow_agent_v2" temperature="0.15">\n'
        '  <FallbackSession nil="true"/>\n'
        "  <Turns>\n"
        + "\n".join(xml_turns)
        + "\n  </Turns>\n</AgentSession>\n"
    )
    hocon_doc = (
        "// LLM Multi-Agent RAG & Tool-Invocation Trace (D2 in HOCON)\n"
        "AgentSession {\n"
        "  session_id = sess-20261228-rag-audit\n"
        "  model_family = workflow_agent_v2\n"
        "  temperature = 0.15\n"
        "  fallback_session = null\n"
        "  turns = [\n"
        + "\n".join(hocon_turns)
        + "\n  ]\n}\n"
    )

    return {
        "cisse": cisse_doc,
        "conf": hocon_doc,
        "yaml": yaml_doc,
        "json": json_doc,
        "toml": toml_doc,
        "xml": xml_doc,
    }


def build_d3_iot_sensor_telemetry(n: int = 120) -> dict[str, str]:
    """Dataset 3 (parametric synthetic): LoRaWAN environmental telemetry batch (120 packets, zero reuse)."""
    cisse_pkts = []
    hocon_pkts = []
    yaml_pkts = []
    json_pkts = []
    toml_pkts = []
    xml_pkts = []

    for i in range(n):
        station = f"LORA-SACLAY-{i + 1:03d}"
        temps = [round(4.5 + ((i + k) % 15) * 0.35, 2) for k in range(6)]
        counts = [120 + i, 4 + (i % 6), i % 3, 98 - (i % 10)]
        battery_v = round(3.42 + (i % 12) * 0.02, 2)
        alert = "true" if (i % 15 == 0) else "false"
        alert_bool = i % 15 == 0
        day = 1 + (i % 28)
        cal_date = f"202611{day:02d}"
        sec = i % 60
        minute = (i // 60) % 60
        ts = f"2026-12-28T00:{minute:02d}:{sec:02d}Z"

        temps_str = ", ".join(f"{t:.2f}" for t in temps)
        counts_str = ", ".join(str(c) for c in counts)

        cisse_pkts.append(
            f"    [station: {station} | firmware: WD: fw_v2_4_1 | "
            f"calibrated: {cal_date} | captured_at: {ts} | "
            f"battery_v: {battery_v:.2f} | frost_alert: {alert} | "
            f"temps_c: RL{{{temps_str}}} | frame_counters: INT{{{counts_str}}}]"
        )
        hocon_pkts.append(
            f"    {{ station = {station}, firmware = fw_v2_4_1, "
            f'calibrated = "{cal_date}", captured_at = "{ts}", '
            f"battery_v = {battery_v:.2f}, frost_alert = {alert}, "
            f"temps_c = [{temps_str}], frame_counters = [{counts_str}] }}"
        )
        yaml_pkts.append(
            f"    - station: {station}\n"
            f"      firmware: fw_v2_4_1\n"
            f"      calibrated: '{cal_date}'\n"
            f"      captured_at: {ts}\n"
            f"      battery_v: {battery_v:.2f}\n"
            f"      frost_alert: {alert}\n"
            f"      temps_c: [{temps_str}]\n"
            f"      frame_counters: [{counts_str}]"
        )
        json_pkts.append(
            {
                "station": station,
                "firmware": "fw_v2_4_1",
                "calibrated": cal_date,
                "captured_at": ts,
                "battery_v": battery_v,
                "frost_alert": alert_bool,
                "temps_c": temps,
                "frame_counters": counts,
            }
        )
        toml_pkts.append(
            "[[TelemetryBatch.packets]]\n"
            f'station = "{station}"\n'
            'firmware = "fw_v2_4_1"\n'
            f'calibrated = "{cal_date}"\n'
            f"captured_at = {ts}\n"
            f"battery_v = {battery_v:.2f}\n"
            f"frost_alert = {alert}\n"
            f"temps_c = [{temps_str}]\n"
            f"frame_counters = [{counts_str}]\n"
        )
        xml_temps = "".join(f"<T>{t:.2f}</T>" for t in temps)
        xml_counts = "".join(f"<C>{c}</C>" for c in counts)
        xml_pkts.append(
            f'    <Packet station="{station}" firmware="fw_v2_4_1" calibrated="{cal_date}" '
            f'captured_at="{ts}" battery_v="{battery_v:.2f}" frost_alert="{alert}">'
            f"<TempsC>{xml_temps}</TempsC><FrameCounters>{xml_counts}</FrameCounters></Packet>"
        )

    cisse_doc = (
        "# LoRaWAN Plateau-de-Saclay Gateway Telemetry Batch (D3 parametric synthetic dataset)\n"
        "[TelemetryBatch:\n"
        '  gateway_id: "GW-SACLAY-NORTH-01" |\n'
        "  region_code: DGT: 7 |\n"
        "  uplink_freq_mhz: RL: 868.10 |\n"
        "  packets: {\n"
        + ",\n".join(cisse_pkts)
        + "\n  }\n]\n"
    )
    yaml_doc = (
        "# LoRaWAN Plateau-de-Saclay Gateway Telemetry Batch (D3 parametric synthetic dataset)\n"
        "TelemetryBatch:\n"
        "  gateway_id: GW-SACLAY-NORTH-01\n"
        "  region_code: '7'\n"
        "  uplink_freq_mhz: 868.10\n"
        "  packets:\n"
        + "\n".join(yaml_pkts)
        + "\n"
    )
    json_doc = json.dumps(
        {
            "TelemetryBatch": {
                "gateway_id": "GW-SACLAY-NORTH-01",
                "region_code": "7",
                "uplink_freq_mhz": 868.10,
                "packets": json_pkts,
            }
        },
        indent=2,
    )
    toml_doc = (
        "[TelemetryBatch]\n"
        'gateway_id = "GW-SACLAY-NORTH-01"\n'
        'region_code = "7"\n'
        "uplink_freq_mhz = 868.10\n\n"
        + "\n".join(toml_pkts)
    )
    xml_doc = (
        '<TelemetryBatch gateway_id="GW-SACLAY-NORTH-01" region_code="7" uplink_freq_mhz="868.10">\n'
        "  <Packets>\n"
        + "\n".join(xml_pkts)
        + "\n  </Packets>\n</TelemetryBatch>\n"
    )
    hocon_doc = (
        "# LoRaWAN Plateau-de-Saclay Gateway Telemetry Batch (D3 in HOCON)\n"
        "TelemetryBatch {\n"
        "  gateway_id = GW-SACLAY-NORTH-01\n"
        '  region_code = "7"\n'
        "  uplink_freq_mhz = 868.10\n"
        "  packets = [\n"
        + "\n".join(hocon_pkts)
        + "\n  ]\n}\n"
    )

    return {
        "cisse": cisse_doc,
        "conf": hocon_doc,
        "yaml": yaml_doc,
        "json": json_doc,
        "toml": toml_doc,
        "xml": xml_doc,
    }


def _dict_to_toml(data: dict[str, Any]) -> str:
    """Serialize a null-free nested dictionary into canonical TOML v1.0."""

    def _fmt_toml_key(k: str) -> str:
        return k if re.match(r"^[A-Za-z0-9_-]+$", k) else json.dumps(k, ensure_ascii=False)

    def _fmt_toml_val(v: Any) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, int):
            return str(v)
        if isinstance(v, float):
            s = repr(v)
            return s if ("." in s or "e" in s or "E" in s) else f"{s}.0"
        if isinstance(v, str):
            return json.dumps(v, ensure_ascii=False)
        if isinstance(v, list):
            return "[" + ", ".join(_fmt_toml_val(x) for x in v) + "]"
        if isinstance(v, dict):
            inner = ", ".join(f"{_fmt_toml_key(ik)} = {_fmt_toml_val(iv)}" for ik, iv in v.items())
            return "{ " + inner + " }"
        raise TypeError(f"Unsupported TOML value: {type(v)}")

    def _emit_table(tbl: dict[str, Any], path: list[str], out: list[str]) -> None:
        scalars: list[str] = []
        subtables: list[tuple[str, dict[str, Any]]] = []
        arr_tables: list[tuple[str, list[dict[str, Any]]]] = []

        for k, v in tbl.items():
            if isinstance(v, dict):
                subtables.append((k, v))
            elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                arr_tables.append((k, v))
            else:
                scalars.append(f"{_fmt_toml_key(k)} = {_fmt_toml_val(v)}")

        if path and (scalars or (not subtables and not arr_tables)):
            hdr = ".".join(_fmt_toml_key(p) for p in path)
            block = f"[{hdr}]" + ("\n" + "\n".join(scalars) if scalars else "")
            out.append(block)
        elif scalars:
            out.append("\n".join(scalars))

        for sk, sv in subtables:
            _emit_table(sv, [*path, sk], out)

        for ak, av in arr_tables:
            hdr = ".".join(_fmt_toml_key(p) for p in [*path, ak])
            for item in av:
                item_lines = [f"{_fmt_toml_key(ik)} = {_fmt_toml_val(iv)}" for ik, iv in item.items()]
                out.append(f"[[{hdr}]]\n" + "\n".join(item_lines))

    blocks: list[str] = []
    _emit_table(data, [], blocks)
    return "\n\n".join(blocks)


def _ensure_scalar_first_keys(obj: Any) -> Any:
    """Unwrap 1-key CISSE entity wrappers and order scalar keys before compound keys."""
    if isinstance(obj, dict):
        if len(obj) == 1:
            only_key, only_val = next(iter(obj.items()))
            if isinstance(only_val, dict) and only_key and only_key[0].isupper():
                merged = {"entity_kind": only_key, **only_val}
                return _ensure_scalar_first_keys(merged)
        cleaned = {k: _ensure_scalar_first_keys(v) for k, v in obj.items()}
        scalar_items = [(k, v) for k, v in cleaned.items() if not isinstance(v, (dict, list))]
        compound_items = [(k, v) for k, v in cleaned.items() if isinstance(v, (dict, list))]
        return dict(scalar_items + compound_items)
    if isinstance(obj, list):
        return [_ensure_scalar_first_keys(x) for x in obj]
    return obj


def build_d4_real_devops_openapi() -> dict[str, str]:
    """Dataset 4 (non-synthetic real-world corpus): Actual OpenAPI 3.0.3 spec + 5 heterogeneous DevSecOps manifests."""
    openapi_raw = yaml.safe_load((ROOT / "rust" / "openapi_v3.yaml").read_text(encoding="utf-8"))

    routes: list[dict[str, Any]] = []
    for route_path, methods in openapi_raw["paths"].items():
        for http_method, op in methods.items():
            responses_list = []
            for status_code, rbody in op.get("responses", {}).items():
                media_list = []
                for mtype, mdef in (rbody.get("content") or {}).items():
                    schema = mdef.get("schema") or {}
                    media_list.append(
                        {
                            "media_type": mtype,
                            "schema_type": schema.get("type", "ref"),
                            "schema_ref": schema.get("$ref", ""),
                        }
                    )
                responses_list.append(
                    {
                        "status_code": str(status_code),
                        "description": rbody.get("description", ""),
                        "content": media_list,
                    }
                )
            routes.append(
                {
                    "path": route_path,
                    "method": http_method.upper(),
                    "operation_id": op.get("operationId", ""),
                    "summary": op.get("summary", ""),
                    "has_request_body": "requestBody" in op,
                    "responses": responses_list,
                }
            )

    schemas_list: list[dict[str, Any]] = []
    for sname, sdef in openapi_raw["components"]["schemas"].items():
        props_list = [
            {
                "field": pname,
                "field_type": pdef.get("type", "any"),
                "enum_values": [str(e) for e in pdef.get("enum", [])],
            }
            for pname, pdef in sdef.get("properties", {}).items()
        ]
        schemas_list.append(
            {
                "schema_name": sname,
                "schema_type": sdef.get("type", "object"),
                "required_fields": list(sdef.get("required", [])),
                "properties": props_list,
            }
        )

    policies_list: list[dict[str, Any]] = []
    for ex_key in (
        "8_hardenedKubernetesDeployment",
        "9_ciliumZeroTrustNetworkPolicy",
        "10_kyvernoCelAdmissionAndSupplyChain",
        "11_iacOpenTofuClusterBlueprint",
        "12_cisBenchmarkScanReport",
    ):
        parsed_nodes = cisse.loads(cisse.cisseExamples[ex_key])
        top_entity = parsed_nodes[-1]
        for ent_name, ent_body in top_entity.items():
            entry = {"manifest_kind": ent_name, **_sanitize_ident_keys(ent_body)}
            policies_list.append(_ensure_scalar_first_keys(entry))

    bundle_body = _ensure_scalar_first_keys(
        {
            "corpus_id": "cisse-real-openapi-devsecops-v1",
            "openapi_version": openapi_raw["openapi"],
            "api_title": openapi_raw["info"]["title"],
            "api_version": openapi_raw["info"]["version"],
            "api_license": openapi_raw["info"]["license"]["name"],
            "api_description": openapi_raw["info"]["description"].strip(),
            "servers": openapi_raw["servers"],
            "routes": routes,
            "component_schemas": schemas_list,
            "devsecops_manifests": policies_list,
        }
    )
    canonical = {"RealDevOpsCorpus": bundle_body}

    cisse_doc = (
        "# In-repository heterogeneous corpus: rust/openapi_v3.yaml + cisseExamples[8..12] (D4, MIT)\n"
        + cisse.dumps(bundle_body, entityName="RealDevOpsCorpus", indent=2)
        + "\n"
    )
    hocon_doc = (
        "# In-repository heterogeneous corpus in HOCON (D4, MIT)\n"
        + cisse.to_hocon([canonical], indent=2)
    )
    yaml_doc = (
        "# In-repository heterogeneous corpus in YAML 1.2 (D4, MIT)\n"
        + yaml.safe_dump(canonical, sort_keys=False, allow_unicode=True)
    )
    json_doc = json.dumps(canonical, indent=2, ensure_ascii=False)
    toml_doc = (
        "# In-repository heterogeneous corpus in TOML v1.0 (D4, MIT — zero null values)\n"
        + _dict_to_toml(canonical)
        + "\n"
    )
    xml_doc = _dict_to_xml_element("RealDevOpsCorpus", bundle_body) + "\n"

    return {
        "cisse": cisse_doc,
        "conf": hocon_doc,
        "yaml": yaml_doc,
        "json": json_doc,
        "toml": toml_doc,
        "xml": xml_doc,
    }


def _dict_to_xml_element(tag: str, val: Any) -> str:
    """Serialize an arbitrary nested structure into clean XML 1.0 elements."""
    safe_tag = re.sub(r"[^a-zA-Z0-9_.-]", "_", tag)
    if safe_tag[0].isdigit():
        safe_tag = f"n_{safe_tag}"
    if isinstance(val, dict):
        if not val:
            return f"<{safe_tag}/>"
        children = "".join(_dict_to_xml_element(k, v) for k, v in val.items())
        return f"<{safe_tag}>{children}</{safe_tag}>"
    if isinstance(val, list):
        if not val:
            return f"<{safe_tag}/>"
        children = "".join(_dict_to_xml_element("item", item) for item in val)
        return f"<{safe_tag}>{children}</{safe_tag}>"
    if val is None:
        return f'<{safe_tag} nil="true"/>'
    if isinstance(val, bool):
        txt = "true" if val else "false"
    else:
        txt = xml_escape(str(val))
    return f"<{safe_tag}>{txt}</{safe_tag}>"


def _sanitize_ident_keys(obj: Any) -> Any:
    """Normalize arbitrary YAML/OpenAPI keys (like `/health`, `"200"`, `$ref`) into valid cross-format identifiers."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            sk = str(k)
            if sk.startswith("/"):
                sk = "route_" + sk.lstrip("/").replace("/", "_").replace("-", "_")
            elif sk.startswith("$"):
                sk = "ref_" + sk.lstrip("$")
            elif sk and sk[0].isdigit():
                sk = "http_" + sk
            sk = re.sub(r"[^a-zA-Z0-9_]", "_", sk)
            if not sk or sk[0].isdigit():
                sk = f"k_{sk}"
            out[sk] = _sanitize_ident_keys(v)
        return out
    if isinstance(obj, list):
        return [_sanitize_ident_keys(x) for x in obj]
    return obj


def _normalize_parsed_tree(obj: Any, stats: dict[str, int]) -> Any:
    """Normalize parser-specific host types (ConfigTree, datetime) while counting native temporal objects."""
    if ConfigTree is not None and isinstance(obj, ConfigTree):
        return {str(k): _normalize_parsed_tree(v, stats) for k, v in obj.items()}
    if isinstance(obj, dict):
        return {str(k): _normalize_parsed_tree(v, stats) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize_parsed_tree(x, stats) for x in obj]
    if isinstance(obj, datetime):
        stats["datetime_objects"] = stats.get("datetime_objects", 0) + 1
        if obj.tzinfo == timezone.utc:
            return obj.strftime("%Y-%m-%dT%H:%M:%SZ")
        return obj.isoformat()
    if isinstance(obj, date):
        stats["date_objects"] = stats.get("date_objects", 0) + 1
        return obj.strftime("%Y%m%d")
    return obj


def _strip_nulls(obj: Any) -> tuple[Any, int]:
    """Remove None fields recursively to verify TOML equivalence and count exact omitted nulls."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        omitted = 0
        for k, v in obj.items():
            if v is None:
                omitted += 1
            else:
                sv, sub_omitted = _strip_nulls(v)
                out[k] = sv
                omitted += sub_omitted
        return out, omitted
    if isinstance(obj, list):
        out_list = []
        omitted = 0
        for x in obj:
            sx, sub_omitted = _strip_nulls(x)
            out_list.append(sx)
            omitted += sub_omitted
        return out_list, omitted
    return obj, 0


def verify_semantic_equivalence(name: str, files: dict[str, str]) -> dict[str, Any]:
    """Verify and report structural and type equivalence across all 6 formats."""
    canonical = json.loads(files["json"])
    root_key = next(iter(canonical.keys()))

    cisse_parsed = cisse.loads(files["cisse"])[-1]
    assert cisse_parsed == canonical, f"[{name}] CISSE != JSON canonical structure!"

    yaml_stats: dict[str, int] = {}
    yaml_raw = yaml.load(files["yaml"], Loader=yaml.SafeLoader)
    yaml_norm = _normalize_parsed_tree(yaml_raw, yaml_stats)
    assert yaml_norm == canonical, f"[{name}] Normalized YAML != JSON canonical structure!"

    hocon_notes = "not_installed"
    if HoconConfigFactory is not None:
        hocon_stats: dict[str, int] = {}
        hocon_raw = HoconConfigFactory.parse_string(files["conf"])
        hocon_norm = _normalize_parsed_tree(hocon_raw, hocon_stats)
        assert hocon_norm[root_key] == canonical[root_key], f"[{name}] HOCON[{root_key}] != canonical!"
        extra_keys = sorted(set(hocon_norm.keys()) - {root_key})
        hocon_notes = "exact_root" if not extra_keys else f"exact_{root_key}_plus_helper_keys:{extra_keys}"

    toml_stats: dict[str, int] = {}
    toml_raw = tomllib.loads(files["toml"])
    toml_norm = _normalize_parsed_tree(toml_raw, toml_stats)
    canonical_no_nulls, omitted_nulls = _strip_nulls(canonical)
    assert toml_norm == canonical_no_nulls, f"[{name}] Normalized TOML != null-stripped canonical!"

    xml_root = ET.fromstring(files["xml"])
    xml_elements = sum(1 for _ in xml_root.iter())
    xml_attrs = sum(len(el.attrib) for el in xml_root.iter())

    return {
        "cisse_equals_json_exact": True,
        "yaml_equals_json_after_iso_datetime_str": True,
        "yaml_native_datetime_count": yaml_stats.get("datetime_objects", 0),
        "hocon_equivalence": hocon_notes,
        "toml_equals_json_modulo_nulls": True,
        "toml_omitted_null_fields": omitted_nulls,
        "toml_native_datetime_count": toml_stats.get("datetime_objects", 0),
        "xml_element_count": xml_elements,
        "xml_attribute_count": xml_attrs,
        "xml_note": "ElementTree leaves all XML attributes/text as untyped str (no int/float/bool coercion).",
    }


def _percentile(sorted_vals: list[float], p: float) -> float:
    """Linear-interpolated percentile over a sorted non-empty list."""
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = p * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def summarize_samples(samples: list[float], warmup: int) -> dict[str, Any]:
    """Return full non-parametric summary statistics and raw trial samples (ms)."""
    s = sorted(samples)
    p25 = _percentile(s, 0.25)
    med = _percentile(s, 0.50)
    p75 = _percentile(s, 0.75)
    p95 = _percentile(s, 0.95)
    mean_v = statistics.fmean(s)
    std_v = statistics.stdev(s) if len(s) > 1 else 0.0
    return {
        "median": round(med, 4),
        "iqr": round(p75 - p25, 4),
        "p25": round(p25, 4),
        "p75": round(p75, 4),
        "p95": round(p95, 4),
        "min": round(s[0], 4),
        "max": round(s[-1], 4),
        "mean": round(mean_v, 4),
        "stdev": round(std_v, 4),
        "trials": len(samples),
        "warmup": warmup,
        "samples_ms": [round(x, 4) for x in samples],
    }


def measure_stats(
    fn: Any,
    trials: int = 31,
    warmup: int = 5,
    disable_gc: bool = True,
) -> dict[str, Any]:
    """Run warmup + timed trials and return full summary stats plus raw samples."""
    for _ in range(warmup):
        fn()
    samples: list[float] = []
    was_gc = gc.isenabled()
    if disable_gc:
        gc.disable()
    try:
        for _ in range(trials):
            t0 = time.perf_counter_ns()
            fn()
            t1 = time.perf_counter_ns()
            samples.append((t1 - t0) / 1e6)
    finally:
        if disable_gc and was_gc:
            gc.enable()
    return summarize_samples(samples, warmup=warmup)


def bootstrap_ratio_ci(
    samples_num: list[float],
    samples_den: list[float],
    n_boot: int = 2000,
    seed: int = 42,
) -> dict[str, float]:
    """Non-parametric 95% bootstrap CI for median(samples_num) / median(samples_den)."""
    rng = random.Random(seed)
    n_a = len(samples_num)
    n_b = len(samples_den)
    point = statistics.median(samples_num) / statistics.median(samples_den)
    ratios: list[float] = []
    for _ in range(n_boot):
        boot_a = [samples_num[rng.randrange(n_a)] for _ in range(n_a)]
        boot_b = [samples_den[rng.randrange(n_b)] for _ in range(n_b)]
        ratios.append(statistics.median(boot_a) / statistics.median(boot_b))
    ratios.sort()
    return {
        "ratio_median": round(point, 2),
        "ci95_low": round(_percentile(ratios, 0.025), 2),
        "ci95_high": round(_percentile(ratios, 0.975), 2),
    }


def measure_peak_memory_kib(fn: Any) -> dict[str, float]:
    """Measure Python heap peak and retained allocation (KiB) via tracemalloc."""
    gc.collect()
    tracemalloc.start()
    try:
        result = fn()
        current_b, peak_b = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    del result
    return {
        "peak_kib": round(peak_b / 1024.0, 1),
        "retained_kib": round(current_b / 1024.0, 1),
    }


def measure_ms(fn: Any, trials: int = 21, warmup: int = 4) -> tuple[float, float]:
    """Compatibility wrapper returning (median_ms, stdev_ms)."""
    st = measure_stats(fn, trials=trials, warmup=warmup, disable_gc=True)
    return st["median"], st["stdev"]


def measure_rust_cisse_ms(cisse_file: Path, trials: int = 31, warmup: int = 5) -> dict[str, Any] | None:
    """Measure native `cisse_rs::loads` via `cisse-api --bench`, building `--release` if needed."""
    cargo_bin = Path.home() / ".cargo" / "bin" / "cargo"
    cargo_cmd = str(cargo_bin) if cargo_bin.is_file() else "cargo"
    if not RUST_RELEASE_BIN.is_file():
        res = subprocess.run(
            [cargo_cmd, "build", "--release"],
            cwd=str(ROOT / "rust"),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            return None
    proc = subprocess.run(
        [str(RUST_RELEASE_BIN), "--bench", str(cisse_file), str(trials), str(warmup)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return None
    raw = json.loads(proc.stdout.strip())
    return {
        "median": round(raw["median_ms"], 4),
        "iqr": round(raw["iqr_ms"], 4),
        "p25": round(raw["p25_ms"], 4),
        "p75": round(raw["p75_ms"], 4),
        "p95": round(raw["p95_ms"], 4),
        "min": round(raw["min_ms"], 4),
        "max": round(raw["max_ms"], 4),
        "mean": round(raw["mean_ms"], 4),
        "stdev": round(raw["stdev_ms"], 4),
        "trials": raw["trials"],
        "warmup": raw.get("warmup", warmup),
        "samples_ms": raw["samples_ms"],
    }


def _get_cpu_model() -> str | None:
    """Read host CPU model string from /proc/cpuinfo on Linux."""
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or None


def _get_ram_gib() -> float | None:
    """Read total host RAM in GiB from /proc/meminfo on Linux."""
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return round(kb / (1024.0 * 1024.0), 2)
    return None


_QUOTED_OR_CHUNK_RE = re.compile(r'"(?:[^"\\]|\\.)*"|[^"]+')


def minify_cisse(text: str) -> str:
    """Strip comment lines and optional delimiter padding outside quoted literals, verifying lossless parse."""
    lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith(("# ", "//")) and ln.strip() != "#"
    ]
    defs = "\n".join(ln for ln in lines if ln.startswith("#@"))
    body = "".join(ln for ln in lines if not ln.startswith("#@"))
    raw = (defs + "\n" + body).strip() if defs else body

    parts: list[str] = []
    for m in _QUOTED_OR_CHUNK_RE.finditer(raw):
        seg = m.group(0)
        if seg.startswith('"'):
            parts.append(seg)
        else:
            seg = re.sub(r"[ \t]*(\||,|:|\[|\]|\{|\})[ \t]*", r"\1", seg)
            parts.append(seg)
    merged = "".join(parts)
    assert cisse.loads(merged) == cisse.loads(text)
    return merged


def count_bpe_tokens(text: str) -> dict[str, int | None]:
    """Return exact OpenAI BPE token counts (`cl100k_base` and `o200k_base`) via `tiktoken`."""
    if _ENC_CL100K is None or _ENC_O200K is None:
        return {"cl100k_base": None, "o200k_base": None}
    return {
        "cl100k_base": len(_ENC_CL100K.encode(text)),
        "o200k_base": len(_ENC_O200K.encode(text)),
    }


def _get_rustc_version() -> str | None:
    """Return `rustc --version` string if available."""
    rustc_bin = Path.home() / ".cargo" / "bin" / "rustc"
    cmd = str(rustc_bin) if rustc_bin.is_file() else "rustc"
    try:
        proc = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=10)
        return proc.stdout.strip() if proc.returncode == 0 else None
    except OSError:
        return None


def _get_pkg_version(pkg: str) -> str | None:
    """Return installed distribution version via importlib.metadata."""
    try:
        return importlib.metadata.version(pkg)
    except importlib.metadata.PackageNotFoundError:
        return None


def _build_scaling_cluster(n: int) -> dict[str, str]:
    """Build factored (#@id / YAML anchors) and inlined cluster manifests of size N for scaling evaluation."""
    cisse_factored_nodes = []
    cisse_inlined_nodes = []
    yaml_anchored_nodes = []
    yaml_inlined_nodes = []
    toml_nodes = []
    xml_nodes = []
    json_nodes = []

    for i in range(n):
        host = f"node-{i + 1:03d}.eu-west-1.internal"
        cisse_factored_nodes.append(
            f'    [id: {i} | host: "{host}" | ports: #@webPorts | health: #@stdHealth]'
        )
        cisse_inlined_nodes.append(
            f'    [id: {i} | host: "{host}" | ports: INT{{80, 443, 8443}} | '
            f'health: [path: "/healthz" | interval_sec: 15 | retries: DGT: 3]]'
        )
        if i == 0:
            yaml_anchored_nodes.append(
                f"    - id: {i}\n"
                f"      host: {host}\n"
                f"      ports: &webPorts [80, 443, 8443]\n"
                f"      health: &stdHealth\n"
                f"        path: /healthz\n"
                f"        interval_sec: 15\n"
                f"        retries: '3'"
            )
        else:
            yaml_anchored_nodes.append(
                f"    - id: {i}\n"
                f"      host: {host}\n"
                f"      ports: *webPorts\n"
                f"      health: *stdHealth"
            )
        yaml_inlined_nodes.append(
            f"    - id: {i}\n"
            f"      host: {host}\n"
            f"      ports: [80, 443, 8443]\n"
            f"      health:\n"
            f"        path: /healthz\n"
            f"        interval_sec: 15\n"
            f"        retries: '3'"
        )
        toml_nodes.append(
            "[[Cluster.nodes]]\n"
            f"id = {i}\n"
            f'host = "{host}"\n'
            "ports = [80, 443, 8443]\n"
            'health = { path = "/healthz", interval_sec = 15, retries = "3" }\n'
        )
        xml_nodes.append(
            f'    <Node id="{i}" host="{host}">'
            "<Ports><P>80</P><P>443</P><P>8443</P></Ports>"
            '<Health path="/healthz" interval_sec="15" retries="3"/></Node>'
        )
        json_nodes.append(
            {
                "id": i,
                "host": host,
                "ports": [80, 443, 8443],
                "health": {"path": "/healthz", "interval_sec": 15, "retries": "3"},
            }
        )

    return {
        "cisse_factored": (
            "#@webPorts INT{80, 443, 8443}\n"
            '#@stdHealth [path: "/healthz" | interval_sec: 15 | retries: DGT: 3]\n'
            "[Cluster:\n  nodes: {\n" + ",\n".join(cisse_factored_nodes) + "\n  }\n]\n"
        ),
        "cisse_inlined": "[Cluster:\n  nodes: {\n" + ",\n".join(cisse_inlined_nodes) + "\n  }\n]\n",
        "yaml_anchored": "Cluster:\n  nodes:\n" + "\n".join(yaml_anchored_nodes) + "\n",
        "yaml_inlined": "Cluster:\n  nodes:\n" + "\n".join(yaml_inlined_nodes) + "\n",
        "toml": "[Cluster]\n\n" + "\n".join(toml_nodes),
        "xml": "<Cluster>\n  <Nodes>\n" + "\n".join(xml_nodes) + "\n  </Nodes>\n</Cluster>\n",
        "json": json.dumps({"Cluster": {"nodes": json_nodes}}, indent=2),
    }


def run_scaling_benchmarks() -> dict[str, Any]:
    """Run scaling benchmarks for N in {20, 100, 500} and k=4, d=8 amplification cap verification."""
    scaling_out: dict[str, Any] = {"cluster_sizes": {}, "expansion_cap_k4_d8": {}}
    tmp_dir = DATASETS_DIR / "_scaling_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    for n in (20, 100, 500):
        print(f"\n================ Scaling Cluster N={n} ================")
        docs = _build_scaling_cluster(n)
        # Verify exact tree equivalence across factored CISSE, inlined CISSE, YAML, TOML, and JSON
        j_obj = json.loads(docs["json"])
        assert cisse.loads(docs["cisse_factored"])[-1] == j_obj
        assert cisse.loads(docs["cisse_inlined"])[-1] == j_obj
        assert yaml.load(docs["yaml_anchored"], Loader=yaml.SafeLoader) == j_obj
        assert yaml.load(docs["yaml_inlined"], Loader=yaml.SafeLoader) == j_obj
        assert tomllib.loads(docs["toml"]) == j_obj

        c_fact_path = tmp_dir / f"cluster_{n}_factored.cisse"
        c_fact_path.write_text(docs["cisse_factored"], encoding="utf-8")

        st_ast = measure_stats(lambda: cisse.parseDocument(docs["cisse_factored"], resolveRefs=True), trials=21, warmup=4)
        st_cf = measure_stats(lambda: cisse.loads(docs["cisse_factored"]), trials=21, warmup=4)
        st_ci = measure_stats(lambda: cisse.loads(docs["cisse_inlined"]), trials=21, warmup=4)
        st_ysa = measure_stats(lambda: yaml.load(docs["yaml_anchored"], Loader=yaml.SafeLoader), trials=21, warmup=4)
        st_ysi = measure_stats(lambda: yaml.load(docs["yaml_inlined"], Loader=yaml.SafeLoader), trials=21, warmup=4)
        st_toml = measure_stats(lambda: tomllib.loads(docs["toml"]), trials=21, warmup=4)
        st_yca = measure_stats(lambda: yaml.load(docs["yaml_anchored"], Loader=yaml.CSafeLoader), trials=21, warmup=4)
        st_yci = measure_stats(lambda: yaml.load(docs["yaml_inlined"], Loader=yaml.CSafeLoader), trials=21, warmup=4)
        st_xml = measure_stats(lambda: ET.fromstring(docs["xml"]), trials=21, warmup=4)
        st_json = measure_stats(lambda: json.loads(docs["json"]), trials=21, warmup=4)
        rust_res = measure_rust_cisse_ms(c_fact_path, trials=21, warmup=4)

        memory_kib = {
            "cisse_python_ast": measure_peak_memory_kib(
                lambda: cisse.parseDocument(docs["cisse_factored"], resolveRefs=True)
            ),
            "cisse_python_loads_factored": measure_peak_memory_kib(
                lambda: cisse.loads(docs["cisse_factored"])
            ),
            "cisse_python_loads_inlined": measure_peak_memory_kib(
                lambda: cisse.loads(docs["cisse_inlined"])
            ),
            "pyyaml_safeloader_anchored": measure_peak_memory_kib(
                lambda: yaml.load(docs["yaml_anchored"], Loader=yaml.SafeLoader)
            ),
            "tomllib_loads": measure_peak_memory_kib(lambda: tomllib.loads(docs["toml"])),
            "json_loads": measure_peak_memory_kib(lambda: json.loads(docs["json"])),
        }

        ratios: dict[str, Any] = {
            "pyyaml_anchored_over_cisse_factored": bootstrap_ratio_ci(
                st_ysa["samples_ms"], st_cf["samples_ms"]
            ),
            "pyyaml_inlined_over_cisse_inlined": bootstrap_ratio_ci(
                st_ysi["samples_ms"], st_ci["samples_ms"]
            ),
            "cisse_factored_over_json_loads": bootstrap_ratio_ci(
                st_cf["samples_ms"], st_json["samples_ms"]
            ),
            "cisse_factored_over_tomllib": bootstrap_ratio_ci(
                st_cf["samples_ms"], st_toml["samples_ms"]
            ),
            "csafeloader_anchored_over_rust_cisse": (
                bootstrap_ratio_ci(st_yca["samples_ms"], rust_res["samples_ms"])
                if rust_res
                else None
            ),
            "csafeloader_inlined_over_rust_cisse": (
                bootstrap_ratio_ci(st_yci["samples_ms"], rust_res["samples_ms"])
                if rust_res
                else None
            ),
            "rust_cisse_over_json_loads": (
                bootstrap_ratio_ci(rust_res["samples_ms"], st_json["samples_ms"])
                if rust_res
                else None
            ),
        }
        print(
            f"  Bytes: CISSE(fact)={len(docs['cisse_factored'].encode()):,d} | "
            f"YAML(anch)={len(docs['yaml_anchored'].encode()):,d} | "
            f"CISSE(inl)={len(docs['cisse_inlined'].encode()):,d} | "
            f"JSON={len(docs['json'].encode()):,d}"
        )
        r_py = ratios["pyyaml_anchored_over_cisse_factored"]
        print(
            f"  Python loads(fact)={st_cf['median']:.2f} (IQR {st_cf['iqr']:.2f}) ms | "
            f"PyYAML Safe(anch)={st_ysa['median']:.2f} ms "
            f"({r_py['ratio_median']}x [{r_py['ci95_low']}-{r_py['ci95_high']}]) | "
            f"tomllib={st_toml['median']:.2f} ms"
        )
        if rust_res:
            r_ra = ratios["csafeloader_anchored_over_rust_cisse"]
            r_ri = ratios["csafeloader_inlined_over_rust_cisse"]
            print(
                f"  Rust loads(fact)={rust_res['median']:.2f} (IQR {rust_res['iqr']:.2f}) ms | "
                f"C LibYAML(anch)={st_yca['median']:.2f} ms ({r_ra['ratio_median']}x) | "
                f"C LibYAML(inl)={st_yci['median']:.2f} ms ({r_ri['ratio_median']}x)"
            )

        scaling_out["cluster_sizes"][str(n)] = {
            "bytes": {k: len(v.encode("utf-8")) for k, v in docs.items()},
            "latencies_ms": {
                "cisse_python_ast": st_ast,
                "cisse_python_loads_factored": st_cf,
                "cisse_python_loads_inlined": st_ci,
                "pyyaml_safeloader_anchored": st_ysa,
                "pyyaml_safeloader_inlined": st_ysi,
                "tomllib_loads": st_toml,
                "cisse_rust_loads_factored": rust_res,
                "pyyaml_csafeloader_anchored": st_yca,
                "pyyaml_csafeloader_inlined": st_yci,
                "xml_etree": st_xml,
                "json_loads": st_json,
            },
            "memory_kib": memory_kib,
            "speedup_ratios_ci95": ratios,
        }

    # Cleanup temporary scaling files
    for p in tmp_dir.iterdir():
        p.unlink()
    tmp_dir.rmdir()

    # DAG amplification cap verification (k=4, d=8 -> >349,525 unfolded nodes from 9 definitions)
    bomb_lines = ["#@n0 [L: a: 1, b: 2, c: 3, d: 4]"]
    for lvl in range(1, 9):
        prev = f"#@n{lvl - 1}"
        bomb_lines.append(f"#@n{lvl} [L: a: {prev}, b: {prev}, c: {prev}, d: {prev}]")
    bomb_lines.append("[Root: data: #@n8]")
    bomb_payload = "\n".join(bomb_lines) + "\n"
    cap_policy = cisse.SecurityPolicy(maxExpandedNodes=10_000)

    st_bomb_ast = measure_stats(
        lambda: cisse.parseDocument(bomb_payload, resolveRefs=True), trials=21, warmup=4
    )

    def _expect_abort() -> None:
        try:
            cisse.loads(bomb_payload, policy=cap_policy)
        except cisse.CisseSecurityError:
            return
        raise AssertionError("Expected CisseSecurityError on DAG bomb")

    st_bomb_abort = measure_stats(_expect_abort, trials=21, warmup=4)
    mem_bomb_ast = measure_peak_memory_kib(lambda: cisse.parseDocument(bomb_payload, resolveRefs=True))
    mem_bomb_abort = measure_peak_memory_kib(_expect_abort)
    scaling_out["expansion_cap_k4_d8"] = {
        "payload_bytes": len(bomb_payload.encode("utf-8")),
        "parseDocument_dag_ms": st_bomb_ast,
        "loads_abort_10k_cap_ms": st_bomb_abort,
        "parseDocument_memory_kib": mem_bomb_ast,
        "loads_abort_memory_kib": mem_bomb_abort,
    }
    print(
        f"\n  Amplification Cap (k=4, d=8, {len(bomb_payload.encode())} B): "
        f"parseDocument={st_bomb_ast['median']:.2f} ms (peak {mem_bomb_ast['peak_kib']:.1f} KiB) | "
        f"loads(cap=10k) abort={st_bomb_abort['median']:.2f} ms (peak {mem_bomb_abort['peak_kib']:.1f} KiB)"
    )
    return scaling_out


def run_streaming_benchmarks() -> dict[str, Any]:
    """Measure StreamingCisseParser vs incremental NDJSON and monolithic batch json.loads."""
    print("\n================ Streaming Frame Microbenchmark ================")
    tools = ("search_kb", "sql_query", "verify_policy", "cite_document", "summarize_diff")

    def _build_stream(count: int) -> tuple[str, str, str]:
        cisse_frames: list[str] = []
        ndjson_lines: list[str] = []
        json_objs: list[dict[str, Any]] = []
        for i in range(count):
            tool = tools[i % len(tools)]
            obj = {
                "step": i,
                "tool": tool,
                "at": f"2026-12-28T01:{(10 + i // 60) % 60:02d}:{i % 60:02d}Z",
                "query": f"Clause #{i + 1} compliance check",
                "confidence": round(0.78 + (i % 20) * 0.01, 2),
                "cache_hit": (i % 3 == 0),
                "error": None if (i % 17 != 16) else f"timeout_{i}",
            }
            json_objs.append(obj)
            ndjson_lines.append(json.dumps(obj, separators=(",", ":")))
            err_s = "null" if obj["error"] is None else f'"{obj["error"]}"'
            hit_s = "true" if obj["cache_hit"] else "false"
            cisse_frames.append(
                f'[step: {i} | tool: WD: {tool} | at: {obj["at"]} | '
                f'query: "{obj["query"]}" | confidence: {obj["confidence"]} | '
                f"cache_hit: {hit_s} | error: {err_s}]"
            )
        return (
            "\n".join(cisse_frames) + "\n",
            "\n".join(ndjson_lines) + "\n",
            json.dumps(json_objs, separators=(",", ":")),
        )

    # 1. Peak frame buffer invariance across K in {50, 500, 5000}
    buffer_scaling: dict[str, Any] = {}
    for k in (50, 500, 5000):
        c_stream, _, _ = _build_stream(k)
        parser = cisse_ai.StreamingCisseParser()
        peak_buf = 0
        emitted = 0
        for off in range(0, len(c_stream), 16):
            for ev in parser.feed(c_stream[off : off + 16]):
                if ev.event_type == cisse_ai.StreamEventType.ENTITY_END:
                    emitted += 1
            if parser.active_buffer_bytes > peak_buf:
                peak_buf = parser.active_buffer_bytes
        for ev in parser.finish():
            if ev.event_type == cisse_ai.StreamEventType.ENTITY_END:
                emitted += 1
        assert emitted == k
        buffer_scaling[str(k)] = {
            "entities": k,
            "total_stream_bytes": len(c_stream.encode("utf-8")),
            "peak_frame_buffer_bytes": peak_buf,
        }
        print(
            f"  Stream K={k:4d}: total={len(c_stream.encode('utf-8')):7,d} B | "
            f"peak frame buffer={peak_buf:3d} B"
        )

    # 2. Direct latency comparison on K=500 tool calls (16-byte SSE chunks)
    k_bench = 500
    c_stream, ndjson_stream, json_array_stream = _build_stream(k_bench)
    c_chunks = [c_stream[i : i + 16] for i in range(0, len(c_stream), 16)]
    nd_chunks = [ndjson_stream[i : i + 16] for i in range(0, len(ndjson_stream), 16)]

    # Verify structural equivalence across all 500 emitted items
    c_decoded = list(cisse_ai.loads_stream(c_chunks))
    nd_decoded: list[Any] = []
    nd_buf = ""
    for ch in nd_chunks:
        nd_buf += ch
        while "\n" in nd_buf:
            line, nd_buf = nd_buf.split("\n", 1)
            if line:
                nd_decoded.append(json.loads(line))
    batch_decoded = json.loads(json_array_stream)
    assert c_decoded == batch_decoded and nd_decoded == batch_decoded

    def _run_cisse_stream() -> int:
        cnt = 0
        for _obj in cisse_ai.loads_stream(c_chunks):
            cnt += 1
        return cnt

    def _run_ndjson_stream() -> int:
        cnt = 0
        buf = ""
        for ch in nd_chunks:
            buf += ch
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                if line:
                    json.loads(line)
                    cnt += 1
        return cnt

    def _run_batch_json() -> int:
        return len(json.loads(json_array_stream))

    st_cisse_stream = measure_stats(_run_cisse_stream, trials=21, warmup=4)
    st_ndjson_stream = measure_stats(_run_ndjson_stream, trials=21, warmup=4)
    st_batch_json = measure_stats(_run_batch_json, trials=21, warmup=4)

    cisse_per_frame_us = round((st_cisse_stream["median"] * 1000.0) / k_bench, 2)
    ndjson_per_frame_us = round((st_ndjson_stream["median"] * 1000.0) / k_bench, 2)
    print(
        f"  K=500 total parse: CISSE stream={st_cisse_stream['median']:.2f} ms "
        f"({cisse_per_frame_us:.1f} us/frame) | NDJSON stream={st_ndjson_stream['median']:.2f} ms "
        f"({ndjson_per_frame_us:.1f} us/frame) | Batch json.loads={st_batch_json['median']:.2f} ms"
    )
    return {
        "chunk_size_bytes": 16,
        "buffer_invariance": buffer_scaling,
        "k500_comparison": {
            "entities": k_bench,
            "cisse_stream_bytes": len(c_stream.encode("utf-8")),
            "ndjson_stream_bytes": len(ndjson_stream.encode("utf-8")),
            "json_array_bytes": len(json_array_stream.encode("utf-8")),
            "cisse_loads_stream_ms": st_cisse_stream,
            "ndjson_incremental_ms": st_ndjson_stream,
            "json_batch_loads_ms": st_batch_json,
            "cisse_median_us_per_frame": cisse_per_frame_us,
            "ndjson_median_us_per_frame": ndjson_per_frame_us,
            "cisse_over_ndjson_ratio_ci95": bootstrap_ratio_ci(
                st_cisse_stream["samples_ms"], st_ndjson_stream["samples_ms"]
            ),
        },
    }


def _export_raw_trials_csv(report: dict[str, Any], out_path: Path) -> int:
    """Write every raw per-trial measurement to a flat CSV for independent statistical checks."""
    rows: list[tuple[str, str, str, str, int, float]] = []
    for ds_name, ds_data in report["datasets"].items():
        for parser_name, st in ds_data["latencies"].items():
            if not isinstance(st, dict) or "samples_ms" not in st:
                continue
            for idx, val in enumerate(st["samples_ms"]):
                rows.append(("corpus", ds_name, parser_name, "false", idx, val))
    for ds_name, gc_data in report.get("gc_sensitivity", {}).items():
        for parser_name, st in gc_data.items():
            if not isinstance(st, dict) or "samples_ms" not in st:
                continue
            for idx, val in enumerate(st["samples_ms"]):
                rows.append(("gc_enabled", ds_name, parser_name, "true", idx, val))
    for n_str, sc_data in report["scaling"]["cluster_sizes"].items():
        for parser_name, st in sc_data["latencies_ms"].items():
            if not isinstance(st, dict) or "samples_ms" not in st:
                continue
            for idx, val in enumerate(st["samples_ms"]):
                rows.append(("scaling", f"N={n_str}", parser_name, "false", idx, val))
    cap = report["scaling"]["expansion_cap_k4_d8"]
    for key in ("parseDocument_dag_ms", "loads_abort_10k_cap_ms"):
        for idx, val in enumerate(cap[key]["samples_ms"]):
            rows.append(("expansion_cap", "k4_d8", key, "false", idx, val))
    k500 = report["streaming"]["k500_comparison"]
    for key in ("cisse_loads_stream_ms", "ndjson_incremental_ms", "json_batch_loads_ms"):
        for idx, val in enumerate(k500[key]["samples_ms"]):
            rows.append(("streaming", "K=500", key, "false", idx, val))

    with out_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["experiment", "workload", "parser", "gc_enabled", "trial_index", "latency_ms"])
        w.writerows(rows)
    return len(rows)


def main() -> None:
    if _ENC_CL100K is None:
        print(
            "WARNING: 'tiktoken' is not installed; exact BPE token counts will be unavailable.",
            file=sys.stderr,
        )

    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    datasets = {
        "d1_cloud_k8s_fleet": build_d1_cloud_k8s_fleet(100),
        "d2_llm_agent_trace": build_d2_llm_agent_trace(100),
        "d3_iot_sensor_telemetry": build_d3_iot_sensor_telemetry(120),
        "d4_real_devops_openapi": build_d4_real_devops_openapi(),
    }

    openapi_src = ROOT / "rust" / "openapi_v3.yaml"
    ref_impl_src = ROOT / "cisse_python_ref_implementation_v1_0_0.py"

    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "cisse_spec_version": "1.1.0",
        "environment": {
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cpu_model": _get_cpu_model(),
            "cpu_logical_cores": os.cpu_count(),
            "ram_total_gib": _get_ram_gib(),
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "rustc_version": _get_rustc_version(),
            "pyyaml_version": getattr(yaml, "__version__", "unknown"),
            "pyhocon_version": _get_pkg_version("pyhocon"),
            "tiktoken_version": getattr(tiktoken, "__version__", None) if tiktoken else None,
            "pyhocon_installed": HoconConfigFactory is not None,
            "protocol": {
                "corpus_trials": 31,
                "corpus_warmup": 5,
                "pyhocon_trials": 15,
                "pyhocon_warmup": 3,
                "scaling_trials": 21,
                "scaling_warmup": 4,
                "bootstrap_resamples": 2000,
                "bootstrap_seed": 42,
                "gc_disabled_during_primary_timing": True,
            },
        },
        "equivalence_methodology": {
            "direct_equality_without_normalization": ["cisse.loads()[-1]", "json.loads()"],
            "normalization_applied_before_equality": (
                "PyYAML SafeLoader and Python tomllib instantiate native datetime objects for "
                "unquoted ISO-8601 timestamps, and pyhocon returns ConfigTree mappings. "
                "verify_semantic_equivalence() converts ConfigTree -> dict and datetime -> UTC "
                "ISO-8601 strings ('YYYY-MM-DDTHH:MM:SSZ') before asserting deep equality, while "
                "recording exact normalized datetime and TOML-omitted null counts."
            ),
            "rust_vs_csafeloader_caveat": (
                "Rust cisse_rs::loads constructs native Rust BTreeMap/Vec/String values in-process, "
                "whereas PyYAML CSafeLoader parses in C (libyaml) and allocates CPython PyObject "
                "containers across the C-API. Speedup ratios between them reflect end-to-end host "
                "deserialization cost rather than isolated C vs. Rust lexer speed."
            ),
            "tokenization_scope": (
                "tiktoken counts measure static offline subword token counts under cl100k_base and "
                "o200k_base; they do not directly measure runtime LLM inference latency or KV-cache allocation."
            ),
        },
        "corpus_provenance": {
            "d1_cloud_k8s_fleet": {
                "category": "parametric_synthetic",
                "origin": "Generated by build_d1_cloud_k8s_fleet(100) in benchmarks/run_benchmarks.py",
                "license": "MIT",
                "conversion_rules": "Shared blocks encoded via #@id (CISSE), inline &/* anchors (YAML), ${templates.*} (HOCON), and inlined trees (JSON/TOML/XML); TOML omits 1 null.",
            },
            "d2_llm_agent_trace": {
                "category": "parametric_synthetic",
                "origin": "Generated by build_d2_llm_agent_trace(100) in benchmarks/run_benchmarks.py",
                "license": "MIT",
                "conversion_rules": "Zero block reuse; escaped quotes and nullable error fields across all formats; TOML omits 96 null fields.",
            },
            "d3_iot_sensor_telemetry": {
                "category": "parametric_synthetic",
                "origin": "Generated by build_d3_iot_sensor_telemetry(120) in benchmarks/run_benchmarks.py",
                "license": "MIT",
                "conversion_rules": "Zero block reuse; numeric vectors tagged RL{}/INT{} in CISSE and untyped arrays in JSON/YAML/TOML/HOCON; 0 null fields.",
            },
            "d4_real_devops_openapi": {
                "category": "in_repository_heterogeneous_bundle",
                "independent_third_party_corpus": False,
                "origin": (
                    "Author-curated in-repository bundle built without procedural loop repetition from "
                    "rust/openapi_v3.yaml and cisseExamples[8..12] in cisse_python_ref_implementation_v1_0_0.py "
                    "(not collected from external third-party production projects)."
                ),
                "license": "MIT",
                "source_files_sha256": {
                    "rust/openapi_v3.yaml": hashlib.sha256(openapi_src.read_bytes()).hexdigest(),
                    "cisse_python_ref_implementation_v1_0_0.py": hashlib.sha256(ref_impl_src.read_bytes()).hexdigest(),
                },
                "conversion_rules": (
                    "OpenAPI paths/schemas projected into route/schema records and single-key PascalCase "
                    "CISSE entity wrappers flattened with explicit entity_kind fields and scalar-first key "
                    "ordering so all 5 typed formats (CISSE, JSON, YAML, HOCON, TOML) decode to an identical "
                    "canonical tree with 0 omitted nulls and 0 datetime conversions."
                ),
            },
        },
        "datasets": {},
        "gc_sensitivity": {},
    }

    for name, files in datasets.items():
        for ext, content in files.items():
            (DATASETS_DIR / f"{name}.{ext}").write_text(content, encoding="utf-8")

    for name, files in datasets.items():
        print(f"\n================ {name} ================")
        equiv = verify_semantic_equivalence(name, files)
        print(
            f"  [Equivalence OK] CISSE==JSON==YAML==HOCON | "
            f"TOML omitted nulls={equiv['toml_omitted_null_fields']} | "
            f"YAML/TOML native datetimes={equiv['yaml_native_datetime_count']}"
        )

        canonical_obj = json.loads(files["json"])
        root_key = next(iter(canonical_obj.keys()))
        cisse_min = minify_cisse(files["cisse"])
        cisse_untagged_min = minify_cisse(
            cisse.dumps(canonical_obj[root_key], entityName=root_key, indent=0)
        )
        json_min = json.dumps(canonical_obj, separators=(",", ":"), ensure_ascii=False)

        tok_cisse_min = count_bpe_tokens(cisse_min)
        tok_cisse_untagged_min = count_bpe_tokens(cisse_untagged_min)
        tok_json_min = count_bpe_tokens(json_min)

        print(
            f"  Minified UTF-8 : CISSE={len(cisse_min.encode('utf-8')):,d} B "
            f"(untagged={len(cisse_untagged_min.encode('utf-8')):,d} B) vs "
            f"JSON={len(json_min.encode('utf-8')):,d} B"
        )
        if tok_cisse_min["cl100k_base"] is not None:
            print(
                f"  Minified BPE   : CISSE cl100k={tok_cisse_min['cl100k_base']:,d} "
                f"(untagged={tok_cisse_untagged_min['cl100k_base']:,d}) vs "
                f"JSON cl100k={tok_json_min['cl100k_base']:,d} | "
                f"o200k CISSE={tok_cisse_min['o200k_base']:,d} vs JSON={tok_json_min['o200k_base']:,d}"
            )

        fmt_metrics: dict[str, Any] = {}
        for ext in ("cisse", "conf", "yaml", "toml", "xml", "json"):
            raw_b = files[ext].encode("utf-8")
            gz_b = len(zlib.compress(raw_b, level=9))
            bpe = count_bpe_tokens(files[ext])
            sha256 = hashlib.sha256(raw_b).hexdigest()
            fmt_metrics[ext] = {
                "raw_bytes": len(raw_b),
                "gzip9_bytes": gz_b,
                "cl100k_base_tokens": bpe["cl100k_base"],
                "o200k_base_tokens": bpe["o200k_base"],
                "sha256": sha256,
            }
            cl_str = f"{bpe['cl100k_base']:6,d}" if bpe["cl100k_base"] is not None else "   n/a"
            o2_str = f"{bpe['o200k_base']:6,d}" if bpe["o200k_base"] is not None else "   n/a"
            print(
                f"  Format [{ext:5s}]: raw={len(raw_b):7,d} B | gzip-9={gz_b:6,d} B | "
                f"cl100k={cl_str} | o200k={o2_str}"
            )

        st_ast = measure_stats(lambda: cisse.parseDocument(files["cisse"], resolveRefs=True), trials=31, warmup=5)
        st_loads = measure_stats(lambda: cisse.loads(files["cisse"]), trials=31, warmup=5)
        st_ysafe = measure_stats(lambda: yaml.load(files["yaml"], Loader=yaml.SafeLoader), trials=31, warmup=5)
        st_ycsafe = measure_stats(lambda: yaml.load(files["yaml"], Loader=yaml.CSafeLoader), trials=31, warmup=5)
        st_toml = measure_stats(lambda: tomllib.loads(files["toml"]), trials=31, warmup=5)
        st_xml = measure_stats(lambda: ET.fromstring(files["xml"]), trials=31, warmup=5)
        st_json = measure_stats(lambda: json.loads(files["json"]), trials=31, warmup=5)
        rust_res = measure_rust_cisse_ms(DATASETS_DIR / f"{name}.cisse", trials=31, warmup=5)

        latencies: dict[str, Any] = {
            "cisse_python_ast_ms": st_ast,
            "cisse_python_loads_ms": st_loads,
            "pyyaml_safeloader_ms": st_ysafe,
            "pyyaml_csafeloader_ms": st_ycsafe,
            "tomllib_loads_ms": st_toml,
            "xml_etree_ms": st_xml,
            "json_loads_ms": st_json,
            "cisse_rust_loads_ms": rust_res,
        }

        if HoconConfigFactory is not None:
            st_hocon = measure_stats(
                lambda: HoconConfigFactory.parse_string(files["conf"]),
                trials=15,
                warmup=3,
            )
            latencies["pyhocon_ms"] = st_hocon

        memory_kib = {
            "cisse_python_ast": measure_peak_memory_kib(
                lambda: cisse.parseDocument(files["cisse"], resolveRefs=True)
            ),
            "cisse_python_loads": measure_peak_memory_kib(lambda: cisse.loads(files["cisse"])),
            "pyyaml_safeloader": measure_peak_memory_kib(
                lambda: yaml.load(files["yaml"], Loader=yaml.SafeLoader)
            ),
            "tomllib_loads": measure_peak_memory_kib(lambda: tomllib.loads(files["toml"])),
            "json_loads": measure_peak_memory_kib(lambda: json.loads(files["json"])),
        }

        ratios_ci95: dict[str, Any] = {
            "pyyaml_safe_over_cisse_loads": bootstrap_ratio_ci(
                st_ysafe["samples_ms"], st_loads["samples_ms"]
            ),
            "cisse_loads_over_tomllib": bootstrap_ratio_ci(
                st_loads["samples_ms"], st_toml["samples_ms"]
            ),
            "cisse_loads_over_json": bootstrap_ratio_ci(
                st_loads["samples_ms"], st_json["samples_ms"]
            ),
            "csafeloader_over_rust_cisse": (
                bootstrap_ratio_ci(st_ycsafe["samples_ms"], rust_res["samples_ms"])
                if rust_res
                else None
            ),
            "rust_cisse_over_json": (
                bootstrap_ratio_ci(rust_res["samples_ms"], st_json["samples_ms"])
                if rust_res
                else None
            ),
        }
        if "pyhocon_ms" in latencies:
            ratios_ci95["pyhocon_over_cisse_loads"] = bootstrap_ratio_ci(
                latencies["pyhocon_ms"]["samples_ms"], st_loads["samples_ms"]
            )

        print(f"  CISSE Python parseDocument (AST) : {st_ast['median']:7.2f} ms (IQR {st_ast['iqr']:5.2f} | peak {memory_kib['cisse_python_ast']['peak_kib']:.0f} KiB)")
        print(f"  CISSE Python loads (dicts/lists) : {st_loads['median']:7.2f} ms (IQR {st_loads['iqr']:5.2f} | peak {memory_kib['cisse_python_loads']['peak_kib']:.0f} KiB)")
        if "pyhocon_ms" in latencies:
            r_h = ratios_ci95["pyhocon_over_cisse_loads"]
            print(
                f"  pyhocon ConfigFactory (HOCON)    : {latencies['pyhocon_ms']['median']:7.2f} ms "
                f"(IQR {latencies['pyhocon_ms']['iqr']:5.2f}) [{r_h['ratio_median']}x, 95% CI {r_h['ci95_low']}-{r_h['ci95_high']}]"
            )
        r_y = ratios_ci95["pyyaml_safe_over_cisse_loads"]
        r_t = ratios_ci95["cisse_loads_over_tomllib"]
        r_j = ratios_ci95["cisse_loads_over_json"]
        print(
            f"  PyYAML SafeLoader (pure Python)  : {st_ysafe['median']:7.2f} ms (IQR {st_ysafe['iqr']:5.2f}) "
            f"[{r_y['ratio_median']}x, 95% CI {r_y['ci95_low']}-{r_y['ci95_high']}]"
        )
        print(
            f"  Python stdlib tomllib.loads      : {st_toml['median']:7.2f} ms (IQR {st_toml['iqr']:5.2f}) "
            f"[CISSE is {r_t['ratio_median']}x slower]"
        )
        if rust_res is not None:
            r_rc = ratios_ci95["csafeloader_over_rust_cisse"]
            print(
                f"  Rust cisse_rs::loads (safe std)  : {rust_res['median']:7.2f} ms (IQR {rust_res['iqr']:5.2f}) "
                f"[CSafeLoader/Rust = {r_rc['ratio_median']}x, 95% CI {r_rc['ci95_low']}-{r_rc['ci95_high']}]"
            )
        print(f"  PyYAML CSafeLoader (C LibYAML)   : {st_ycsafe['median']:7.2f} ms (IQR {st_ycsafe['iqr']:5.2f})")
        print(f"  Python stdlib xml.etree (C Expat): {st_xml['median']:7.2f} ms (IQR {st_xml['iqr']:5.2f})")
        print(
            f"  Python stdlib json.loads (C)     : {st_json['median']:7.2f} ms (IQR {st_json['iqr']:5.2f}) "
            f"[CISSE Python is {r_j['ratio_median']}x slower]"
        )

        report["datasets"][name] = {
            "equivalence": equiv,
            "minified": {
                "cisse_bytes": len(cisse_min.encode("utf-8")),
                "cisse_untagged_bytes": len(cisse_untagged_min.encode("utf-8")),
                "json_bytes": len(json_min.encode("utf-8")),
                "cisse_bpe": tok_cisse_min,
                "cisse_untagged_bpe": tok_cisse_untagged_min,
                "json_bpe": tok_json_min,
            },
            "formats": fmt_metrics,
            "latencies": latencies,
            "memory_kib": memory_kib,
            "ratios_ci95": ratios_ci95,
        }

        # GC-enabled sensitivity check on D1 and D4
        if name in ("d1_cloud_k8s_fleet", "d4_real_devops_openapi"):
            report["gc_sensitivity"][name] = {
                "cisse_python_loads_ms": measure_stats(
                    lambda: cisse.loads(files["cisse"]), trials=21, warmup=3, disable_gc=False
                ),
                "pyyaml_safeloader_ms": measure_stats(
                    lambda: yaml.load(files["yaml"], Loader=yaml.SafeLoader),
                    trials=21,
                    warmup=3,
                    disable_gc=False,
                ),
                "tomllib_loads_ms": measure_stats(
                    lambda: tomllib.loads(files["toml"]), trials=21, warmup=3, disable_gc=False
                ),
                "json_loads_ms": measure_stats(
                    lambda: json.loads(files["json"]), trials=21, warmup=3, disable_gc=False
                ),
            }

    report["scaling"] = run_scaling_benchmarks()
    report["streaming"] = run_streaming_benchmarks()

    RESULTS_JSON_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n_csv = _export_raw_trials_csv(report, RAW_TRIALS_CSV_PATH)
    print(f"\nWrote reproducible benchmark report to {RESULTS_JSON_PATH}")
    print(f"Wrote {n_csv} raw trial observations to {RAW_TRIALS_CSV_PATH}")


if __name__ == "__main__":
    main()
