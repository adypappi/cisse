"""
CISSE LLM Tooling: GBNF/EBNF Grammars, Incremental Frame Reader & Schema Helpers
=================================================================================
Part of CISSE v1.1.0 (Python 3.12+ Standard Library Only)
Authors: Dr. Ing. Antimbé O. Djiguiba <infracloud@sysetele.com>

This module provides practical utilities for using CISSE with LLM runtimes:
1. GBNF Grammar Generation (for llama.cpp, Ollama, vLLM constrained decoding).
2. EBNF / Lark Grammar Generation (for Outlines, LM Format Enforcer, Guidance).
3. Incremental Frame Reader (StreamingCisseParser / loads_stream) keeping working
   frame buffer memory in O(B_max + B_defs) independent of entity count K, with
   CisseError propagation on malformed or truncated frames.
4. JSON Schema / Pydantic -> CISSE compact signature helpers.
5. Prompt formatting helpers.

Scope caveat:
   GBNF/EBNF grammars define context-free syntax constraints ONLY. Constrained
   decoding does NOT guarantee factual accuracy, that referenced #@id definitions
   exist or are acyclic, or that a generated tool invocation is authorized;
   reference resolution and semantic/authorization checks remain the responsibility
   of the CISSE parser and host application.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, Iterator, List, Optional

from cisse_python_ref_implementation_v1_0_0 import (
    CisseError,
    CisseSecurityError,
    CisseSyntaxError,
    SecurityPolicy,
    loads,
    parseDocument,
    validTypeTags,
)

__all__ = [
    "CisseAIGrammar",
    "StreamingCisseParser",
    "StreamEvent",
    "StreamEventType",
    "json_schema_to_cisse_signature",
    "pydantic_to_cisse_signature",
    "cisse_ai_system_prompt",
    "loads_stream",
    "CISSE_GBNF_GRAMMAR",
    "CISSE_EBNF_GRAMMAR",
]

# ---------------------------------------------------------------------------
# 1. GBNF & EBNF Grammars for Constrained LLM Decoding (llama.cpp, Ollama, vLLM)
# ---------------------------------------------------------------------------

CISSE_GBNF_GRAMMAR = r'''# GBNF Grammar for CISSE v1.1.0 Syntactic Constrained Decoding
# Matches CISSE v1.1.0 concrete syntax (10 scalar types, typed arrays, #@id templates).
# Note: Context-free grammar constrains syntax only; #@id def-use, acyclicity,
# semantic truth, and tool authorization must be verified by parser and host code.

root ::= ws ( definition | anon_ref | entity | array ) ( ws ( definition | anon_ref | entity | array ) )* ws

ws ::= [ \t\n\r]*
sep ::= "," | "|"

# Top-level reusable definitions (#@id [Entity: ...] or #@id TYPE{...})
definition ::= "#@" identifier ws ( entity | array )
anon_ref ::= "@" entity
reference ::= "#@" identifier

# Containers
entity ::= "[" ws ( identifier ws ":" ws )? ( entry_list ( ws sep )? ws )? "]"
entry_list ::= entry ( ws sep ws entry )*
entry ::= property | value
property ::= identifier ws ":" ws ( type_tag ws ":" ws scalar | value )

array ::= ( type_tag ws )? "{" ws ( identifier ws ":" ws )? ( item_list ( ws sep )? ws )? "}"
item_list ::= array_item ( ws sep ws array_item )*
array_item ::= ( type_tag ws ":" ws scalar ) | value

# Values & Explicit Type Tags
type_tag ::= "DGT" | "CHR" | "BLN" | "INT" | "RL" | "DT" | "TST" | "WD" | "STR" | "NUL"
value ::= reference | anon_ref | entity | array | scalar
scalar ::= boolean | null_literal | timestamp | date | float_num | integer | quoted_string | unquoted_string

boolean ::= "true" | "false"
null_literal ::= "null"

# Native temporal representations
date ::= [0-9]{8}
timestamp ::= [0-9]{4} "-" [0-9]{2} "-" [0-9]{2} "T" [0-9]{2} ":" [0-9]{2} ( ":" [0-9]{2} )? ( "Z" | [+-] [0-9]{2} ":" [0-9]{2} )

# Numeric representations
integer ::= "-"? [0-9]+
float_num ::= "-"? [0-9]+ "." [0-9]+

# Identifiers and string literals
identifier ::= [a-zA-Z_$] [a-zA-Z0-9_$]*
quoted_string ::= "\"" ( [^"\\\x00-\x1f\x7f] | "\\" ( ["\\/bfnrt] | "u" [0-9a-fA-F]{4} ) )* "\""
unquoted_string ::= [^\[\]{}:#@,|"\\\n\r\t \x00-\x1f\x7f]+
'''

CISSE_EBNF_GRAMMAR = r'''/* EBNF Grammar for CISSE v1.1.0 Context-Free Constrained Decoding (Outlines / Lark) */

?start: _ws (definition | anon_ref | entity | array) (_ws (definition | anon_ref | entity | array))* _ws

definition: "#@" IDENTIFIER _ws (entity | array)
anon_ref: "@" entity
reference: "#@" IDENTIFIER

entity: "[" _ws (IDENTIFIER _ws ":" _ws)? (entry_list (_ws SEP)? _ws)? "]"
entry_list: entry (_ws SEP _ws entry)*
?entry: property | value
property: IDENTIFIER _ws ":" _ws (TYPE_TAG _ws ":" _ws scalar | value)

array: (TYPE_TAG _ws)? "{" _ws (IDENTIFIER _ws ":" _ws)? (item_list (_ws SEP)? _ws)? "}"
item_list: array_item (_ws SEP _ws array_item)*
array_item: (TYPE_TAG _ws ":" _ws scalar) | value

?value: reference
      | anon_ref
      | entity
      | array
      | scalar

?scalar: BOOLEAN
       | NULL
       | TIMESTAMP
       | DATE
       | FLOAT
       | INT
       | STRING
       | UNQUOTED

SEP: "," | "|"
TYPE_TAG.2: "DGT" | "CHR" | "BLN" | "INT" | "RL" | "DT" | "TST" | "WD" | "STR" | "NUL"
BOOLEAN.2: "true" | "false"
NULL.2: "null"
DATE.2: /[0-9]{8}/
TIMESTAMP.3: /[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2})?(Z|[+-][0-9]{2}:[0-9]{2})/
FLOAT.2: /-?[0-9]+\.[0-9]+/
INT.1: /-?[0-9]+/
IDENTIFIER: /[a-zA-Z_$][a-zA-Z0-9_$]*/
STRING: /"([^"\\\x00-\x1f\x7f]|\\(["\\\/bfnrt]|u[0-9a-fA-F]{4}))*"/
UNQUOTED: /[^\[\]{}:#@,|"\\\n\r\t \x00-\x1f\x7f]+/

_ws: /[ \t\n\r]/*
'''


class CisseAIGrammar:
    """Helper to generate constrained decoding grammars tailored to specific structured output schemas."""

    @staticmethod
    def get_base_gbnf() -> str:
        """Return the universal CISSE v1.1.0 GBNF grammar for llama.cpp / Ollama."""
        return CISSE_GBNF_GRAMMAR

    @staticmethod
    def get_base_ebnf() -> str:
        """Return the universal CISSE v1.1.0 EBNF grammar for Outlines / Lark / vLLM."""
        return CISSE_EBNF_GRAMMAR

    @staticmethod
    def build_entity_gbnf(entity_name: str, schema_fields: Dict[str, str]) -> str:
        """
        Generate a deterministic LL(1) constrained GBNF grammar strictly matching a target entity schema.

        Args:
            entity_name: The fixed entity header name, e.g. "Workload" or "SearchResult".
            schema_fields: Mapping of field_name to expected CISSE type category
                           ("DGT", "CHR", "WD", "INT", "RL", "BLN", "STR", "DT", "TST", "NUL", "ANY").
        """
        lines = [
            f"# Constrained LL(1) GBNF for [{entity_name}: ...]",
            f'root ::= ws "[{entity_name}:" ws fields ws "]" ws',
            "ws ::= [ \\t\\n\\r]*",
        ]

        field_rules = []
        for k, v in schema_fields.items():
            rule_name = f"field_{k}"
            type_rule = CisseAIGrammar._type_to_gbnf_rule(v)
            field_rules.append(f'{rule_name} ::= "{k}:" ws {type_rule}')

        fields_seq = ' ws "|" ws '.join([f"field_{k}" for k in schema_fields.keys()])
        lines.append(f"fields ::= {fields_seq}")
        lines.extend(field_rules)

        # Primitive helpers
        lines.append('digit ::= [0-9]')
        lines.append('char_lit ::= [^\\[\\]{}:#@,|"\\\\\\n\\r\\t \\x00-\\x1f\\x7f]')
        lines.append('boolean ::= "true" | "false"')
        lines.append('null_lit ::= "null"')
        lines.append('integer ::= "-"? [0-9]+')
        lines.append('float_num ::= "-"? [0-9]+ "." [0-9]+')
        lines.append(
            'quoted_string ::= "\\"" ( [^"\\\\\\x00-\\x1f\\x7f] | "\\\\" ( ["\\\\/bfnrt] | "u" [0-9a-fA-F]{4} ) )* "\\""'
        )
        lines.append("date ::= [0-9]{8}")
        lines.append(
            'timestamp ::= [0-9]{4} "-" [0-9]{2} "-" [0-9]{2} "T" [0-9]{2} ":" [0-9]{2} '
            '( ":" [0-9]{2} )? ( "Z" | [+-] [0-9]{2} ":" [0-9]{2} )'
        )
        lines.append("word ::= [a-zA-Z0-9_-]+")

        return "\n".join(lines) + "\n"

    @staticmethod
    def _type_to_gbnf_rule(type_name: str) -> str:
        t = type_name.upper().strip()
        if t in ("DGT", "DIGIT"):
            return "digit"
        if t in ("CHR", "CHAR", "CHARACTER"):
            return "char_lit"
        if t in ("INT", "INTEGER"):
            return "integer"
        if t in ("RL", "REAL", "FLOAT", "DOUBLE"):
            return "float_num"
        if t in ("BLN", "BOOLEAN", "BOOL"):
            return "boolean"
        if t in ("DT", "DATE"):
            return "date"
        if t in ("TST", "TIMESTAMP", "DATETIME"):
            return "timestamp"
        if t in ("NUL", "NULL"):
            return "null_lit"
        if t in ("WD", "WORD"):
            return "word"
        if t in ("STR", "STRING"):
            return "quoted_string"
        return "( boolean | null_lit | timestamp | date | float_num | integer | quoted_string | word )"


# ---------------------------------------------------------------------------
# 2. Bounded-Frame Incremental Streaming Parser for LLM Token Generation
# ---------------------------------------------------------------------------

class StreamEventType:
    ENTITY_START = "ENTITY_START"
    FIELD = "FIELD"
    ENTITY_END = "ENTITY_END"
    ARRAY_START = "ARRAY_START"
    ARRAY_ITEM = "ARRAY_ITEM"
    ARRAY_END = "ARRAY_END"
    ERROR = "ERROR"


@dataclass
class StreamEvent:
    event_type: str
    path: str
    name: Optional[str] = None
    value: Any = None
    raw_buffer: str = ""
    error: Optional[CisseError] = None


@dataclass
class _OpenContainer:
    kind: str  # "[" or "{"
    start_idx: int
    header_resolved: bool = False
    name: Optional[str] = None
    path_segment: str = "[]"
    header_probe: str = ""


_HEADER_PROBE_RE = re.compile(
    r"^\s*([a-zA-Z_$][a-zA-Z0-9_$]*)\s*:\s*(.*)$",
    re.DOTALL,
)
_SECOND_ID_COLON_RE = re.compile(r"^([a-zA-Z_$][a-zA-Z0-9_$]*)\s*:")
_PARTIAL_ID_RE = re.compile(r"^[a-zA-Z_$][a-zA-Z0-9_$]*\s*$")
_FIRST_ID_PARTIAL_RE = re.compile(r"^\s*(?:[a-zA-Z_$][a-zA-Z0-9_$]*\s*)?$")
_DEF_PREAMBLE_RE = re.compile(
    r"^#@\s*[a-zA-Z_$][a-zA-Z0-9_$]*\s*(?:(DGT|CHR|BLN|INT|RL|DT|TST|WD|STR|NUL)\s*)?$"
)


class StreamingCisseParser:
    """
    Bounded-frame incremental push parser for CISSE token streams.

    Memory & Error Semantics
    ------------------------
    - Lexical control state (`_in_string`, `_escape`, `_in_comment`, and `_stack` of depth
      `D <= policy.maxDepth`) occupies O(D) = O(1) bounded space.
    - Inter-frame whitespace and `#` / `//` comments at depth 0 are discarded immediately
      in O(1) space (`active_buffer_bytes == 0` between top-level frames).
    - While a top-level entity or array is open, `_frame_chars` buffers only the active
      top-level frame (capped by `max_frame_bytes`, defaulting to `policy.maxBytes`),
      and clears immediately when that top-level container closes. Peak working buffer
      memory over a stream of K top-level entities is therefore Theta(B_max + B_defs),
      where B_max = max_i |E_i| is the largest single top-level entity and B_defs is the
      size of retained top-level `#@id` definitions — independent of stream entity count K.
    - By default (`on_error="raise"`), any lexical, syntactic, type, or security violation
      in `feed()` or `finish()` raises the exact `CisseError` (`CisseSyntaxError`,
      `CisseTypeError`, `CisseSecurityError`). Passing `on_error="event"` emits explicit
      `StreamEvent(StreamEventType.ERROR, ..., error=exc)` events instead of hiding failures
      as `ENTITY_END` with `value=None`.
    """

    def __init__(
        self,
        policy: Optional[SecurityPolicy] = None,
        *,
        on_error: str = "raise",
        max_frame_bytes: Optional[int] = None,
    ) -> None:
        if on_error not in ("raise", "event"):
            raise ValueError("on_error must be 'raise' or 'event'")
        self.policy = policy or SecurityPolicy()
        self.on_error = on_error
        self.max_frame_bytes = max_frame_bytes if max_frame_bytes is not None else self.policy.maxBytes
        if self.max_frame_bytes < 1 or self.max_frame_bytes > self.policy.maxBytes:
            raise CisseSecurityError(
                f"max_frame_bytes ({self.max_frame_bytes}) must be in [1, policy.maxBytes ({self.policy.maxBytes})]"
            )

        self._frame_chars: List[str] = []
        self._frame_bytes = 0
        self._top_preamble: List[str] = []
        self._in_top_def = False
        self._definitions: List[str] = []
        self._definitions_bytes = 0

        self._stack: List[_OpenContainer] = []
        self._current_path: List[str] = []
        self._in_string = False
        self._escape = False
        self._in_comment = False
        self._pending_prefix = ""  # "/" or "#" awaiting 1-char disambiguation
        self._offset = 0

    @property
    def active_buffer_bytes(self) -> int:
        """Current UTF-8 byte size of the in-flight frame buffer (0 between top-level entities)."""
        return self._frame_bytes + sum(len(c.encode("utf-8")) for c in self._top_preamble)

    @property
    def buffer(self) -> str:
        """Current in-flight active frame text (empty string between top-level frames)."""
        return "".join(self._top_preamble) + "".join(self._frame_chars)

    def _handle_error(
        self,
        exc: CisseError,
        path: str = "",
        name: Optional[str] = None,
        raw_buffer: str = "",
    ) -> Iterator[StreamEvent]:
        if self.on_error == "raise":
            raise exc
        yield StreamEvent(
            StreamEventType.ERROR,
            path,
            name=name,
            value=None,
            raw_buffer=raw_buffer,
            error=exc,
        )

    def _reset_active_frame(self) -> None:
        self._frame_chars.clear()
        self._frame_bytes = 0
        self._top_preamble.clear()
        self._in_top_def = False
        self._stack.clear()
        self._current_path.clear()
        self._in_string = False
        self._escape = False

    def _append_frame_text(self, text: str) -> None:
        byte_len = len(text) if text.isascii() else len(text.encode("utf-8"))
        if self._frame_bytes + self._definitions_bytes + byte_len > self.policy.maxBytes:
            raise CisseSecurityError(
                f"Streaming payload exceeded maxBytes ({self.policy.maxBytes}) at offset {self._offset}"
            )
        if self._frame_bytes + byte_len > self.max_frame_bytes:
            raise CisseSecurityError(
                f"Active streaming frame exceeded max_frame_bytes ({self.max_frame_bytes}) at offset {self._offset}"
            )
        self._frame_chars.append(text)
        self._frame_bytes += byte_len

    def _try_resolve_entity_header(self, entry: _OpenContainer, force: bool = False) -> Iterator[StreamEvent]:
        """Incrementally execute CISSE's 2-token entity header disambiguation on `entry`."""
        if entry.header_resolved or entry.kind != "[":
            return

        probe = entry.header_probe
        if not force and _FIRST_ID_PARTIAL_RE.match(probe):
            return

        m = _HEADER_PROBE_RE.match(probe)
        if m is None:
            # Does not start with `<ID>:` -> definitely an unnamed entity
            entry.header_resolved = True
            entry.name = None
            entry.path_segment = "[]"
            self._current_path.append(entry.path_segment)
            yield StreamEvent(StreamEventType.ENTITY_START, ".".join(self._current_path), name=None)
            return

        first_id, rest = m.group(1), m.group(2)
        if not rest and not force:
            return

        if rest.startswith(("[", "{", "@", "]")) or rest.startswith("#@"):
            is_named = True
        elif not force and rest == "#":
            return
        elif _SECOND_ID_COLON_RE.match(rest) is not None:
            is_named = True
        elif not force and _PARTIAL_ID_RE.match(rest):
            # Still scanning potential second identifier before seeing ':' or delimiter
            return
        else:
            is_named = False

        entry.header_resolved = True
        entry.name = first_id if is_named else None
        entry.path_segment = first_id if is_named else "[]"
        self._current_path.append(entry.path_segment)
        yield StreamEvent(StreamEventType.ENTITY_START, ".".join(self._current_path), name=entry.name)

    def _feed_resolved_char(self, ch: str) -> Iterator[StreamEvent]:
        """Process a single character after `//` vs `/` and `#@` vs `#` disambiguation."""
        # 1. Inside line comment
        if self._in_comment:
            if self._stack or self._in_top_def:
                self._append_frame_text(ch)
            if ch in ("\n", "\r"):
                self._in_comment = False
            return

        # 2. Inside double-quoted string (always inside a container)
        if self._in_string:
            self._append_frame_text(ch)
            if self._stack and not self._stack[-1].header_resolved:
                self._stack[-1].header_probe += ch
                yield from self._try_resolve_entity_header(self._stack[-1])
            if self._escape:
                self._escape = False
            elif ch == "\\":
                self._escape = True
            elif ch == '"':
                self._in_string = False
            return

        # 3. At top level outside any open container (`depth == 0`)
        if not self._stack:
            if self._in_top_def:
                if ch in ("[", "{"):
                    preamble = "".join(self._top_preamble)
                    if not _DEF_PREAMBLE_RE.match(preamble):
                        exc = CisseSyntaxError(
                            f"Malformed top-level #@id definition header '{preamble.strip()}'",
                            self._offset,
                        )
                        self._reset_active_frame()
                        yield from self._handle_error(exc, raw_buffer=preamble + ch)
                        return
                    self._top_preamble.clear()
                    self._append_frame_text(preamble)
                    yield from self._open_container(ch)
                    return
                self._top_preamble.append(ch)
                if len(self._top_preamble) > 256:
                    bad = "".join(self._top_preamble)
                    self._reset_active_frame()
                    yield from self._handle_error(
                        CisseSyntaxError("Invalid or oversized #@id definition header", self._offset),
                        raw_buffer=bad,
                    )
                return

            # Not in `#@id` definition: discard inter-frame whitespace in O(1) space
            if not self._top_preamble and ch in (" ", "\t", "\n", "\r"):
                return

            if ch in ("[", "{"):
                if self._top_preamble:
                    pre = "".join(self._top_preamble).strip()
                    valid_pre = (ch == "[" and pre == "@") or (ch == "{" and pre in validTypeTags)
                    if not valid_pre:
                        raw = "".join(self._top_preamble) + ch
                        self._reset_active_frame()
                        yield from self._handle_error(
                            CisseSyntaxError(f"Unexpected top-level token '{pre}' before '{ch}'", self._offset),
                            raw_buffer=raw,
                        )
                        return
                    self._append_frame_text("".join(self._top_preamble))
                    self._top_preamble.clear()
                yield from self._open_container(ch)
                return

            if ch in ("]", "}"):
                raw = "".join(self._top_preamble) + ch
                self._reset_active_frame()
                yield from self._handle_error(
                    CisseSyntaxError(f"Unexpected closing delimiter '{ch}' at top level", self._offset),
                    raw_buffer=raw,
                )
                return

            # Allow `@` before `[` or `TYPE` + optional whitespace before `{`
            if ch == "@" and not self._top_preamble:
                self._top_preamble.append(ch)
                return
            if ("A" <= ch <= "Z") or (self._top_preamble and ch in (" ", "\t", "\n", "\r")):
                self._top_preamble.append(ch)
                stripped = "".join(self._top_preamble).strip()
                if stripped != "@" and not any(tag.startswith(stripped) for tag in validTypeTags):
                    self._reset_active_frame()
                    yield from self._handle_error(
                        CisseSyntaxError(f"Unexpected top-level token '{stripped}'", self._offset),
                        raw_buffer=stripped,
                    )
                return

            bad_tok = "".join(self._top_preamble) + ch
            self._reset_active_frame()
            yield from self._handle_error(
                CisseSyntaxError(f"Unexpected top-level character '{ch}'", self._offset),
                raw_buffer=bad_tok,
            )
            return

        # 4. Inside an active container (`len(self._stack) >= 1`)
        if ch == '"':
            self._in_string = True
            self._append_frame_text(ch)
            if not self._stack[-1].header_resolved:
                self._stack[-1].header_probe += ch
                yield from self._try_resolve_entity_header(self._stack[-1])
            return

        if ch in ("[", "{"):
            # Before pushing child container, feed `ch` to parent header probe so `[Name: [Child...]]` resolves `Name`
            if not self._stack[-1].header_resolved:
                self._stack[-1].header_probe += ch
                yield from self._try_resolve_entity_header(self._stack[-1], force=True)
            yield from self._open_container(ch)
            return

        if ch in ("]", "}"):
            yield from self._close_container(ch)
            return

        self._append_frame_text(ch)
        if not self._stack[-1].header_resolved and len(self._stack[-1].header_probe) < 256:
            self._stack[-1].header_probe += ch
            yield from self._try_resolve_entity_header(self._stack[-1])

    def _open_container(self, ch: str) -> Iterator[StreamEvent]:
        new_depth = len(self._stack) + 1
        if new_depth > self.policy.maxDepth:
            self._reset_active_frame()
            yield from self._handle_error(
                CisseSecurityError(
                    f"Streaming nesting depth {new_depth} exceeds maxDepth ({self.policy.maxDepth}) at offset {self._offset}"
                )
            )
            return
        start_idx = len(self._frame_chars)
        self._append_frame_text(ch)
        entry = _OpenContainer(kind=ch, start_idx=start_idx)
        if ch == "{":
            entry.header_resolved = True
            entry.path_segment = "{}"
            self._current_path.append(entry.path_segment)
            yield StreamEvent(StreamEventType.ARRAY_START, ".".join(self._current_path))
        self._stack.append(entry)

    def _close_container(self, ch: str) -> Iterator[StreamEvent]:
        expected_open = "[" if ch == "]" else "{"
        top = self._stack[-1]
        if top.kind != expected_open:
            bad_frame = "".join(self._frame_chars) + ch
            path_str = ".".join(self._current_path)
            self._reset_active_frame()
            yield from self._handle_error(
                CisseSyntaxError(
                    f"Mismatched closing delimiter '{ch}' for '{top.kind}'",
                    self._offset,
                ),
                path=path_str,
                name=top.name,
                raw_buffer=bad_frame,
            )
            return

        if top.kind == "[" and not top.header_resolved:
            top.header_probe += ch
            yield from self._try_resolve_entity_header(top, force=True)

        self._append_frame_text(ch)
        ent_info = self._stack.pop()
        path_str = ".".join(self._current_path)
        if self._current_path:
            self._current_path.pop()

        is_top_level = not self._stack
        if is_top_level and self._in_top_def:
            def_snippet = "".join(self._frame_chars)
            full_defs = ("\n".join(self._definitions) + "\n" + def_snippet) if self._definitions else def_snippet
            self._reset_active_frame()
            try:
                parseDocument(full_defs, policy=self.policy, resolveRefs=True)
            except CisseError as exc:
                yield from self._handle_error(exc, path=path_str, name=ent_info.name, raw_buffer=def_snippet)
                return
            self._definitions.append(def_snippet)
            self._definitions_bytes += len(def_snippet.encode("utf-8"))
            return

        snippet = "".join(self._frame_chars[ent_info.start_idx :]) if not is_top_level else "".join(self._frame_chars)
        if is_top_level:
            self._reset_active_frame()

        parse_input = ("\n".join(self._definitions) + "\n" + snippet) if self._definitions else snippet
        try:
            parsed = loads(parse_input, policy=self.policy)
        except CisseError as exc:
            if not is_top_level and self.on_error == "event":
                # Keep outer scan state or reset cleanly on syntax errors
                yield from self._handle_error(exc, path=path_str, name=ent_info.name, raw_buffer=snippet)
                return
            self._reset_active_frame()
            yield from self._handle_error(exc, path=path_str, name=ent_info.name, raw_buffer=snippet)
            return

        val = parsed[-1] if parsed else None
        event_type = StreamEventType.ENTITY_END if ch == "]" else StreamEventType.ARRAY_END
        yield StreamEvent(
            event_type,
            path_str,
            name=ent_info.name if ch == "]" else None,
            value=val,
            raw_buffer=snippet,
        )

    def feed(self, chunk: str) -> Iterator[StreamEvent]:
        """Feed an incoming token chunk from an LLM stream and yield parsed events."""
        for ch in chunk:
            if self._pending_prefix:
                prev = self._pending_prefix
                self._pending_prefix = ""
                if prev == "/":
                    if ch == "/":
                        self._in_comment = True
                        if self._stack or self._in_top_def:
                            self._append_frame_text("//")
                        self._offset += 1
                        continue
                    # Single '/' was not a '//' comment
                    if not self._stack and not self._in_top_def:
                        raw = "".join(self._top_preamble) + "/" + ch
                        self._reset_active_frame()
                        yield from self._handle_error(
                            CisseSyntaxError("Unexpected '/' at top level", self._offset - 1),
                            raw_buffer=raw,
                        )
                        self._offset += 1
                        continue
                    try:
                        yield from self._feed_resolved_char("/")
                    except CisseError as exc:
                        self._reset_active_frame()
                        yield from self._handle_error(exc)
                        self._offset += 1
                        continue
                elif prev == "#":
                    if ch == "@":
                        if not self._stack and not self._in_top_def:
                            if self._top_preamble:
                                bad = "".join(self._top_preamble) + "#@"
                                self._reset_active_frame()
                                yield from self._handle_error(
                                    CisseSyntaxError("Unexpected preamble before #@id definition", self._offset - 1),
                                    raw_buffer=bad,
                                )
                                self._offset += 1
                                continue
                            self._in_top_def = True
                            self._top_preamble.append("#@")
                        else:
                            try:
                                self._append_frame_text("#@")
                                if self._stack and not self._stack[-1].header_resolved:
                                    self._stack[-1].header_probe += "#@"
                                    yield from self._try_resolve_entity_header(self._stack[-1])
                            except CisseError as exc:
                                self._reset_active_frame()
                                yield from self._handle_error(exc)
                        self._offset += 1
                        continue
                    # Single '#' starts a line comment
                    if self._stack or self._in_top_def:
                        try:
                            self._append_frame_text("#" + ch)
                        except CisseError as exc:
                            self._reset_active_frame()
                            yield from self._handle_error(exc)
                            self._offset += 1
                            continue
                    if ch not in ("\n", "\r"):
                        self._in_comment = True
                    self._offset += 1
                    continue

            if not self._in_string and not self._in_comment and ch in ("/", "#"):
                self._pending_prefix = ch
                self._offset += 1
                continue

            try:
                yield from self._feed_resolved_char(ch)
            except CisseError as exc:
                raw = self.buffer
                self._reset_active_frame()
                yield from self._handle_error(exc, raw_buffer=raw)
            self._offset += 1

    def finish(self) -> Iterator[StreamEvent]:
        """Validate end-of-stream state, raising CisseSyntaxError on truncated frames or strings."""
        if self._pending_prefix:
            prev = self._pending_prefix
            self._pending_prefix = ""
            if prev == "#":
                # Trailing '#' comment at EOF is valid trivia if outside an open container
                if not self._stack and not self._in_top_def and not self._top_preamble:
                    return
            raw = self.buffer + prev
            self._reset_active_frame()
            yield from self._handle_error(
                CisseSyntaxError(f"Unexpected trailing '{prev}' at end of stream", self._offset),
                raw_buffer=raw,
            )
            return

        self._in_comment = False

        if self._in_string:
            raw = self.buffer
            self._reset_active_frame()
            yield from self._handle_error(
                CisseSyntaxError("Unterminated quoted string at end of stream", self._offset),
                raw_buffer=raw,
            )
            return

        if self._stack:
            top = self._stack[-1]
            path_str = ".".join(self._current_path)
            raw = self.buffer
            self._reset_active_frame()
            yield from self._handle_error(
                CisseSyntaxError(
                    f"Unterminated container '{top.kind}' at end of stream",
                    self._offset,
                ),
                path=path_str,
                name=top.name,
                raw_buffer=raw,
            )
            return

        if self._in_top_def or self._top_preamble:
            raw = "".join(self._top_preamble)
            self._reset_active_frame()
            if raw.strip():
                yield from self._handle_error(
                    CisseSyntaxError(
                        f"Incomplete top-level token '{raw.strip()}' at end of stream",
                        self._offset,
                    ),
                    raw_buffer=raw,
                )


