#!/usr/bin/env python3
"""
CISSE AI Agent Example: Constrained Decoding, Streaming Tool Calls & BPE Token Analysis
=======================================================================================
Demonstrates CISSE in LLM / agentic runtimes:
1. Generates constrained LL(1) GBNF for llama.cpp / Ollama to mask invalid syntax tokens.
2. Streams tokens incrementally (`loads_stream`), dispatching completed tool calls in
   bounded O(B_max + B_defs) active-frame memory with strict CisseError propagation.
3. Measures UTF-8 byte and exact OpenAI BPE (`cl100k_base`, `o200k_base`) token footprints.
"""

import json
import time

from cisse_ai import (
    CisseAIGrammar,
    json_schema_to_cisse_signature,
    loads_stream,
)
from cisse_python_ref_implementation_v1_0_0 import loads

try:
    import tiktoken

    _ENC_CL100K = tiktoken.get_encoding("cl100k_base")
    _ENC_O200K = tiktoken.get_encoding("o200k_base")
except ImportError:
    _ENC_CL100K = None
    _ENC_O200K = None

# 1. Define an AI Agent Tool Schema (standard JSON Schema)
search_tool_schema = {
    "type": "object",
    "title": "SearchAndSummarize",
    "required": ["query", "limit", "filter_date"],
    "properties": {
        "query": {"type": "string", "description": "Search terms"},
        "limit": {"type": "integer", "description": "Max items to return"},
        "filter_date": {"type": "string", "format": "date", "description": "ISO date YYYYMMDD"},
        "confidence_threshold": {"type": "number", "description": "Min similarity score"},
    },
}

# 2. Transpile to compact CISSE prompt signature
cisse_sig = json_schema_to_cisse_signature(search_tool_schema)
json_schema_compact = json.dumps(search_tool_schema, separators=(",", ":"))
print("=== 1. Compact Prompt Signature (vs Raw JSON Schema) ===")
print("CISSE Tool Signature:", cisse_sig)
if _ENC_CL100K is not None:
    sig_toks = len(_ENC_CL100K.encode(cisse_sig))
    schema_toks = len(_ENC_CL100K.encode(json_schema_compact))
    print(
        f"Exact cl100k_base BPE tokens: CISSE signature={sig_toks} vs "
        f"Minified JSON Schema={schema_toks} ({(sig_toks - schema_toks) / schema_toks * 100:+.1f}%)"
    )

# 3. Generate GBNF Grammar for llama.cpp / Ollama constrained decoding
gbnf_grammar = CisseAIGrammar.build_entity_gbnf(
    "SearchAndSummarize",
    {
        "query": "STR",
        "limit": "INT",
        "filter_date": "DT",
        "confidence_threshold": "RL",
    },
)
print("\n=== 2. Generated GBNF Grammar (Constrains LLM Next-Token Logits) ===")
print("\n".join(gbnf_grammar.strip().splitlines()[:8]))
print("  ... (full deterministic grammar emitted)")

# 4. Simulate real-time streaming LLM generation (Server-Sent Events)
simulated_llm_stream = [
    "[SearchAndSummarize: ",
    'query: "vector database benchmarks 2026" | ',
    "limit: 10 | ",
    "filter_date: 20261228 | ",
    "confidence_threshold: 0.85]\n",
    "[SearchAndSummarize: ",
    'query: "rust simd tokenization" | ',
    "limit: 5 | ",
    "filter_date: 20261227 | ",
    "confidence_threshold: 0.92]",
]

print("\n=== 3. Incremental Streaming Execution (loads_stream) ===")
start = time.perf_counter()
for i, tool_call in enumerate(loads_stream(iter(simulated_llm_stream))):
    elapsed = (time.perf_counter() - start) * 1000
    ent_name = list(tool_call.keys())[0]
    args = tool_call[ent_name]
    print(f"[{elapsed:.2f}ms] Sub-turn {i + 1} completed! Immediate agent execution:")
    print(f"   -> Tool:  {ent_name}")
    print(f"   -> Query: {args.get('query')}")
    print(f"   -> Limit: {args.get('limit')} (int)")
    print(f"   -> Date:  {args.get('filter_date')} (validated DT)")
    print(f"   -> Score: {args.get('confidence_threshold')} (float)")

# 5. Measure Isomorphic Payload Density & Exact BPE Tokens vs JSON
cisse_sample = '[Turn: id: 1 | action: query_rag | at: 2026-12-28T03:25:00Z | query: "cisse ai spec" | ok: true | latency_ms: 12.4 | error: null]'
json_obj = loads(cisse_sample)[0]
json_pretty = json.dumps(json_obj, indent=2)
json_min = json.dumps(json_obj, separators=(",", ":"))
cisse_min = '[Turn:id:1|action:query_rag|at:2026-12-28T03:25:00Z|query:"cisse ai spec"|ok:true|latency_ms:12.4|error:null]'
assert loads(cisse_min)[0] == json_obj

print("\n=== 4. Information Density & Exact BPE Token Comparison ===")
print(f"CISSE (formatted / minified): {len(cisse_sample)} B / {len(cisse_min)} B")
print(f"JSON  (indent=2  / minified): {len(json_pretty)} B / {len(json_min)} B")
if _ENC_CL100K is not None and _ENC_O200K is not None:
    print(
        f"cl100k_base BPE: CISSE={len(_ENC_CL100K.encode(cisse_sample))}/{len(_ENC_CL100K.encode(cisse_min))} "
        f"vs JSON={len(_ENC_CL100K.encode(json_pretty))}/{len(_ENC_CL100K.encode(json_min))}"
    )
    print(
        f"o200k_base  BPE: CISSE={len(_ENC_O200K.encode(cisse_sample))}/{len(_ENC_O200K.encode(cisse_min))} "
        f"vs JSON={len(_ENC_O200K.encode(json_pretty))}/{len(_ENC_O200K.encode(json_min))}"
    )
