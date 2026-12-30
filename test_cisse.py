"""Comprehensive unit and security tests for CISSE v1.0.0 reference implementation."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import unittest

import cisse_python_ref_implementation_v1_0_0 as cisse


class TestCisseTypesAndSyntax(unittest.TestCase):
    def test_all_builtin_examples_parse(self) -> None:
        for name, payload in cisse.cisseExamples.items():
            with self.subTest(example=name):
                result = cisse.loads(payload)
                self.assertIsInstance(result, list)
                self.assertGreater(len(result), 0)

    def test_primitive_types_and_inference(self) -> None:
        doc = """
        [Types:
          d: DGT: 7 |
          i: INT: -42 |
          r: RL: 3.14 |
          b: BLN: true |
          c: CHR: A |
          w: WD: prod_eu-1 |
          s: STR: "hello\\nworld" |
          dt: DT: 20261227 |
          ts: TST: 2026-12-27T17:06:24+01:00 |
          inf_b: false |
          inf_i: 9001 |
          inf_r: -0.25 |
          inf_dt: 20260101 |
          inf_ts: 2026-12-27T16:00:00Z |
          inf_str: unquoted_word
        ]
        """
        parsed = cisse.loads(doc)[0]["Types"]
        self.assertEqual(parsed["d"], "7")
        self.assertEqual(parsed["i"], -42)
        self.assertAlmostEqual(parsed["r"], 3.14)
        self.assertIs(parsed["b"], True)
        self.assertEqual(parsed["c"], "A")
        self.assertEqual(parsed["w"], "prod_eu-1")
        self.assertEqual(parsed["s"], "hello\nworld")
        self.assertEqual(parsed["dt"], "20261227")
        self.assertEqual(parsed["ts"], "2026-12-27T17:06:24+01:00")
        self.assertIs(parsed["inf_b"], False)
        self.assertEqual(parsed["inf_i"], 9001)
        self.assertAlmostEqual(parsed["inf_r"], -0.25)
        self.assertEqual(parsed["inf_dt"], "20260101")
        self.assertEqual(parsed["inf_ts"], "2026-12-27T16:00:00Z")
        self.assertEqual(parsed["inf_str"], "unquoted_word")

    def test_dgt_rejects_multi_digit_and_unicode_digit(self) -> None:
        with self.assertRaises(cisse.CisseTypeError):
            cisse.loads("[A: x: DGT: 12]")
        with self.assertRaises(cisse.CisseTypeError):
            cisse.loads('[A: x: DGT: "²"]')

    def test_array_with_explicit_element_type_tag(self) -> None:
        parsed = cisse.loads("[A: vals: { INT: 1, INT: 2 }]")[0]["A"]
        self.assertEqual(parsed["vals"], [1, 2])

    def test_roundtrip_dumps_and_loads(self) -> None:
        sample = {
            "host": "localhost",
            "port": 8080,
            "tls": True,
            "ratio": 0.75,
            "tags": ["dev", "local-host"],
            "nested": {"msg": 'line1\n"line2"\t\\ok'},
            "today": date(2026, 12, 27),
            "now": datetime(2026, 12, 27, 17, 6, 24, tzinfo=timezone.utc),
            "optional": None,
            "literal_null": "null",
        }
        serialized = cisse.dumps(sample, entityName="LocalService")
        parsed = cisse.loads(serialized)[0]["LocalService"]
        self.assertEqual(parsed["host"], "localhost")
        self.assertEqual(parsed["port"], 8080)
        self.assertIs(parsed["tls"], True)
        self.assertAlmostEqual(parsed["ratio"], 0.75)
        self.assertEqual(parsed["tags"], ["dev", "local-host"])
        self.assertEqual(parsed["nested"]["msg"], 'line1\n"line2"\t\\ok')
        self.assertEqual(parsed["today"], "20261227")
        self.assertEqual(parsed["now"], "2026-12-27T17:06:24+00:00")
        self.assertIsNone(parsed["optional"])
        self.assertEqual(parsed["literal_null"], "null")

    def test_to_hocon_and_to_json_export(self) -> None:
        doc = '[Server: host: "127.0.0.1" | port: INT: 9000 | tls: BLN: true | zones: {"eu-west-1", "eu-central-1"}]'
        parsed = cisse.loads(doc)
        hocon_str = cisse.to_hocon(parsed)
        self.assertIn("host = \"127.0.0.1\"", hocon_str)
        self.assertIn("port = 9000", hocon_str)
        self.assertIn("tls = true", hocon_str)
        try:
            from pyhocon import ConfigFactory
            cfg = ConfigFactory.parse_string(hocon_str)
            self.assertEqual(cfg.get("Server.host"), "127.0.0.1")
            self.assertEqual(cfg.get("Server.port"), 9000)
            self.assertIs(cfg.get("Server.tls"), True)
            self.assertEqual(list(cfg.get("Server.zones")), ["eu-west-1", "eu-central-1"])
        except ImportError:
            pass
        json_str = cisse.to_json(parsed)
        self.assertIn('"host": "127.0.0.1"', json_str)
        self.assertEqual(json.loads(json_str), parsed)

    def test_shared_conformance_vectors(self) -> None:
        vectors = json.loads((Path(__file__).resolve().parent / "conformance_vectors.json").read_text(encoding="utf-8"))
        for vec in vectors["valid"]:
            with self.subTest(valid=vec["name"]):
                actual = json.dumps(cisse.loads(vec["cisse"]), separators=(",", ":"), sort_keys=True, ensure_ascii=False)
                self.assertEqual(actual, vec["expected_json"])
        for vec in vectors["invalid"]:
            with self.subTest(invalid=vec["name"]):
                with self.assertRaises(cisse.CisseError):
                    cisse.loads(vec["cisse"])


class TestCisseSecurityInvariants(unittest.TestCase):
    def test_billion_laughs_dag_amplification_blocked(self) -> None:
        payload = (
            "#@a [N: x: 1, y: 2, z: 3, w: 4]\n"
            "#@b [N: a: #@a, b: #@a, c: #@a, d: #@a]\n"
            "#@c [N: a: #@b, b: #@b, c: #@b, d: #@b]\n"
            "[Root: data: #@c]"
        )
        policy = cisse.SecurityPolicy(maxExpandedNodes=50)
        with self.assertRaises(cisse.CisseSecurityError):
            cisse.loads(payload, policy=policy)

    def test_post_expansion_depth_limit_blocked(self) -> None:
        payload = (
            "#@a [A: [B: v: 1]]\n"
            "#@b [C: sub: #@a]\n"
            "[Root: top: #@b]"
        )
        policy = cisse.SecurityPolicy(maxDepth=4)
        with self.assertRaises(cisse.CisseSecurityError):
            cisse.loads(payload, policy=policy)

    def test_loads_bytes_max_bytes_and_invalid_utf8(self) -> None:
        with self.assertRaises(cisse.CisseSecurityError):
            cisse.loads_bytes(b"[A: x: 123456]", policy=cisse.SecurityPolicy(maxBytes=8))
        with self.assertRaises(cisse.CisseSyntaxError):
            cisse.loads_bytes(b"[A: x: \xff\xfe]")

    def test_surrogate_in_str_rejected(self) -> None:
        with self.assertRaises(cisse.CisseSyntaxError):
            cisse.loads('[A: x: "\ud800"]')

    def test_int64_overflow_rejected(self) -> None:
        with self.assertRaises(cisse.CisseTypeError):
            cisse.loads("[A: x: 9223372036854775808]")

    def test_serializer_rejects_python_cycle(self) -> None:
        cyclic: dict = {}
        cyclic["self"] = cyclic
        with self.assertRaises(cisse.CisseSecurityError):
            cisse.dumps(cyclic)

    def test_unterminated_container_rejected(self) -> None:
        with self.assertRaises(cisse.CisseSyntaxError):
            cisse.loads("[A: x: 1")


if __name__ == "__main__":
    unittest.main()