def loads_stream(
    token_iterator: Iterator[str],
    policy: Optional[SecurityPolicy] = None,
    *,
    include_arrays: bool = False,
) -> Iterator[Any]:
    """
    High-level generator yielding completed top-level CISSE entities (and optionally arrays)
    as tokens arrive from an LLM stream, while propagating all CisseError failures strictly.

    Peak active buffer memory is Theta(B_max + B_defs) — bounded by the largest single
    top-level entity plus any `#@id` definitions, independent of total stream entity count K.

    Usage::
        stream = openai.chat.completions.create(..., stream=True)
        tokens = (chunk.choices[0].delta.content or "" for chunk in stream)
        for obj in loads_stream(tokens):
            process_entity(obj)  # Real-time sub-turn handling!
    """
    parser = StreamingCisseParser(policy=policy, on_error="raise")
    accepted_types = (
        (StreamEventType.ENTITY_END, StreamEventType.ARRAY_END)
        if include_arrays
        else (StreamEventType.ENTITY_END,)
    )
    for chunk in token_iterator:
        for event in parser.feed(chunk):
            if event.event_type in accepted_types and not parser._stack:
                yield event.value
    for event in parser.finish():
        if event.event_type in accepted_types and not parser._stack:
            yield event.value


# ---------------------------------------------------------------------------
# 3. Schema Transpiler: JSON Schema & Pydantic -> Compact CISSE Signature
# ---------------------------------------------------------------------------

