#!/usr/bin/env python3
r"""
generate_figures.py
Generates publication-grade, pure-vector SVG schematics and empirical benchmark
visualizations for the CISSE v1.1.0 specification paper, reading all quantitative
measurements directly from benchmarks/results.json and exporting to PDF via Inkscape.

Outputs:
  1. figures/fig1_cisse_architecture.svg / .pdf
  2. figures/fig2_empirical_benchmarks.svg / .pdf
  3. figures/fig3_ai_agent_streaming.svg / .pdf
  4. figures/fig4_dag_safety_vs_yaml.svg / .pdf
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
from typing import Any
from xml.sax.saxutils import escape

FONT_SANS = "'Noto Sans', 'DejaVu Sans', Arial, sans-serif"
FONT_MONO = "'Noto Sans Mono', 'DejaVu Sans Mono', monospace"

ROOT = Path(__file__).resolve().parent
RESULTS_PATH = ROOT / "benchmarks" / "results.json"


def esc(text: Any) -> str:
    return escape(str(text), {'"': "&quot;", "'": "&apos;"})


def load_results() -> dict[str, Any]:
    if not RESULTS_PATH.is_file():
        raise FileNotFoundError(
            f"{RESULTS_PATH} not found. Run `python3 benchmarks/run_benchmarks.py` first."
        )
    return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))


_CLIP_COUNTER = 0


def reset_clips() -> None:
    global _CLIP_COUNTER
    _CLIP_COUNTER = 0


def card_panel(
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    accent: str = "#1e3a8a",
    header_bg: str = "#f1f5f9",
    border: str = "#cbd5e1",
    title_color: str = "#0f172a",
    header_h: float = 32.0,
    title_align: str = "middle",
    subtitle: str = "",
) -> str:
    global _CLIP_COUNTER
    _CLIP_COUNTER += 1
    cid = f"cardClip{_CLIP_COUNTER}"
    r = 7.0
    tx = (x + w / 2.0) if title_align == "middle" else (x + 12.0)
    parts = [
        f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/></clipPath>',
        f'<rect x="{x + 2}" y="{y + 2.5}" width="{w}" height="{h}" rx="{r}" fill="#0f172a" fill-opacity="0.045"/>',
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="#ffffff"/>',
        f'<g clip-path="url(#{cid})">'
        f'<rect x="{x}" y="{y}" width="{w}" height="{header_h}" fill="{header_bg}"/>'
        f'<rect x="{x}" y="{y}" width="{w}" height="4.0" fill="{accent}"/>'
        f"</g>",
        f'<line x1="{x}" y1="{y + header_h}" x2="{x + w}" y2="{y + header_h}" stroke="{border}" stroke-width="1.1"/>',
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="none" stroke="{border}" stroke-width="1.3"/>',
    ]
    if subtitle:
        parts.append(
            f'<text x="{tx}" y="{y + 16.5}" text-anchor="{title_align}" font-family="{FONT_SANS}" '
            f'font-size="12.0" font-weight="700" fill="{title_color}">{esc(title)}</text>'
        )
        parts.append(
            f'<text x="{tx}" y="{y + 29.5}" text-anchor="{title_align}" font-family="{FONT_SANS}" '
            f'font-size="9.6" fill="#475569">{esc(subtitle)}</text>'
        )
    else:
        parts.append(
            f'<text x="{tx}" y="{y + header_h / 2.0 + 5.0}" text-anchor="{title_align}" font-family="{FONT_SANS}" '
            f'font-size="12.5" font-weight="700" fill="{title_color}">{esc(title)}</text>'
        )
    return "\n  ".join(parts)


def sub_box(
    x: float,
    y: float,
    w: float,
    h: float,
    bg: str,
    border: str,
    left_stripe: str = "",
    rx: float = 5.0,
    dashed: bool = False,
) -> str:
    dash = ' stroke-dasharray="4,3"' if dashed else ""
    out = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}" stroke="{border}" stroke-width="1.2"{dash}/>'
    ]
    if left_stripe:
        out.append(
            f'<rect x="{x + 1.5}" y="{y + 4}" width="3.2" height="{h - 8}" rx="1.5" fill="{left_stripe}"/>'
        )
    return "\n  ".join(out)


def arrow_defs() -> str:
    markers = [
        ("arrSlate", "#334155"),
        ("arrBlue", "#1d4ed8"),
        ("arrGreen", "#059669"),
        ("arrRed", "#dc2626"),
        ("arrAmber", "#d97706"),
        ("arrPurple", "#7c3aed"),
    ]
    out = ["<defs>"]
    for mid, col in markers:
        out.append(
            f'    <marker id="{mid}" viewBox="0 0 10 10" refX="8" refY="5" '
            f'markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse">'
            f'<path d="M 0 1.2 L 8.5 5 L 0 8.8 z" fill="{col}"/></marker>'
        )
    out.append("  </defs>")
    return "\n".join(out)


# ==============================================================================
# FIGURE 1: Parsing Stages, Resource Limits, and Output Paths
# ==============================================================================
def create_fig1_architecture() -> None:
    reset_clips()
    W, H = 780, 434
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f"  {arrow_defs()}",
        f'  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>',
        f'  <line x1="14" y1="21.5" x2="128" y2="21.5" stroke="#94a3b8" stroke-width="1.1"/>',
        f'  <text x="{W / 2}" y="25.5" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" letter-spacing="0.4" fill="#1e3a8a">'
        f"CISSE v1.1.0 PARSING STAGES, RESOURCE LIMITS, AND OUTPUT PATHS</text>",
        f'  <line x1="{W - 128}" y1="21.5" x2="{W - 14}" y2="21.5" stroke="#94a3b8" stroke-width="1.1"/>',
    ]

    # ---- Stage 1: Byte Input & Validation ----
    x1, y0, w1, hc = 12, 38, 158, 340
    out.append("  " + card_panel(x1, y0, w1, hc, "1. Input Validation", accent="#1e3a8a"))

    bx, bw = x1 + 9, w1 - 18
    out.append("  " + sub_box(bx, 80, bw, 62, "#eff6ff", "#93c5fd"))
    out.append(f'  <text x="{bx + bw/2}" y="99" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.8" font-weight="700" fill="#1e3a8a">UTF-8 Input</text>')
    out.append(f'  <text x="{bx + bw/2}" y="116" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" fill="#1d4ed8">.cisse / HTTP body</text>')
    out.append(f'  <text x="{bx + bw/2}" y="132" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#475569">Raw byte length B</text>')

    out.append(f'  <line x1="{bx + bw/2}" y1="142" x2="{bx + bw/2}" y2="156" stroke="#475569" stroke-width="1.5" marker-end="url(#arrSlate)"/>')

    out.append("  " + sub_box(bx, 158, bw, 88, "#fffbeb", "#f59e0b", left_stripe="#d97706"))
    out.append(f'  <text x="{bx + bw/2 + 2}" y="176" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" fill="#92400e">Pre-Decode Byte Cap</text>')
    out.append(f'  <text x="{bx + bw/2 + 2}" y="194" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" font-weight="700" fill="#b45309">len(B) ≤ max_bytes</text>')
    out.append(f'  <text x="{bx + bw/2 + 2}" y="211" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.2" fill="#78350f">10 MiB default in O(1)</text>')
    out.append(f'  <text x="{bx + bw/2 + 2}" y="228" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.6" fill="#92400e">HTTP 411/413/431/501</text>')

    out.append(f'  <line x1="{bx + bw/2}" y1="246" x2="{bx + bw/2}" y2="260" stroke="#475569" stroke-width="1.5" marker-end="url(#arrSlate)"/>')

    out.append("  " + sub_box(bx, 262, bw, 104, "#fff1f2", "#fda4af"))
    out.append(f'  <text x="{bx + bw/2}" y="281" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" fill="#881337">Encoding Checks</text>')
    out.append(f'  <text x="{bx + bw/2}" y="298" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.2" fill="#334155">Valid UTF-8 decode</text>')
    out.append(f'  <text x="{bx + bw/2}" y="316" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#9f1239">Reject surrogates &amp; ctl:</text>')
    out.append(f'  <text x="{bx + bw/2}" y="334" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#be123c">U+D800–U+DFFF</text>')
    out.append(f'  <text x="{bx + bw/2}" y="351" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#be123c">0x00–0x1F, 0x7F</text>')

    out.append(f'  <line x1="{x1 + w1}" y1="208" x2="{x1 + w1 + 20}" y2="208" stroke="#334155" stroke-width="2" marker-end="url(#arrSlate)"/>')

    # ---- Stage 2: Scanner ----
    x2, w2 = 192, 174
    out.append("  " + card_panel(x2, y0, w2, hc, "2. Scanner (Lexer)", accent="#059669"))
    bx2, bw2 = x2 + 9, w2 - 18

    out.append("  " + sub_box(bx2, 80, bw2, 70, "#f0fdf4", "#86efac"))
    out.append(f'  <text x="{bx2 + bw2/2}" y="99" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#14532d">Regex-Chunk Lexing</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="117" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" fill="#15803d">Pattern.match(s, p)</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="135" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#166534">Contiguous token runs</text>')

    out.append(f'  <line x1="{bx2 + bw2/2}" y1="150" x2="{bx2 + bw2/2}" y2="163" stroke="#475569" stroke-width="1.5" marker-end="url(#arrSlate)"/>')

    out.append("  " + sub_box(bx2, 165, bw2, 118, "#f0f9ff", "#7dd3fc"))
    out.append(f'  <text x="{bx2 + bw2/2}" y="183" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" fill="#0c4a6e">Scalar Inference Infer(w)</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="201" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.8" fill="#0369a1">1. &quot;...&quot; → STR</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="217" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.8" fill="#0369a1">2. true | false → BLN</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="233" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.8" fill="#0369a1">3. null → NUL</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="250" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.8" font-weight="700" fill="#0284c7">4. TST → DT → RL → INT</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="269" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.8" fill="#334155">Explicit: <tspan font-family="{FONT_MONO}" font-weight="700">DGT | CHR | WD</tspan></text>')

    out.append(f'  <line x1="{bx2 + bw2/2}" y1="283" x2="{bx2 + bw2/2}" y2="296" stroke="#475569" stroke-width="1.5" marker-end="url(#arrSlate)"/>')

    out.append("  " + sub_box(bx2, 298, bw2, 68, "#faf5ff", "#d8b4fe"))
    out.append(f'  <text x="{bx2 + bw2/2}" y="316" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" fill="#581c87">Colon &amp; Trivia Rules</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="334" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#6b21a8">ISO-8601 TST pre-match</text>')
    out.append(f'  <text x="{bx2 + bw2/2}" y="352" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#7e22ce">[ ] {{ }} : , | # //</text>')

    out.append(f'  <line x1="{x2 + w2}" y1="208" x2="{x2 + w2 + 20}" y2="208" stroke="#334155" stroke-width="2" marker-end="url(#arrSlate)"/>')

    # ---- Stage 3: Parser & Reference Graph ----
    x3, w3 = 388, 178
    out.append("  " + card_panel(x3, y0, w3, hc, "3. Parser & Ref DAG", accent="#0d9488"))
    bx3, bw3 = x3 + 9, w3 - 18

    out.append("  " + sub_box(bx3, 80, bw3, 70, "#eff6ff", "#93c5fd"))
    out.append(f'  <text x="{bx3 + bw3/2}" y="99" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#1e3a8a">Recursive Descent</text>')
    out.append(f'  <text x="{bx3 + bw3/2}" y="117" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.2" fill="#1d4ed8">2-token header lookahead</text>')
    out.append(f'  <text x="{bx3 + bw3/2}" y="135" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" fill="#2563eb">[ID: …] &amp; TYPE{{…}}</text>')

    out.append(f'  <line x1="{bx3 + bw3/2}" y1="150" x2="{bx3 + bw3/2}" y2="163" stroke="#475569" stroke-width="1.5" marker-end="url(#arrSlate)"/>')

    out.append("  " + sub_box(bx3, 165, bw3, 76, "#fffbeb", "#f59e0b", left_stripe="#d97706"))
    out.append(f'  <text x="{bx3 + bw3/2 + 2}" y="183" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" fill="#92400e">Parser Limits</text>')
    out.append(f'  <text x="{bx3 + bw3/2 + 2}" y="201" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#b45309">depth ≤ 64 | items ≤ 100k</text>')
    out.append(f'  <text x="{bx3 + bw3/2 + 2}" y="218" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#78350f">1 MiB string limit</text>')
    out.append(f'  <text x="{bx3 + bw3/2 + 2}" y="233" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.8" fill="#92400e">Duplicate keys rejected</text>')

    out.append(f'  <line x1="{bx3 + bw3/2}" y1="241" x2="{bx3 + bw3/2}" y2="254" stroke="#475569" stroke-width="1.5" marker-end="url(#arrSlate)"/>')

    out.append("  " + sub_box(bx3, 256, bw3, 110, "#f0fdfa", "#5eead4"))
    out.append(f'  <text x="{bx3 + bw3/2}" y="275" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#134e4a">Acyclic #@id Resolver</text>')
    out.append(f'  <text x="{bx3 + bw3/2}" y="293" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.2" fill="#0f766e">Memoized DFS lookup</text>')
    out.append(f'  <text x="{bx3 + bw3/2}" y="311" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" font-weight="700" fill="#0d9488">Θ(B + |V| + |E|) time</text>')
    out.append(f'  <text x="{bx3 + bw3/2}" y="329" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#334155">Active <tspan font-family="{FONT_MONO}">visiting</tspan> set:</text>')
    out.append(f'  <text x="{bx3 + bw3/2}" y="347" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" font-weight="700" fill="#be123c">Rejects cycles &amp; fwd refs</text>')

    out.append(f'  <path d="M {x3 + w3},195 L 579,195 L 579,130 L 590,130" fill="none" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arrBlue)"/>')
    out.append(f'  <path d="M {x3 + w3},295 L 579,295 L 579,276 L 590,276" fill="none" stroke="#059669" stroke-width="2" marker-end="url(#arrGreen)"/>')

    # ---- Stage 4: Output Paths ----
    x4, w4 = 592, 176
    out.append("  " + card_panel(x4, y0, w4, hc, "4. Output Paths", accent="#7c3aed"))
    bx4, bw4 = x4 + 9, w4 - 18

    out.append("  " + sub_box(bx4, 80, bw4, 102, "#eff6ff", "#60a5fa"))
    out.append(f'  <text x="{bx4 + bw4/2}" y="99" text-anchor="middle" font-family="{FONT_MONO}" font-size="11.2" font-weight="700" fill="#1e3a8a">parseDocument()</text>')
    out.append(f'  <text x="{bx4 + bw4/2}" y="117" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.8" font-weight="700" fill="#1e40af">Frozen AST (DAG)</text>')
    out.append(f'  <text x="{bx4 + bw4/2}" y="134" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#1d4ed8">Shared immutable nodes</text>')
    out.append(f'  <text x="{bx4 + bw4/2}" y="152" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#1e3a8a">Time:  Θ(B + n)</text>')
    out.append(f'  <text x="{bx4 + bw4/2}" y="169" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#1e3a8a">Space: Θ(|V|)</text>')

    out.append("  " + sub_box(bx4, 194, bw4, 172, "#f0fdf4", "#4ade80"))
    out.append(f'  <text x="{bx4 + bw4/2}" y="213" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.8" font-weight="700" fill="#14532d">loads() / to_json()</text>')
    out.append(f'  <text x="{bx4 + bw4/2}" y="231" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.8" font-weight="700" fill="#166534">Unaliased Host Tree</text>')
    out.append(f'  <text x="{bx4 + bw4/2}" y="248" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#15803d">Isolated dict / Rust Value</text>')

    gx, gy, gw, gh = bx4 + 6, 258, bw4 - 12, 98
    out.append("  " + sub_box(gx, gy, gw, gh, "#fffbeb", "#f59e0b", left_stripe="#d97706", rx=4.0))
    out.append(f'  <text x="{gx + gw/2 + 2}" y="{gy + 18}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.5" font-weight="700" fill="#92400e">Expansion Cap</text>')
    out.append(f'  <text x="{gx + gw/2 + 2}" y="{gy + 35}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.8" font-weight="700" fill="#b45309">ProjectionBudget</text>')
    out.append(f'  <text x="{gx + gw/2 + 2}" y="{gy + 52}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#78350f">N<tspan dy="3" font-size="8">max</tspan><tspan dy="-3">&#160;= 250,000</tspan></text>')
    out.append(f'  <text x="{gx + gw/2 + 2}" y="{gy + 70}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" font-weight="700" fill="#92400e">Caps O(k<tspan dy="-4" font-size="8.0">d</tspan><tspan dy="4">) unfolding</tspan></text>')
    out.append(f'  <text x="{gx + gw/2 + 2}" y="{gy + 86}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.8" fill="#78350f">and post-expansion depth</text>')

    # ---- Bottom Implementation Bar (exact verified SLOC) ----
    by, bh = 388, 36
    out.append(f'  <rect x="12" y="{by}" width="756" height="{bh}" rx="6" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.2"/>')
    out.append(f'  <line x1="254" y1="{by + 6}" x2="254" y2="{by + bh - 6}" stroke="#cbd5e1" stroke-width="1"/>')
    out.append(f'  <line x1="522" y1="{by + 6}" x2="522" y2="{by + bh - 6}" stroke="#cbd5e1" stroke-width="1"/>')

    out.append(
        f'  <text x="133" y="{by + 15}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.8" font-weight="700" fill="#1e3a8a">Python 3.12 Reference</text>'
        f'  <text x="133" y="{by + 29}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.5" fill="#475569">stdlib only (884 core SLOC)</text>'
    )
    out.append(
        f'  <text x="388" y="{by + 15}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.8" font-weight="700" fill="#b45309">Safe Rust Crate (cisse_rs)</text>'
        f'  <text x="388" y="{by + 29}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.5" fill="#475569">1,773 core SLOC + OpenAPI HTTP</text>'
    )
    out.append(
        f'  <text x="645" y="{by + 15}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.8" font-weight="700" fill="#065f46">LLM Tooling (cisse_ai.py)</text>'
        f'  <text x="645" y="{by + 29}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.5" fill="#475569">GBNF grammar + framed stream</text>'
    )

    out.append("</svg>")
    os.makedirs(ROOT / "figures", exist_ok=True)
    (ROOT / "figures" / "fig1_cisse_architecture.svg").write_text("\n".join(out), encoding="utf-8")
    print("Wrote figures/fig1_cisse_architecture.svg")


# ==============================================================================
# FIGURE 2: Data-Driven 4-Panel Empirical Measurements (from results.json)
# ==============================================================================
def create_fig2_benchmarks(results: dict[str, Any]) -> None:
    reset_clips()
    ds = results["datasets"]
    sc500 = results["scaling"]["cluster_sizes"]["500"]

    W, H = 780, 586
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>',
    ]

    ds_order = [
        ("d1_cloud_k8s_fleet", "D1 K8s", "(factored)"),
        ("d2_llm_agent_trace", "D2 LLM", "(flat)"),
        ("d3_iot_sensor_telemetry", "D3 IoT", "(flat)"),
        ("d4_real_devops_openapi", "D4 Repo", "(OpenAPI)"),
    ]

    # ------------------------------------------------------------------
    # PANEL (a): Pure-Python Parser Median Latency + IQR (Log10 scale, ms)
    # ------------------------------------------------------------------
    px1, py1, pw, ph1 = 12, 12, 372, 294
    out.append(
        "  "
        + card_panel(
            px1,
            py1,
            pw,
            ph1,
            "(a) Pure-Python Parse Latency (Median & IQR, ms)",
            accent="#1e3a8a",
            header_h=38,
            subtitle="Log₁₀ scale across D1–D4 (31 trials, 15 for pyhocon; whiskers: p25–p75)",
        )
    )

    leg_a = [
        (px1 + 14, "#2563eb", "CISSE loads"),
        (px1 + 104, "#0284c7", "tomllib"),
        (px1 + 172, "#ea580c", "PyYAML Safe"),
        (px1 + 272, "#dc2626", "pyhocon"),
    ]
    for lx, lcol, ltxt in leg_a:
        out.append(f'  <rect x="{lx}" y="{py1 + 45}" width="9" height="9" rx="2" fill="{lcol}"/>')
        out.append(f'  <text x="{lx + 13}" y="{py1 + 53}" font-family="{FONT_SANS}" font-size="9.6" font-weight="600" fill="#1e293b">{esc(ltxt)}</text>')

    ax0, aw = px1 + 62, 200.0
    log_min, log_max = math.log10(1.5), math.log10(1000.0)

    def x_log(val: float) -> float:
        return ax0 + aw * (math.log10(max(val, 1.5)) - log_min) / (log_max - log_min)

    grid_top, grid_bot = py1 + 61, py1 + 273
    for tick in [2, 10, 50, 200, 800]:
        tx = x_log(tick)
        out.append(f'  <line x1="{tx:.1f}" y1="{grid_top}" x2="{tx:.1f}" y2="{grid_bot}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,2"/>')
        out.append(f'  <text x="{tx:.1f}" y="{grid_bot + 13}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.2" fill="#64748b">{tick}</text>')
    out.append(f'  <line x1="{ax0}" y1="{grid_top}" x2="{ax0}" y2="{grid_bot}" stroke="#94a3b8" stroke-width="1.2"/>')

    for gi, (dkey, dname, dsub) in enumerate(ds_order):
        gy = py1 + 65 + gi * 51.5
        lat = ds[dkey]["latencies"]
        out.append(f'  <text x="{ax0 - 6}" y="{gy + 20}" text-anchor="end" font-family="{FONT_SANS}" font-size="10.2" font-weight="700" fill="#0f172a">{esc(dname)}</text>')
        out.append(f'  <text x="{ax0 - 6}" y="{gy + 32}" text-anchor="end" font-family="{FONT_SANS}" font-size="8.6" fill="#64748b">{esc(dsub)}</text>')
        bars = [
            (lat["cisse_python_loads_ms"], "#2563eb", "#1e3a8a", "700"),
            (lat["tomllib_loads_ms"], "#0284c7", "#0369a1", "400"),
            (lat["pyyaml_safeloader_ms"], "#ea580c", "#c2410c", "600"),
            (lat["pyhocon_ms"], "#dc2626", "#991b1b", "600"),
        ]
        for bi, (st, bcol, tcol, tw) in enumerate(bars):
            by = gy + bi * 11.2
            med = st["median"]
            bw_px = max(3.0, x_log(med) - ax0)
            out.append(f'  <rect x="{ax0}" y="{by:.1f}" width="{bw_px:.1f}" height="9.2" rx="1.8" fill="{bcol}"/>')
            # IQR whisker (p25 to p75)
            x_p25 = x_log(st["p25"])
            x_p75 = x_log(st["p75"])
            if x_p75 - x_p25 >= 1.2:
                my = by + 4.6
                out.append(f'  <line x1="{x_p25:.1f}" y1="{my:.1f}" x2="{x_p75:.1f}" y2="{my:.1f}" stroke="#0f172a" stroke-width="1.2"/>')
                out.append(f'  <line x1="{x_p25:.1f}" y1="{my - 2.2:.1f}" x2="{x_p25:.1f}" y2="{my + 2.2:.1f}" stroke="#0f172a" stroke-width="1.0"/>')
                out.append(f'  <line x1="{x_p75:.1f}" y1="{my - 2.2:.1f}" x2="{x_p75:.1f}" y2="{my + 2.2:.1f}" stroke="#0f172a" stroke-width="1.0"/>')
            lbl = f"{med:.0f} ms" if med >= 100 else f"{med:.1f} ms"
            out.append(
                f'  <text x="{max(ax0 + bw_px, x_p75) + 4.0:.1f}" y="{by + 7.8:.1f}" font-family="{FONT_MONO}" '
                f'font-size="8.8" font-weight="{tw}" fill="{tcol}">{esc(lbl)}</text>'
            )

    # ------------------------------------------------------------------
    # PANEL (b): Compiled Native / C-Extension Latency (Linear scale, ms)
    # ------------------------------------------------------------------
    px2, py2 = 396, 12
    out.append(
        "  "
        + card_panel(
            px2,
            py2,
            pw,
            ph1,
            "(b) Compiled / C-Extension Latency (Median & IQR, ms)",
            accent="#059669",
            header_h=38,
            subtitle="Note: cisse_rs builds Rust values; CSafeLoader builds CPython PyObjects",
        )
    )

    leg_b = [
        (px2 + 12, "#059669", "Rust cisse_rs"),
        (px2 + 106, "#ea580c", "C LibYAML"),
        (px2 + 188, "#64748b", "C Expat XML"),
        (px2 + 282, "#475569", "C json"),
    ]
    for lx, lcol, ltxt in leg_b:
        out.append(f'  <rect x="{lx}" y="{py2 + 45}" width="9" height="9" rx="2" fill="{lcol}"/>')
        out.append(f'  <text x="{lx + 12}" y="{py2 + 53}" font-family="{FONT_SANS}" font-size="9.5" font-weight="600" fill="#1e293b">{esc(ltxt)}</text>')

    bx0, bw_lin = px2 + 62, 224.0
    max_ms_b = 12.5

    def x_lin_b(val: float) -> float:
        return bx0 + bw_lin * (val / max_ms_b)

    for tick in [0, 3, 6, 9, 12]:
        tx = x_lin_b(tick)
        out.append(f'  <line x1="{tx:.1f}" y1="{grid_top}" x2="{tx:.1f}" y2="{grid_bot}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,2"/>')
        out.append(f'  <text x="{tx:.1f}" y="{grid_bot + 13}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.2" fill="#64748b">{tick} ms</text>')
    out.append(f'  <line x1="{bx0}" y1="{grid_top}" x2="{bx0}" y2="{grid_bot}" stroke="#94a3b8" stroke-width="1.2"/>')

    for gi, (dkey, dname, dsub) in enumerate(ds_order):
        gy = py2 + 65 + gi * 51.5
        lat = ds[dkey]["latencies"]
        out.append(f'  <text x="{bx0 - 6}" y="{gy + 20}" text-anchor="end" font-family="{FONT_SANS}" font-size="10.2" font-weight="700" fill="#0f172a">{esc(dname)}</text>')
        out.append(f'  <text x="{bx0 - 6}" y="{gy + 32}" text-anchor="end" font-family="{FONT_SANS}" font-size="8.6" fill="#64748b">{esc(dsub)}</text>')
        bars = [
            (lat["cisse_rust_loads_ms"], "#059669", "#065f46", "700"),
            (lat["pyyaml_csafeloader_ms"], "#ea580c", "#c2410c", "600"),
            (lat["xml_etree_ms"], "#64748b", "#475569", "400"),
            (lat["json_loads_ms"], "#475569", "#1e293b", "600"),
        ]
        for bi, (st, bcol, tcol, tw) in enumerate(bars):
            by = gy + bi * 11.2
            med = st["median"]
            bw_px = max(2.2, x_lin_b(med) - bx0)
            out.append(f'  <rect x="{bx0}" y="{by:.1f}" width="{bw_px:.1f}" height="9.2" rx="1.8" fill="{bcol}"/>')
            x_p25 = x_lin_b(st["p25"])
            x_p75 = x_lin_b(st["p75"])
            if x_p75 - x_p25 >= 1.2:
                my = by + 4.6
                out.append(f'  <line x1="{x_p25:.1f}" y1="{my:.1f}" x2="{x_p75:.1f}" y2="{my:.1f}" stroke="#0f172a" stroke-width="1.2"/>')
                out.append(f'  <line x1="{x_p25:.1f}" y1="{my - 2.2:.1f}" x2="{x_p25:.1f}" y2="{my + 2.2:.1f}" stroke="#0f172a" stroke-width="1.0"/>')
                out.append(f'  <line x1="{x_p75:.1f}" y1="{my - 2.2:.1f}" x2="{x_p75:.1f}" y2="{my + 2.2:.1f}" stroke="#0f172a" stroke-width="1.0"/>')
            out.append(
                f'  <text x="{max(bx0 + bw_px, x_p75) + 4.0:.1f}" y="{by + 7.8:.1f}" font-family="{FONT_MONO}" '
                f'font-size="8.8" font-weight="{tw}" fill="{tcol}">{med:.2f} ms</text>'
            )

    # ------------------------------------------------------------------
    # PANEL (c): Offline cl100k_base Tokens Relative to Minified JSON (=100%)
    #            Showing BOTH Factored D1 AND Unfactored D2-D4 Honestly
    # ------------------------------------------------------------------
    py3, ph3 = 318, 256
    out.append(
        "  "
        + card_panel(
            px1,
            py3,
            pw,
            ph3,
            "(c) Offline cl100k_base Tokens vs. Minified JSON (=100%)",
            accent="#0d9488",
            header_h=38,
            subtitle="Shows factored reuse win (D1) vs. unfactored parity/tag cost (D2–D4)",
        )
    )

    leg_c = [
        (px1 + 14, "#059669", "CISSE min"),
        (px1 + 92, "#3b82f6", "CISSE min (untagged)"),
        (px1 + 226, "#ea580c", "YAML fmt"),
        (px1 + 298, "#94a3b8", "JSON fmt"),
    ]
    for lx, lcol, ltxt in leg_c:
        out.append(f'  <rect x="{lx}" y="{py3 + 45}" width="9" height="9" rx="2" fill="{lcol}"/>')
        out.append(f'  <text x="{lx + 12}" y="{py3 + 53}" font-family="{FONT_SANS}" font-size="9.0" font-weight="600" fill="#1e293b">{esc(ltxt)}</text>')

    cx0, cw_lin = px1 + 60, 240.0
    max_pct = 175.0
    cg_top, cg_bot = py3 + 61, py3 + 235

    for tick in [0, 50, 100, 150]:
        tx = cx0 + cw_lin * (tick / max_pct)
        stroke = "#475569" if tick == 100 else "#e2e8f0"
        sw_l = "1.3" if tick == 100 else "1.0"
        out.append(f'  <line x1="{tx:.1f}" y1="{cg_top}" x2="{tx:.1f}" y2="{cg_bot}" stroke="{stroke}" stroke-width="{sw_l}" stroke-dasharray="3,2"/>')
        lbl_t = "100%" if tick == 100 else f"{tick}%"
        fw_t = "700" if tick == 100 else "400"
        out.append(f'  <text x="{tx:.1f}" y="{cg_bot + 13}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.8" font-weight="{fw_t}" fill="#475569">{lbl_t}</text>')
    out.append(f'  <line x1="{cx0}" y1="{cg_top}" x2="{cx0}" y2="{cg_bot}" stroke="#94a3b8" stroke-width="1.2"/>')

    for gi, (dkey, dname, dsub) in enumerate(ds_order):
        gy = py3 + 64 + gi * 42.5
        base = ds[dkey]["minified"]["json_bpe"]["cl100k_base"]
        p_cmin = 100.0 * ds[dkey]["minified"]["cisse_bpe"]["cl100k_base"] / base
        p_cunt = 100.0 * ds[dkey]["minified"]["cisse_untagged_bpe"]["cl100k_base"] / base
        p_yfmt = 100.0 * ds[dkey]["formats"]["yaml"]["cl100k_base_tokens"] / base
        p_jfmt = 100.0 * ds[dkey]["formats"]["json"]["cl100k_base_tokens"] / base

        out.append(f'  <text x="{cx0 - 6}" y="{gy + 16}" text-anchor="end" font-family="{FONT_SANS}" font-size="10.0" font-weight="700" fill="#0f172a">{esc(dname)}</text>')
        out.append(f'  <text x="{cx0 - 6}" y="{gy + 28}" text-anchor="end" font-family="{FONT_SANS}" font-size="8.4" fill="#64748b">{esc(dsub)}</text>')
        bars = [
            (p_cmin, "#059669", "#065f46", "700"),
            (p_cunt, "#3b82f6", "#1d4ed8", "600"),
            (p_yfmt, "#ea580c", "#9a3412", "400"),
            (p_jfmt, "#94a3b8", "#475569", "400"),
        ]
        for bi, (pct_v, bcol, tcol, tw) in enumerate(bars):
            by = gy + bi * 9.5
            bw_px = cw_lin * (pct_v / max_pct)
            out.append(f'  <rect x="{cx0}" y="{by:.1f}" width="{bw_px:.1f}" height="8.0" rx="1.5" fill="{bcol}"/>')
            out.append(
                f'  <text x="{cx0 + bw_px + 3.5:.1f}" y="{by + 6.9:.1f}" font-family="{FONT_MONO}" '
                f'font-size="8.2" font-weight="{tw}" fill="{tcol}">{pct_v:.1f}%</text>'
            )

    # ------------------------------------------------------------------
    # PANEL (d): Python Heap Peak vs. Retained Memory (tracemalloc, KiB)
    # ------------------------------------------------------------------
    out.append(
        "  "
        + card_panel(
            px2,
            py3,
            pw,
            ph3,
            "(d) Python Heap Peak vs. Retained (N=500 Cluster, KiB)",
            accent="#7c3aed",
            header_h=38,
            subtitle="tracemalloc: PyYAML has higher parse peak; aliasing reduces retained heap",
        )
    )

    out.append(f'  <rect x="{px2 + 16}" y="{py3 + 45}" width="10" height="9" rx="1.8" fill="#334155"/>')
    out.append(f'  <text x="{px2 + 30}" y="{py3 + 53}" font-family="{FONT_SANS}" font-size="9.0" font-weight="600" fill="#1e293b">Dark bar: Peak during parse (KiB)</text>')
    out.append(f'  <rect x="{px2 + 196}" y="{py3 + 45}" width="10" height="9" rx="1.8" fill="#e2e8f0" stroke="#475569" stroke-width="0.9"/>')
    out.append(f'  <text x="{px2 + 210}" y="{py3 + 53}" font-family="{FONT_SANS}" font-size="9.0" font-weight="600" fill="#1e293b">Light bar: Retained heap (KiB)</text>')

    dx0, dw_lin = px2 + 108, 194.0
    max_kib = 2600.0

    for tick in [0, 500, 1000, 1500, 2000, 2500]:
        tx = dx0 + dw_lin * (tick / max_kib)
        out.append(f'  <line x1="{tx:.1f}" y1="{cg_top}" x2="{tx:.1f}" y2="{cg_bot}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,2"/>')
        lbl_k = f"{tick // 1000}.5k" if tick % 1000 == 500 else (f"{tick // 1000}k" if tick > 0 else "0")
        out.append(f'  <text x="{tx:.1f}" y="{cg_bot + 13}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.8" fill="#64748b">{lbl_k}</text>')
    out.append(f'  <line x1="{dx0}" y1="{cg_top}" x2="{dx0}" y2="{cg_bot}" stroke="#94a3b8" stroke-width="1.2"/>')

    mem500 = sc500["memory_kib"]
    mem_rows = [
        ("PyYAML Safe (anch)", mem500["pyyaml_safeloader_anchored"], "#ea580c", "#fed7aa"),
        ("CISSE loads (inl)", mem500["cisse_python_loads_inlined"], "#2563eb", "#bfdbfe"),
        ("CISSE loads (fact)", mem500["cisse_python_loads_factored"], "#1d4ed8", "#93c5fd"),
        ("CISSE AST (fact)", mem500["cisse_python_ast"], "#059669", "#a7f3d0"),
        ("tomllib (inl)", mem500["tomllib_loads"], "#0284c7", "#bae6fd"),
        ("json.loads (C)", mem500["json_loads"], "#475569", "#cbd5e1"),
    ]
    for ri, (label, mrec, col_pk, col_ret) in enumerate(mem_rows):
        ry = py3 + 66 + ri * 28.0
        pk = mrec["peak_kib"]
        ret = mrec["retained_kib"]
        w_pk = dw_lin * (pk / max_kib)
        w_ret = dw_lin * (ret / max_kib)
        out.append(f'  <text x="{dx0 - 6}" y="{ry + 13:.1f}" text-anchor="end" font-family="{FONT_SANS}" font-size="9.4" font-weight="600" fill="#1e293b">{esc(label)}</text>')
        out.append(f'  <rect x="{dx0}" y="{ry:.1f}" width="{w_pk:.1f}" height="10.0" rx="1.8" fill="{col_pk}"/>')
        out.append(f'  <rect x="{dx0}" y="{ry + 11.2:.1f}" width="{w_ret:.1f}" height="8.5" rx="1.8" fill="{col_ret}" stroke="{col_pk}" stroke-width="0.6"/>')
        out.append(
            f'  <text x="{dx0 + w_pk + 4:.1f}" y="{ry + 9.0:.1f}" font-family="{FONT_MONO}" font-size="8.4" font-weight="700" fill="#0f172a">{pk:.0f}</text>'
        )
        out.append(
            f'  <text x="{dx0 + w_ret + 4:.1f}" y="{ry + 18.6:.1f}" font-family="{FONT_MONO}" font-size="8.0" fill="#475569">({ret:.0f})</text>'
        )

    out.append("</svg>")
    (ROOT / "figures" / "fig2_empirical_benchmarks.svg").write_text("\n".join(out), encoding="utf-8")
    print("Wrote figures/fig2_empirical_benchmarks.svg")


# ==============================================================================
# FIGURE 3: GBNF Constrained Decoding & Measured Streaming Microbenchmark
# ==============================================================================
def create_fig3_ai_streaming(results: dict[str, Any]) -> None:
    reset_clips()
    st = results["streaming"]
    buf = st["buffer_invariance"]
    k5 = st["k500_comparison"]

    W, H = 780, 444
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f"  {arrow_defs()}",
        f'  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>',
    ]

    # ---- Panel (a): GBNF Logit Masking ----
    out.append(
        "  "
        + card_panel(
            12,
            12,
            756,
            172,
            "(a) Constrained Decoding via Fixed-Schema LL(1) GBNF (Syntactic Validity Only)",
            accent="#1e3a8a",
            header_h=30,
            title_align="start",
        )
    )

    by, bh = 50, 94
    s1x, s1w = 24, 158
    out.append("  " + sub_box(s1x, by, s1w, bh, "#eff6ff", "#93c5fd"))
    out.append(f'  <text x="{s1x + s1w/2}" y="{by + 19}" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#1e3a8a">Language Model</text>')
    out.append(f'  <text x="{s1x + s1w/2}" y="{by + 36}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.2" fill="#1d4ed8">Decode step t</text>')
    out.append(
        f'  <text x="{s1x + s1w/2}" y="{by + 53}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" fill="#1e40af">'
        f'Logits z<tspan dy="3" font-size="8">t</tspan><tspan dy="-3">&#160;∈ ℝ</tspan><tspan dy="-4" font-size="8">|V|</tspan></text>'
    )
    bars1 = [(14, "#3b82f6"), (22, "#ef4444"), (18, "#3b82f6"), (20, "#ef4444"), (11, "#3b82f6"), (16, "#ef4444")]
    hx0 = s1x + 38
    out.append(f'  <line x1="{hx0 - 4}" y1="{by + 84}" x2="{hx0 + 86}" y2="{by + 84}" stroke="#94a3b8" stroke-width="1"/>')
    for idx, (bh_i, col_i) in enumerate(bars1):
        out.append(f'  <rect x="{hx0 + idx * 14}" y="{by + 84 - bh_i}" width="9" height="{bh_i}" rx="1" fill="{col_i}" fill-opacity="0.85"/>')

    out.append(f'  <line x1="{s1x + s1w}" y1="{by + bh/2}" x2="206" y2="{by + bh/2}" stroke="#334155" stroke-width="2" marker-end="url(#arrSlate)"/>')

    s2x, s2w = 208, 188
    out.append("  " + sub_box(s2x, by, s2w, bh, "#f0fdf4", "#86efac"))
    out.append(f'  <text x="{s2x + s2w/2}" y="{by + 19}" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#14532d">CISSE GBNF Automaton</text>')
    out.append(
        f'  <text x="{s2x + s2w/2}" y="{by + 37}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.2" font-weight="700" fill="#15803d">'
        f'δ(s<tspan dy="3" font-size="8">t</tspan><tspan dy="-3">, w) ≠ FAIL</tspan></text>'
    )
    out.append(f'  <text x="{s2x + s2w/2}" y="{by + 55}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.8" fill="#166534">[  :  |  ]  {{  }}  #@</text>')
    out.append(f'  <text x="{s2x + s2w/2}" y="{by + 72}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.8" fill="#15803d">Fixed-schema LL(1) rules</text>')
    out.append(f'  <text x="{s2x + s2w/2}" y="{by + 86}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" fill="#047857">Unquoted property keys</text>')

    out.append(f'  <line x1="{s2x + s2w}" y1="{by + bh/2}" x2="420" y2="{by + bh/2}" stroke="#334155" stroke-width="2" marker-end="url(#arrSlate)"/>')

    s3x, s3w = 422, 168
    out.append("  " + sub_box(s3x, by, s3w, bh, "#fffbeb", "#f59e0b"))
    out.append(
        f'  <text x="{s3x + s3w/2}" y="{by + 19}" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#92400e">'
        f'Logit Masking (M<tspan dy="3" font-size="8.5">t</tspan><tspan dy="-3">)</tspan></text>'
    )
    out.append(
        f'  <text x="{s3x + s3w/2}" y="{by + 37}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" font-weight="700" fill="#b45309">'
        f'z&apos;<tspan dy="3" font-size="8">t</tspan><tspan dy="-3">(w) = −∞  (w ∉ M</tspan><tspan dy="3" font-size="8">t</tspan><tspan dy="-3">)</tspan></text>'
    )
    out.append(f'  <text x="{s3x + s3w/2}" y="{by + 53}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.8" fill="#78350f">Masks invalid syntax tokens</text>')
    hx3 = s3x + 43
    out.append(f'  <line x1="{hx3 - 4}" y1="{by + 84}" x2="{hx3 + 86}" y2="{by + 84}" stroke="#94a3b8" stroke-width="1"/>')
    bars3 = [(14, True), (0, False), (18, True), (0, False), (11, True), (0, False)]
    for idx, (bh_i, ok) in enumerate(bars3):
        bx_i = hx3 + idx * 14
        if ok:
            out.append(f'  <rect x="{bx_i}" y="{by + 84 - bh_i}" width="9" height="{bh_i}" rx="1" fill="#059669"/>')
        else:
            out.append(f'  <text x="{bx_i + 4.5}" y="{by + 81}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.5" font-weight="700" fill="#dc2626">−∞</text>')

    out.append(f'  <line x1="{s3x + s3w}" y1="{by + bh/2}" x2="614" y2="{by + bh/2}" stroke="#059669" stroke-width="2" marker-end="url(#arrGreen)"/>')

    s4x, s4w = 616, 140
    out.append("  " + sub_box(s4x, by, s4w, bh, "#faf5ff", "#c4b5fd"))
    out.append(
        f'  <text x="{s4x + s4w/2}" y="{by + 19}" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.2" font-weight="700" fill="#581c87">'
        f'Sampled Token w<tspan dy="3" font-size="8.5">t</tspan></text>'
    )
    out.append(f'  <text x="{s4x + s4w/2}" y="{by + 37}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.0" font-weight="700" fill="#059669">Syntactically valid</text>')
    out.append(f'  <text x="{s4x + s4w/2}" y="{by + 55}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.4" fill="#475569">Factual accuracy &amp;</text>')
    out.append(f'  <text x="{s4x + s4w/2}" y="{by + 70}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.4" fill="#475569">tool authorization</text>')
    out.append(f'  <text x="{s4x + s4w/2}" y="{by + 85}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.4" font-weight="700" fill="#7c3aed">checked by host</text>')

    out.append(
        f'  <path d="M {s4x + s4w/2},{by + bh} L {s4x + s4w/2},166 L {s1x + s1w/2},166 L {s1x + s1w/2},{by + bh + 2}" '
        f'fill="none" stroke="#64748b" stroke-width="1.3" stroke-dasharray="4,3" marker-end="url(#arrSlate)"/>'
    )
    out.append(f'  <rect x="255" y="156" width="270" height="17" rx="8.5" fill="#f1f5f9" stroke="#cbd5e1" stroke-width="1"/>')
    out.append(
        f'  <text x="390" y="168" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.4" font-weight="600" fill="#334155">'
        f'Next state: s<tspan dy="2.5" font-size="7.6">t+1</tspan><tspan dy="-2.5">&#160;= δ(s</tspan><tspan dy="2.5" font-size="7.6">t</tspan>'
        f'<tspan dy="-2.5">, w</tspan><tspan dy="2.5" font-size="7.6">t</tspan><tspan dy="-2.5">)</tspan></text>'
    )

    # ---- Panel (b) Left: Measured Peak Frame Buffer Invariance ----
    pby, pbh = 196, 236
    out.append(
        "  "
        + card_panel(
            12,
            pby,
            372,
            pbh,
            "(b) Measured Frame Buffer vs. Stream Size",
            accent="#059669",
            header_h=38,
            subtitle="16-byte chunks: buffer stays Θ(B_max) as K scales 100×",
        )
    )

    bx0, bw_l = 92.0, 212.0
    bg_top, bg_bot = pby + 54, pby + 196
    # Log10 scale from 100 B to 1,000,000 B
    lmin, lmax = math.log10(100.0), math.log10(1_200_000.0)

    def x_blog(val: float) -> float:
        return bx0 + bw_l * (math.log10(max(val, 100.0)) - lmin) / (lmax - lmin)

    for tick, tlbl in [(100, "100 B"), (1000, "1 KB"), (10000, "10 KB"), (100000, "100 KB"), (1000000, "1 MB")]:
        tx = x_blog(tick)
        out.append(f'  <line x1="{tx:.1f}" y1="{bg_top}" x2="{tx:.1f}" y2="{bg_bot}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,2"/>')
        out.append(f'  <text x="{tx:.1f}" y="{bg_bot + 13}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.6" fill="#64748b">{tlbl}</text>')
    out.append(f'  <line x1="{bx0}" y1="{bg_top}" x2="{bx0}" y2="{bg_bot}" stroke="#94a3b8" stroke-width="1.2"/>')

    out.append(f'  <rect x="26" y="{pby + 216}" width="9" height="9" rx="2" fill="#94a3b8"/>')
    out.append(f'  <text x="39" y="{pby + 224}" font-family="{FONT_SANS}" font-size="9.0" fill="#334155">Total stream bytes</text>')
    out.append(f'  <rect x="172" y="{pby + 216}" width="9" height="9" rx="2" fill="#059669"/>')
    out.append(f'  <text x="185" y="{pby + 224}" font-family="{FONT_SANS}" font-size="9.0" font-weight="700" fill="#065f46">Peak frame buffer (B_max)</text>')

    for idx, k_str in enumerate(("50", "500", "5000")):
        rec = buf[k_str]
        ry = pby + 62 + idx * 44
        tot_b = rec["total_stream_bytes"]
        pk_b = rec["peak_frame_buffer_bytes"]
        out.append(f'  <text x="{bx0 - 8}" y="{ry + 17}" text-anchor="end" font-family="{FONT_SANS}" font-size="10.2" font-weight="700" fill="#0f172a">K = {k_str}</text>')
        out.append(f'  <text x="{bx0 - 8}" y="{ry + 29}" text-anchor="end" font-family="{FONT_SANS}" font-size="8.5" fill="#64748b">entities</text>')

        w_tot = x_blog(tot_b) - bx0
        w_pk = max(4.0, x_blog(pk_b) - bx0)
        out.append(f'  <rect x="{bx0}" y="{ry}" width="{w_tot:.1f}" height="12.5" rx="2" fill="#94a3b8"/>')
        tot_lbl = f"{tot_b / 1000.0:.1f} KB"
        out.append(f'  <text x="{bx0 + w_tot + 4:.1f}" y="{ry + 10.0}" font-family="{FONT_MONO}" font-size="8.8" fill="#475569">{tot_lbl}</text>')

        out.append(f'  <rect x="{bx0}" y="{ry + 16}" width="{w_pk:.1f}" height="12.5" rx="2" fill="#059669"/>')
        out.append(f'  <text x="{bx0 + w_pk + 4:.1f}" y="{ry + 26.0}" font-family="{FONT_MONO}" font-size="9.0" font-weight="700" fill="#065f46">{pk_b} B</text>')

    # ---- Panel (c) Right: K=500 Stream Parse Latency Comparison ----
    rx = 396
    out.append(
        "  "
        + card_panel(
            rx,
            pby,
            372,
            pbh,
            "(c) K=500 Stream Parse Cost (Measured, 16-B Chunks)",
            accent="#2563eb",
            header_h=38,
            subtitle="Pure-Python CISSE vs. C NDJSON & batch json.loads (log₁₀ ms)",
        )
    )

    sx0, sw_l = rx + 114.0, 178.0
    smin, smax = math.log10(0.4), math.log10(250.0)

    def x_slog(val: float) -> float:
        return sx0 + sw_l * (math.log10(max(val, 0.4)) - smin) / (smax - smin)

    for tick in [0.5, 2, 10, 50, 200]:
        tx = x_slog(tick)
        out.append(f'  <line x1="{tx:.1f}" y1="{bg_top}" x2="{tx:.1f}" y2="{bg_bot}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,2"/>')
        tl = f"{tick}" if tick < 1 else f"{int(tick)}"
        out.append(f'  <text x="{tx:.1f}" y="{bg_bot + 13}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.6" fill="#64748b">{tl} ms</text>')
    out.append(f'  <line x1="{sx0}" y1="{bg_top}" x2="{sx0}" y2="{bg_bot}" stroke="#94a3b8" stroke-width="1.2"/>')

    st_rows = [
        ("CISSE loads_stream", "(Python stdlib)", k5["cisse_loads_stream_ms"], f"{k5['cisse_median_us_per_frame']:.0f} µs/ea", "#2563eb", "#1e3a8a"),
        ("NDJSON incremental", "(C json.loads/ln)", k5["ndjson_incremental_ms"], f"{k5['ndjson_median_us_per_frame']:.1f} µs/ea", "#059669", "#065f46"),
        ("Batch json.loads", "(waits for ']')", k5["json_batch_loads_ms"], "batch only", "#64748b", "#334155"),
    ]
    for ri, (name, sub, st_rec, note, col, tcol) in enumerate(st_rows):
        ry = pby + 64 + ri * 44
        med = st_rec["median"]
        bw_px = max(3.0, x_slog(med) - sx0)
        out.append(f'  <text x="{sx0 - 7}" y="{ry + 13}" text-anchor="end" font-family="{FONT_SANS}" font-size="9.8" font-weight="700" fill="#0f172a">{esc(name)}</text>')
        out.append(f'  <text x="{sx0 - 7}" y="{ry + 25}" text-anchor="end" font-family="{FONT_SANS}" font-size="8.4" fill="#64748b">{esc(sub)}</text>')
        out.append(f'  <rect x="{sx0}" y="{ry + 4}" width="{bw_px:.1f}" height="16" rx="2.5" fill="{col}"/>')
        out.append(f'  <text x="{sx0 + bw_px + 5:.1f}" y="{ry + 15.5}" font-family="{FONT_MONO}" font-size="9.0" font-weight="700" fill="{tcol}">{med:.2f} ms</text>')
        out.append(f'  <text x="{sx0 + bw_px + 5:.1f}" y="{ry + 27.0}" font-family="{FONT_SANS}" font-size="8.3" fill="#475569">({esc(note)})</text>')

    out.append(
        f'  <text x="{rx + 186}" y="{pby + 224}" text-anchor="middle" font-family="{FONT_SANS}" font-size="8.6" fill="#475569">'
        f'C NDJSON is {k5["cisse_over_ndjson_ratio_ci95"]["ratio_median"]:.0f}× faster in CPU time; CISSE adds comments, types &amp; #@id in stdlib Python</text>'
    )

    out.append("</svg>")
    (ROOT / "figures" / "fig3_ai_agent_streaming.svg").write_text("\n".join(out), encoding="utf-8")
    print("Wrote figures/fig3_ai_agent_streaming.svg")


# ==============================================================================
# FIGURE 4: Reference Semantics & Heap Pointer Topologies
# ==============================================================================
def create_fig4_dag_safety() -> None:
    reset_clips()
    W, H = 780, 418
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f"  {arrow_defs()}",
        f'  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>',
    ]

    # ---- Left Panel (a): PyYAML default aliasing ----
    lx, ly, pw, ph = 12, 12, 372, 394
    out.append(
        "  "
        + card_panel(
            lx,
            ly,
            pw,
            ph,
            "(a) PyYAML (YAML 1.2): Shared Aliases & Cycles",
            accent="#dc2626",
            header_bg="#fef2f2",
            border="#fca5a5",
            title_color="#991b1b",
            header_h=32,
        )
    )

    sx, sy, sw = lx + 12, ly + 42, pw - 24
    out.append("  " + sub_box(sx, sy, sw, 48, "#f8fafc", "#cbd5e1", left_stripe="#dc2626"))
    out.append(f'  <text x="{sx + 12}" y="{sy + 19}" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#7f1d1d">std: &amp;stdHealth {{retries: 3}}</text>')
    out.append(f'  <text x="{sx + 12}" y="{sy + 37}" font-family="{FONT_MONO}" font-size="9.6" fill="#334155">n1: {{h: *stdHealth}}  n2: {{h: *stdHealth}}  cyc: &amp;a [*a]</text>')

    hy, hh = ly + 98, 188
    out.append("  " + sub_box(sx, hy, sw, hh, "#fafafa", "#e2e8f0"))
    out.append(f'  <text x="{sx + 10}" y="{hy + 16}" font-family="{FONT_SANS}" font-size="9.4" font-weight="700" letter-spacing="0.3" fill="#64748b">IN-MEMORY HOST HEAP (yaml.safe_load)</text>')

    n1y, n2y = hy + 26, hy + 84
    out.append("  " + sub_box(sx + 10, n1y, 126, 42, "#ffffff", "#94a3b8"))
    out.append(f'  <text x="{sx + 73}" y="{n1y + 17}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" font-weight="700" fill="#1e293b">node1[&quot;h&quot;]</text>')
    out.append(f'  <text x="{sx + 73}" y="{n1y + 33}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.4" fill="#dc2626">ptr → 0x7fa1</text>')

    out.append("  " + sub_box(sx + 10, n2y, 126, 42, "#ffffff", "#94a3b8"))
    out.append(f'  <text x="{sx + 73}" y="{n2y + 17}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" font-weight="700" fill="#1e293b">node2[&quot;h&quot;]</text>')
    out.append(f'  <text x="{sx + 73}" y="{n2y + 33}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.4" fill="#dc2626">ptr → 0x7fa1</text>')

    shx, shy, shw, shh = sx + 174, hy + 28, 162, 72
    out.append("  " + sub_box(shx, shy, shw, shh, "#fee2e2", "#ef4444"))
    out.append(f'  <text x="{shx + shw/2}" y="{shy + 18}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" font-weight="700" fill="#991b1b">dict @ 0x7fa1</text>')
    out.append(f'  <text x="{shx + shw/2}" y="{shy + 38}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.6" font-weight="700" fill="#dc2626">&quot;retries&quot;: 3 → 0</text>')
    out.append(f'  <text x="{shx + shw/2}" y="{shy + 56}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" fill="#7f1d1d">Single Shared Mutable Dict</text>')

    out.append(f'  <line x1="{sx + 136}" y1="{n1y + 21}" x2="{shx - 2}" y2="{shy + 22}" stroke="#dc2626" stroke-width="2" marker-end="url(#arrRed)"/>')
    out.append(f'  <path d="M {sx + 136},{n2y + 16} L {sx + 156},{n2y + 16} L {sx + 156},{shy + 50} L {shx - 2},{shy + 50}" fill="none" stroke="#dc2626" stroke-width="2" marker-end="url(#arrRed)"/>')

    out.append(
        f'  <path d="M {shx + shw/2},{shy + shh} L {shx + shw/2},{n2y + 32} L {sx + 138},{n2y + 32}" '
        f'fill="none" stroke="#b91c1c" stroke-width="1.4" stroke-dasharray="3,2" marker-end="url(#arrRed)"/>'
    )
    out.append(f'  <text x="{shx + shw/2}" y="{n2y + 44}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.3" font-weight="700" fill="#b91c1c">Shared state mutation</text>')

    cy_strip = hy + 140
    out.append("  " + sub_box(sx + 10, cy_strip, sw - 20, 38, "#fff1f2", "#fb7185", dashed=True))
    out.append(f'  <text x="{sx + 20}" y="{cy_strip + 16}" font-family="{FONT_MONO}" font-size="9.8" font-weight="700" fill="#9f1239">Cycle &amp;a [*a]: list L @ 0x7fc0 (L[0] is L)</text>')
    out.append(f'  <text x="{sx + 20}" y="{cy_strip + 31}" font-family="{FONT_SANS}" font-size="9.4" fill="#be123c">Raises ValueError in json.dumps() / tree walkers</text>')
    lx_loop = sx + sw - 38
    out.append(
        f'  <path d="M {lx_loop - 8},{cy_strip + 14} C {lx_loop + 14},{cy_strip + 4} {lx_loop + 14},{cy_strip + 34} {lx_loop - 6},{cy_strip + 26}" '
        f'fill="none" stroke="#dc2626" stroke-width="1.8" marker-end="url(#arrRed)"/>'
    )

    by_haz = ly + 294
    out.append("  " + sub_box(sx, by_haz, sw, 90, "#fff1f2", "#fda4af"))
    out.append(f'  <text x="{sx + 12}" y="{by_haz + 18}" font-family="{FONT_SANS}" font-size="10.2" font-weight="700" fill="#9f1239">DEFAULT PyYAML LOADER BEHAVIOR:</text>')
    out.append(f'  <text x="{sx + 12}" y="{by_haz + 38}" font-family="{FONT_SANS}" font-size="10.0" fill="#be123c">• Lower retained heap via shared mutable dicts</text>')
    out.append(f'  <text x="{sx + 12}" y="{by_haz + 57}" font-family="{FONT_SANS}" font-size="10.0" fill="#be123c">• Edits to node1[&quot;h&quot;] propagate to node2[&quot;h&quot;]</text>')
    out.append(f'  <text x="{sx + 12}" y="{by_haz + 76}" font-family="{FONT_SANS}" font-size="10.0" fill="#be123c">• Cyclic graphs &amp; expansion caps left to consumer</text>')

    # ---- Right Panel (b): CISSE DAG & isolated copies ----
    rx = 396
    out.append(
        "  "
        + card_panel(
            rx,
            ly,
            pw,
            ph,
            "(b) CISSE v1.1.0: Acyclic DAG & Isolated Copies",
            accent="#059669",
            header_bg="#f0fdf4",
            border="#86efac",
            title_color="#14532d",
            header_h=32,
        )
    )

    rsx = rx + 12
    out.append("  " + sub_box(rsx, sy, sw, 48, "#f8fafc", "#cbd5e1", left_stripe="#059669"))
    out.append(f'  <text x="{rsx + 12}" y="{sy + 19}" font-family="{FONT_MONO}" font-size="10.0" font-weight="700" fill="#1e3a8a">#@stdHealth [Health: retries: DGT: 3]</text>')
    out.append(f'  <text x="{rsx + 12}" y="{sy + 37}" font-family="{FONT_MONO}" font-size="9.6" fill="#334155">[Fleet: node1: #@stdHealth | node2: #@stdHealth]</text>')

    out.append("  " + sub_box(rsx, hy, sw, hh, "#fafafa", "#e2e8f0"))
    out.append(f'  <text x="{rsx + 10}" y="{hy + 16}" font-family="{FONT_SANS}" font-size="9.3" font-weight="700" letter-spacing="0.2" fill="#0f766e">parseDocument() FROZEN DAG  ──►  loads() ISOLATED COPIES</text>')

    ast_x, ast_y, ast_w, ast_h = rsx + 10, hy + 28, 118, 98
    out.append("  " + sub_box(ast_x, ast_y, ast_w, ast_h, "#eff6ff", "#60a5fa"))
    out.append(f'  <text x="{ast_x + ast_w/2}" y="{ast_y + 18}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10.5" font-weight="700" fill="#1e3a8a">Frozen AST</text>')
    out.append(f'  <text x="{ast_x + ast_w/2}" y="{ast_y + 35}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.4" fill="#1d4ed8">CisseEntity</text>')
    out.append(f'  <text x="{ast_x + ast_w/2}" y="{ast_y + 52}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.4" font-weight="700" fill="#2563eb">frozen=True</text>')
    out.append(f'  <text x="{ast_x + ast_w/2}" y="{ast_y + 70}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.4" font-weight="700" fill="#047857">DFS acyclic check</text>')
    out.append(f'  <text x="{ast_x + ast_w/2}" y="{ast_y + 86}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.0" fill="#475569">Space: Θ(|V|)</text>')

    gx, gy, gw, gh = rsx + 140, hy + 52, 54, 50
    out.append("  " + sub_box(gx, gy, gw, gh, "#fffbeb", "#f59e0b"))
    out.append(f'  <text x="{gx + gw/2}" y="{gy + 19}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" fill="#92400e">Budget</text>')
    out.append(f'  <text x="{gx + gw/2}" y="{gy + 33}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.0" font-weight="700" fill="#b45309">≤ 250k</text>')
    out.append(f'  <text x="{gx + gw/2}" y="{gy + 45}" text-anchor="middle" font-family="{FONT_SANS}" font-size="8.4" fill="#78350f">nodes</text>')

    out.append(f'  <line x1="{ast_x + ast_w}" y1="{gy + 25}" x2="{gx - 2}" y2="{gy + 25}" stroke="#1d4ed8" stroke-width="1.8" marker-end="url(#arrBlue)"/>')

    cx_copy, cw_copy = rsx + 208, 128
    c1y, c2y = hy + 23, hy + 91
    out.append("  " + sub_box(cx_copy, c1y, cw_copy, 42, "#ecfdf5", "#34d399"))
    out.append(f'  <text x="{cx_copy + cw_copy/2}" y="{c1y + 16.5}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.6" font-weight="700" fill="#065f46">n1: dict @ 0x8a10</text>')
    out.append(f'  <text x="{cx_copy + cw_copy/2}" y="{c1y + 33}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.3" fill="#047857">retries: 3 → 0</text>')

    mid_iso_y = hy + 78
    out.append(f'  <line x1="{cx_copy}" y1="{mid_iso_y}" x2="{cx_copy + cw_copy}" y2="{mid_iso_y}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3,2"/>')
    out.append(f'  <rect x="{cx_copy + 22}" y="{mid_iso_y - 7.5}" width="84" height="15" rx="7.5" fill="#f1f5f9" stroke="#cbd5e1" stroke-width="0.9"/>')
    out.append(f'  <text x="{cx_copy + cw_copy/2}" y="{mid_iso_y + 3.2}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.4" font-weight="700" fill="#334155">0x8a10 ≠ 0x8b20</text>')

    out.append("  " + sub_box(cx_copy, c2y, cw_copy, 42, "#ecfdf5", "#34d399"))
    out.append(f'  <text x="{cx_copy + cw_copy/2}" y="{c2y + 16.5}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.6" font-weight="700" fill="#065f46">n2: dict @ 0x8b20</text>')
    out.append(f'  <text x="{cx_copy + cw_copy/2}" y="{c2y + 33}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.3" font-weight="700" fill="#059669">retries: 3 (isolated)</text>')

    out.append(f'  <path d="M {gx + gw},{gy + 16} L {cx_copy - 2},{c1y + 21}" fill="none" stroke="#059669" stroke-width="1.8" marker-end="url(#arrGreen)"/>')
    out.append(f'  <path d="M {gx + gw},{gy + 34} L {cx_copy - 2},{c2y + 21}" fill="none" stroke="#059669" stroke-width="1.8" marker-end="url(#arrGreen)"/>')

    out.append("  " + sub_box(rsx + 10, cy_strip, sw - 20, 38, "#f0fdf4", "#6ee7b7"))
    out.append(f'  <text x="{rsx + 20}" y="{cy_strip + 16}" font-family="{FONT_MONO}" font-size="9.6" font-weight="700" fill="#14532d">Cycle #@a → #@a: Rejected at parse time</text>')
    out.append(f'  <text x="{rsx + 20}" y="{cy_strip + 31}" font-family="{FONT_SANS}" font-size="9.4" fill="#15803d">Active visiting set enforces DAG in Θ(B + |V| + |E|)</text>')

    out.append("  " + sub_box(rsx, by_haz, sw, 90, "#f0fdf4", "#86efac"))
    out.append(f'  <text x="{rsx + 12}" y="{by_haz + 18}" font-family="{FONT_SANS}" font-size="10.2" font-weight="700" fill="#14532d">CISSE REFERENCE IMPLEMENTATION BEHAVIOR:</text>')
    out.append(f'  <text x="{rsx + 12}" y="{by_haz + 38}" font-family="{FONT_SANS}" font-size="10.0" fill="#166534">• Isolated loads() copies trade retained heap for isolation</text>')
    out.append(f'  <text x="{rsx + 12}" y="{by_haz + 57}" font-family="{FONT_SANS}" font-size="10.0" fill="#166534">• parseDocument() shares frozen AST in Θ(|V|) space</text>')
    out.append(f'  <text x="{rsx + 12}" y="{by_haz + 76}" font-family="{FONT_SANS}" font-size="10.0" fill="#166534">• ProjectionBudget caps O(k<tspan dy="-4" font-size="8">d</tspan><tspan dy="4">) unfolding at N</tspan><tspan dy="2.5" font-size="7.8">max</tspan></text>')

    out.append("</svg>")
    (ROOT / "figures" / "fig4_dag_safety_vs_yaml.svg").write_text("\n".join(out), encoding="utf-8")
    print("Wrote figures/fig4_dag_safety_vs_yaml.svg")


def convert_svgs_to_pdf() -> None:
    svgs = [
        ROOT / "figures" / "fig1_cisse_architecture.svg",
        ROOT / "figures" / "fig2_empirical_benchmarks.svg",
        ROOT / "figures" / "fig3_ai_agent_streaming.svg",
        ROOT / "figures" / "fig4_dag_safety_vs_yaml.svg",
    ]
    for s in svgs:
        pdf = s.with_suffix(".pdf")
        cmd = [
            "inkscape",
            "--export-type=pdf",
            "--export-pdf-version=1.5",
            f"--export-filename={pdf}",
            str(s),
        ]
        print(f"Converting {s.name} -> {pdf.name} ...")
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Error converting {s}: {res.stderr}")
        print(f"Successfully generated {pdf.name}")


if __name__ == "__main__":
    data = load_results()
    create_fig1_architecture()
    create_fig2_benchmarks(data)
    create_fig3_ai_streaming(data)
    create_fig4_dag_safety()
    convert_svgs_to_pdf()
