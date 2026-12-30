"""
Unit Tests for CISSE AI Toolkit (cisse_ai.py)
"""

import unittest

from cisse_ai import (
    CISSE_EBNF_GRAMMAR,
    CISSE_GBNF_GRAMMAR,
    CisseAIGrammar,
    StreamEventType,
    StreamingCisseParser,
    cisse_ai_system_prompt,
    json_schema_to_cisse_signature,
    loads_stream,
)
from cisse_python_ref_implementation_v1_0_0 import (
    CisseSecurityError,
    CisseSyntaxError,
    CisseTypeError,
    SecurityPolicy,
)


class TestCisseAI(unittest.TestCase):
    def test_gbnf_and_ebnf_export(self) -> None:
        import re

        gbnf = CisseAIGrammar.get_base_gbnf()
        self.assertIn("root ::=", gbnf)
        self.assertIn("entry_list ::=", gbnf)
        self.assertIn("timestamp ::=", gbnf)
        self.assertIn('type_tag ::= "DGT"', gbnf)
        self.assertNotIn('":" [A-Z]+ ":"', gbnf)

        # Verify complete GBNF non-terminal closure (every referenced rule is defined)
        defined_rules: set[str] = set()
        rhs_bodies: list[str] = []
        for raw_line in gbnf.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "::=" in line:
                lhs, rhs = line.split("::=", 1)
                defined_rules.add(lhs.strip())
                rhs_bodies.append(rhs)
        for rhs in rhs_bodies:
            # Strip quoted literals and [...] character classes before extracting rule identifiers
            cleaned = re.sub(r'"(?:[^"\\]|\\.)*"', " ", rhs)
            cleaned = re.sub(r"\[(?:[^\]\\]|\\.)*\]", " ", cleaned)
            for ident in re.findall(r"\b[a-z][a-z0-9_]*\b", cleaned):
                self.assertIn(ident, defined_rules, f"Undefined GBNF non-terminal '{ident}'")

        ebnf = CisseAIGrammar.get_base_ebnf()
        self.assertIn("?start:", ebnf)
        self.assertIn("entity:", ebnf)
        self.assertIn("TYPE_TAG", ebnf)

        # Verify custom entity GBNF non-terminal closure too
        custom = CisseAIGrammar.build_entity_gbnf(
            "Sample", {"a": "INT", "b": "RL", "c": "BLN", "d": "DT", "e": "TST", "f": "STR", "g": "ANY"}
        )
        c_defined: set[str] = set()
        c_rhs: list[str] = []
        for raw_line in custom.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "::=" in line:
                lhs, rhs = line.split("::=", 1)
                c_defined.add(lhs.strip())
                c_rhs.append(rhs)
        for rhs in c_rhs:
            cleaned = re.sub(r'"(?:[^"\\]|\\.)*"', " ", rhs)
            cleaned = re.sub(r"\[(?:[^\]\\]|\\.)*\]", " ", cleaned)
            for ident in re.findall(r"\b[a-z][a-z0-9_]*\b", cleaned):
                self.assertIn(ident, c_defined, f"Undefined custom GBNF non-terminal '{ident}'")

    def test_custom_entity_gbnf_generation(self) -> None:
        custom_gbnf = CisseAIGrammar.build_entity_gbnf(
            "ToolExecution",
            {
                "tool_name": "WD",
                "latency_ms": "RL",
                "invocations": "INT",
                "retries": "DGT",
                "success": "BLN",
                "error": "NUL",
            },
        )
        self.assertIn('root ::= ws "[ToolExecution:"', custom_gbnf)
        self.assertIn('field_tool_name ::= "tool_name:" ws word', custom_gbnf)
        self.assertIn('field_latency_ms ::= "latency_ms:" ws float_num', custom_gbnf)
        self.assertIn('field_invocations ::= "invocations:" ws integer', custom_gbnf)
        self.assertIn('field_retries ::= "retries:" ws digit', custom_gbnf)
        self.assertIn('field_success ::= "success:" ws boolean', custom_gbnf)
        self.assertIn('field_error ::= "error:" ws null_lit', custom_gbnf)

    def test_json_schema_to_cisse_signature(self) -> None:
        schema = {
            "type": "object",
            "title": "AgentTurn",
            "required": ["turn_id", "action"],
            "properties": {
                "turn_id": {"type": "integer"},
                "action": {"type": "string"},
                "confidence": {"type": "number"},
                "active": {"type": "boolean"},
                "timestamp": {"type": "string", "format": "date-time"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
        }
        sig = json_schema_to_cisse_signature(schema)
        self.assertIn("[AgentTurn:", sig)
        self.assertIn("turn_id: INT", sig)
        self.assertIn("action: STR", sig)
        self.assertIn("confidence?: RL", sig)
        self.assertIn("active?: BLN", sig)
        self.assertIn("timestamp?: TST", sig)
        self.assertIn("tags?: {STR}", sig)

    def test_streaming_cisse_parser_incremental_tokens(self) -> None:
        token_stream = [
            "[AgentTurn",
            ": step: 1 | ",
            "tool: search_kb | ",
            'query: "query text" | ',
            "path: /v1/search | ",
            "success: true | ",
            "score: 0.95 | ",
            "error: null]\n",
            "[AgentTurn: step: 2 | tool: format_output | success: true]",
        ]

        parser = StreamingCisseParser()
        events = []
        for chunk in token_stream:
            for ev in parser.feed(chunk):
                events.append(ev)
        events.extend(parser.finish())

        start_events = [e for e in events if e.event_type == StreamEventType.ENTITY_START]
        end_events = [e for e in events if e.event_type == StreamEventType.ENTITY_END]

        self.assertEqual(len(start_events), 2)
        self.assertEqual(len(end_events), 2)
        self.assertEqual(start_events[0].name, "AgentTurn")
        self.assertEqual(parser.active_buffer_bytes, 0)

        first_payload = end_events[0].value
        self.assertIn("AgentTurn", first_payload)
        self.assertEqual(first_payload["AgentTurn"]["step"], 1)
        self.assertEqual(first_payload["AgentTurn"]["tool"], "search_kb")
        self.assertEqual(first_payload["AgentTurn"]["query"], "query text")
        self.assertEqual(first_payload["AgentTurn"]["path"], "/v1/search")
        self.assertEqual(first_payload["AgentTurn"]["success"], True)
        self.assertEqual(first_payload["AgentTurn"]["score"], 0.95)
        self.assertIsNone(first_payload["AgentTurn"]["error"])

    def test_streaming_single_char_chunks_nested_anonymous_comments_and_defs(self) -> None:
        doc = (
            "# top comment with [fake bracket] and }\n"
            "// slash comment with [another fake]\n"
            "#@ports INT{80, 443}\n"
            "[Outer: ports: #@ports | anon_pair: {[10, 20], [k: 1 | v: 2]} | "
            "child: [Inner: ok: true] // inline comment ]\n"
            "]\n"
        )
        results = list(loads_stream(iter(doc)))
        self.assertEqual(len(results), 1)
        outer = results[0]["Outer"]
        self.assertEqual(outer["ports"], [80, 443])
        self.assertEqual(outer["anon_pair"], [{"_children": [10, 20]}, {"k": 1, "v": 2}])
        self.assertEqual(outer["child"], {"Inner": {"ok": True}})

    def test_streaming_bounded_buffer_invariance_across_5000_entities(self) -> None:
        parser = StreamingCisseParser(max_frame_bytes=256)
        peak_buffer = 0
        count = 0
        for i in range(5000):
            frame = f"  # turn comment {i}\n  [Turn: id: {i} | ok: true]\n"
            for ch_idx in range(0, len(frame), 7):
                chunk = frame[ch_idx : ch_idx + 7]
                for ev in parser.feed(chunk):
                    if ev.event_type == StreamEventType.ENTITY_END:
                        count += 1
                peak_buffer = max(peak_buffer, parser.active_buffer_bytes)
            self.assertEqual(parser.active_buffer_bytes, 0)
        list(parser.finish())
        self.assertEqual(count, 5000)
        self.assertLess(peak_buffer, 64)

    def test_streaming_errors_raise_strictly_never_swallowed(self) -> None:
        # Duplicate key -> CisseSecurityError
        with self.assertRaises(CisseSecurityError):
            list(loads_stream(iter(["[Turn: k: 1 | k: 2]"])))

        # Invalid explicit type -> CisseTypeError
        with self.assertRaises(CisseTypeError):
            list(loads_stream(iter(["[Turn: d: DT: 20260230]"])))

        # Mismatched brackets -> CisseSyntaxError
        with self.assertRaises(CisseSyntaxError):
            list(loads_stream(iter(["[Turn: arr: {1, 2]"])))

        # Truncated entity at EOF -> CisseSyntaxError
        with self.assertRaises(CisseSyntaxError):
            list(loads_stream(iter(["[Turn: id: 1 | ok: true", "[Turn: id: 2"])))

        # Truncated string at EOF -> CisseSyntaxError
        with self.assertRaises(CisseSyntaxError):
            list(loads_stream(iter(['[Turn: msg: "unterminated'])))

        # Frame exceeding max_frame_bytes -> CisseSecurityError
        small_parser = StreamingCisseParser(max_frame_bytes=20)
        with self.assertRaises(CisseSecurityError):
            list(small_parser.feed('[Turn: payload: "01234567890123456789"]'))

    def test_streaming_on_error_event_mode(self) -> None:
        parser = StreamingCisseParser(on_error="event")
        events = list(parser.feed("[Bad: d: DT: 20260230][Good: x: 42]"))
        events.extend(parser.finish())

        err_events = [e for e in events if e.event_type == StreamEventType.ERROR]
        end_events = [e for e in events if e.event_type == StreamEventType.ENTITY_END]
        self.assertEqual(len(err_events), 1)
        self.assertIsInstance(err_events[0].error, CisseTypeError)
        self.assertEqual(len(end_events), 1)
        self.assertEqual(end_events[0].value, {"Good": {"x": 42}})

    def test_loads_stream_generator(self) -> None:
        tokens = [
            "[Workload: id: 101 | status: ready]",
            "[Workload: id: 102 | status: failed]",
        ]
        results = list(loads_stream(iter(tokens)))
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["Workload"]["id"], 101)
        self.assertEqual(results[1]["Workload"]["id"], 102)

    def test_system_prompt_generation(self) -> None:
        prompt = cisse_ai_system_prompt("[Result: count: INT | items: {STR}]")
        self.assertIn("CISSE Syntax Rules:", prompt)
        self.assertIn("[Result: count: INT | items: {STR}]", prompt)


if __name__ == "__main__":
    unittest.main()