def json_schema_to_cisse_signature(json_schema: Dict[str, Any], entity_name: Optional[str] = None) -> str:
    """
    Transpile a verbose JSON Schema into a compact, human- and LLM-friendly CISSE signature.

    Example input:
        {"type": "object", "title": "User", "properties": {"id": {"type": "integer"}, "name": {"type": "string"}}}
    Output:
        "[User: id?: INT | name?: STR]"
    """
    name = entity_name or json_schema.get("title") or "Entity"
    properties = json_schema.get("properties", {})
    required = set(json_schema.get("required", []))

    field_parts = []
    for prop_name, prop_def in properties.items():
        type_str = _resolve_json_type(prop_def)
        is_req = prop_name in required
        req_suffix = "" if is_req else "?"
        field_parts.append(f"{prop_name}{req_suffix}: {type_str}")

    fields_joined = " | ".join(field_parts) if field_parts else "..."
    return f"[{name}: {fields_joined}]"


def pydantic_to_cisse_signature(pydantic_model: Any) -> str:
    """Extract model fields from a Pydantic Model (v1 or v2) and return its compact CISSE signature."""
    if hasattr(pydantic_model, "model_json_schema"):
        schema = pydantic_model.model_json_schema()
    elif hasattr(pydantic_model, "schema"):
        schema = pydantic_model.schema()
    elif isinstance(pydantic_model, dict):
        schema = pydantic_model
    else:
        raise TypeError(f"Unsupported model type: {type(pydantic_model)}")

    title = schema.get("title", getattr(pydantic_model, "__name__", "Entity"))
    return json_schema_to_cisse_signature(schema, entity_name=title)


def _resolve_json_type(prop: Dict[str, Any]) -> str:
    t = prop.get("type")
    fmt = prop.get("format", "")

    if t == "integer":
        return "INT"
    if t == "number":
        return "RL"
    if t == "boolean":
        return "BLN"
    if t == "string":
        if fmt in ("date-time", "timestamp"):
            return "TST"
        if fmt == "date":
            return "DT"
        return "STR"
    if t == "array":
        items = prop.get("items", {})
        sub = _resolve_json_type(items)
        return f"{{{sub}}}"
    if t == "object":
        title = prop.get("title", "Object")
        return f"[{title}: ...]"
    if "enum" in prop:
        return f"STR (enum: {','.join(map(str, prop['enum']))})"
    return "ANY"


# ---------------------------------------------------------------------------
# 4. System Prompts & Adapters for Foundation Models
# ---------------------------------------------------------------------------

def cisse_ai_system_prompt(target_schema: Optional[str] = None) -> str:
    """
    Produce a system prompt for foundational LLMs to output valid CISSE v1.1.0 payloads.
    """
    prompt = [
        "You are a specialized AI assistant that outputs structured data in CISSE (Comprehensive Intuitive Simple Structured Exchange) format.",
        "",
        "### CISSE Syntax Rules:",
        "1. Entities are enclosed in square brackets: `[EntityName: key1: val1 | key2: val2]`.",
        "2. Key-value fields are separated by pipes `|` (or commas `,`).",
        "3. Arrays use braces: `{item1, item2, item3}` or typed `INT{1, 2}` / `RL{0.5, 1.0}`.",
        "4. Native Types:",
        "   - String: unquoted token `word_token` or double-quoted `\"arbitrary string\"`.",
        "   - Integer: signed 64-bit integer, e.g. `42`, `-10`.",
        "   - Real/Float: decimal float, e.g. `3.1415`, `-0.5`.",
        "   - Boolean: `true` or `false`.",
        "   - Null: `null`.",
        "   - Date: `YYYYMMDD`, e.g. `20261228`.",
        "   - Timestamp: ISO-8601 with offset, e.g. `2026-12-28T03:25:00Z`.",
        "5. Shared References: Define once `#@id [Entity: ...]`, reference elsewhere `#@id`.",
        "6. For streaming tool calls, emit each tool call as a standalone top-level `[ToolName: ...]` entity.",
        "7. Do NOT include markdown code blocks unless requested. Output raw, valid CISSE directly.",
    ]

    if target_schema:
        prompt.append("")
        prompt.append(f"### Expected Output Schema:\n{target_schema}")

    return "\n".join(prompt)
