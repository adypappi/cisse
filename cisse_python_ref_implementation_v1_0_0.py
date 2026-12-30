"""
CISSE v1.1.0 Reference Parser & Serializer (Zero-Dependency Python Standard Library)
Authors: Dr. Ing. Djiguiba infracloud@sysetele.com

Quick Start (pydoc)
-------------------
Parse a CISSE string into native Python structures::

    from cisse_python_ref_implementation_v1_0_0 import SecurityPolicy, loads, loads_bytes, dumps

    data = loads('[Host: name: pstldev02 | port: INT: 8080 | proxy: null]')
    text = dumps({"name": "pstldev02", "port": 8080, "proxy": None}, entityName="Host")

Security Invariants
-------------------
All parsing and serialization entry points enforce `SecurityPolicy` bounds:
- `maxBytes` (default 10 MiB) checked before UTF-8 decoding in `loads_bytes`.
- `maxDepth` (default 64) checked both during parsing and post-expansion projection.
- `maxItems` (default 100,000), `maxStringBytes` (default 1 MiB), `maxExpandedNodes` (default 250,000).
- Duplicate key rejection, acyclic `#@id` reference DAGs, strict 9-escape table, and 64-bit integers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
import math
import re
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Set, Tuple, Union

__all__ = [
    "CisseError",
    "CisseSyntaxError",
    "CisseTypeError",
    "CisseSecurityError",
    "SecurityPolicy",
    "CisseScalar",
    "CisseReference",
    "CisseAnonymousRef",
    "CisseArray",
    "CisseEntity",
    "CisseNode",
    "CisseDocument",
    "CisseScanner",
    "ParseContext",
    "parseDocument",
    "loads",
    "loads_bytes",
    "dumps",
    "to_hocon",
    "to_json",
    "cisseExamples",
    "runExamples",
]


class CisseError(Exception):
    """Base exception for CISSE parsing, type, and security faults."""


class CisseSyntaxError(CisseError):
    """Raised when the input stream violates CISSE lexical or syntactic grammar."""

    def __init__(self, message: str, position: int) -> None:
        """Initialize syntax error with a human-readable message and byte/char offset."""
        self.position = position
        super().__init__(f"{message} at offset {position}")


class CisseTypeError(CisseError):
    """Raised when a value fails explicit type validation or 64-bit numeric bounds."""


class CisseSecurityError(CisseError):
    """Raised when a payload breaches a SecurityPolicy resource or graph invariant."""


@dataclass(frozen=True)
class SecurityPolicy:
    """Configurable resource budgets and parser invariants for untrusted CISSE payloads."""

    maxBytes: int = 10 * 1024 * 1024
    maxDepth: int = 64
    maxItems: int = 100_000
    maxStringBytes: int = 1 * 1024 * 1024
    maxExpandedNodes: int = 250_000
    allowDuplicateKeys: bool = False
    allowForwardRefs: bool = False

    def __post_init__(self) -> None:
        """Validate that all numeric resource budgets are >= 1."""
        # Reject zero/negative limits early so callers cannot disable DoS guards accidentally.
        for fieldName in ("maxBytes", "maxDepth", "maxItems", "maxStringBytes", "maxExpandedNodes"):
            if getattr(self, fieldName) < 1:
                raise CisseSecurityError(f"SecurityPolicy.{fieldName} must be >= 1")


@dataclass(frozen=True)
class CisseScalar:
    """Leaf AST node holding a typed scalar value and its original source token."""

    valueType: str
    raw: str
    value: Any


@dataclass(frozen=True)
class CisseReference:
    """AST placeholder referencing a named top-level definition (#@id)."""

    targetId: str


@dataclass(frozen=True)
class CisseAnonymousRef:
    """Inline anonymous entity reference (@[...])."""

    entity: CisseEntity


@dataclass(frozen=True)
class CisseArray:
    """Ordered array container ({...}) with optional name and homogeneous element type."""

    name: Optional[str]
    elementType: Optional[str]
    items: Tuple[CisseNode, ...]


@dataclass(frozen=True)
class CisseEntity:
    """Keyed entity container ([...]) holding named properties and positional children."""

    name: Optional[str]
    properties: Mapping[str, CisseNode]
    children: Tuple[CisseNode, ...]


CisseNode = Union[CisseScalar, CisseReference, CisseAnonymousRef, CisseArray, CisseEntity]


@dataclass(frozen=True)
class CisseDocument:
    """Top-level parsed CISSE document containing root nodes and #@id definitions."""

    nodes: Tuple[CisseNode, ...]
    definitions: Mapping[str, Union[CisseEntity, CisseArray]]


# ==============================================================================
# 1. TYPE VALIDATION & INFERENCE (Table-Driven, Zero Duplication)
# ==============================================================================

idRegex = re.compile(r"^[a-zA-Z_$][a-zA-Z0-9_$]*$")
wordRegex = re.compile(r"^[a-zA-Z0-9_-]+$")
intRegex = re.compile(r"^-?[0-9]+$")
realRegex = re.compile(r"^-?[0-9]+\.[0-9]+$")
dateRegex = re.compile(r"^[0-9]{8}$")
tstRegex = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)
int64Min = -(1 << 63)
int64Max = (1 << 63) - 1


def parseDateValue(raw: str) -> Optional[date]:
    """Validate and parse a YYYYMMDD string into a Gregorian calendar date."""
    if not dateRegex.match(raw):
        return None
    try:
        return date(int(raw[0:4]), int(raw[4:6]), int(raw[6:8]))
    except ValueError:
        return None


def parseTimestampValue(raw: str) -> Optional[datetime]:
    """Validate and parse an ISO-8601 date-time with explicit UTC or numeric offset."""
    if not tstRegex.match(raw):
        return None
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def parseIntValue(raw: str) -> Optional[int]:
    """Parse a signed integer within 64-bit two's-complement bounds."""
    if not intRegex.match(raw):
        return None
    val = int(raw)
    return val if int64Min <= val <= int64Max else None


def parseRealValue(raw: str, allowIntForm: bool = False) -> Optional[float]:
    """Parse a finite IEEE-754 double-precision float, rejecting NaN/Inf."""
    matched = realRegex.match(raw) or (allowIntForm and intRegex.match(raw))
    if not matched:
        return None
    val = float(raw)
    return val if math.isfinite(val) else None


def parseBoolValue(raw: str) -> Optional[bool]:
    """Parse exact lowercase boolean literals ('true' or 'false')."""
    return {"true": True, "false": False}.get(raw)


# Sentinel distinguishes a valid 'null' parse from a validation failure (None).
_NUL_SENTINEL = object()


def parseNullValue(raw: str) -> Optional[object]:
    """Parse exact lowercase 'null' literal, returning _NUL_SENTINEL on match."""
    return _NUL_SENTINEL if raw == "null" else None


typeValidators: Mapping[str, Callable[[str], Optional[Any]]] = {
    "DGT": lambda raw: raw if len(raw) == 1 and "0" <= raw <= "9" else None,
    "CHR": lambda raw: raw if len(raw) == 1 else None,
    "BLN": parseBoolValue,
    "INT": parseIntValue,
    "RL": lambda raw: parseRealValue(raw, allowIntForm=False),
    "DT": parseDateValue,
    "TST": parseTimestampValue,
    "WD": lambda raw: raw if wordRegex.match(raw) else None,
    "STR": lambda raw: raw,
    "NUL": parseNullValue,
}

validTypeTags: FrozenSet[str] = frozenset(typeValidators.keys())

inferenceChain: Tuple[Tuple[str, Callable[[str], Optional[Any]]], ...] = (
    ("BLN", parseBoolValue),
    ("NUL", parseNullValue),
    ("TST", parseTimestampValue),
    ("DT", parseDateValue),
    ("RL", lambda raw: parseRealValue(raw, allowIntForm=False)),
    ("INT", parseIntValue),
)


def resolveScalar(raw: str, explicitType: Optional[str], isQuoted: bool, position: int) -> CisseScalar:
    """Resolve a scanned scalar token using explicit type tags or the Infer(w) cascade."""
    if explicitType is not None:
        validator = typeValidators.get(explicitType)
        if validator is None:
            raise CisseTypeError(f"Unsupported type '{explicitType}' at offset {position}")
        parsed = validator(raw)
        if parsed is None:
            raise CisseTypeError(f"Invalid {explicitType} value '{raw}' at offset {position}")
        return CisseScalar(explicitType, raw, None if parsed is _NUL_SENTINEL else parsed)

    # Quoted literals always resolve to STR without implicit coercion.
    if isQuoted or not raw:
        return CisseScalar("STR", raw, raw)

    # Fast first-character dispatch equivalent to inferenceChain (BLN -> NUL -> TST -> DT -> RL -> INT -> STR).
    c0 = raw[0]
    if c0 == "t" and raw == "true":
        return CisseScalar("BLN", raw, True)
    if c0 == "f" and raw == "false":
        return CisseScalar("BLN", raw, False)
    if c0 == "n" and raw == "null":
        return CisseScalar("NUL", raw, None)

    if c0 == "-" or ("0" <= c0 <= "9"):
        rawLen = len(raw)
        if rawLen >= 17 and c0 != "-" and raw[4] == "-":
            tsVal = parseTimestampValue(raw)
            if tsVal is not None:
                return CisseScalar("TST", raw, tsVal)
        if rawLen == 8 and c0 != "-":
            dtVal = parseDateValue(raw)
            if dtVal is not None:
                return CisseScalar("DT", raw, dtVal)
        if "." in raw:
            rlVal = parseRealValue(raw, allowIntForm=False)
            if rlVal is not None:
                return CisseScalar("RL", raw, rlVal)
        intVal = parseIntValue(raw)
        if intVal is not None:
            return CisseScalar("INT", raw, intVal)
        if intRegex.match(raw):
            raise CisseTypeError(f"64-bit integer overflow '{raw}' at offset {position}")

    return CisseScalar("STR", raw, raw)


# ==============================================================================
# 2. STREAM SCANNER (Compiled Regex Chunking & Single-Pass Helpers)
# ==============================================================================

structuralDelims: FrozenSet[str] = frozenset("[]{}:#@,|\"\\\n\r\t ")
escapeMap: Mapping[str, str] = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}
idHeadRegex = re.compile(r"[a-zA-Z_$]")
idCharRegex = re.compile(r"[a-zA-Z0-9_$]")
_triviaRegex = re.compile(r"(?:[ \t\n\r]+|(?:#(?!@)|//)[^\n\r]*)+")
_identTokenRegex = re.compile(r"[a-zA-Z_$][a-zA-Z0-9_$]*")
_quotedChunkRegex = re.compile(r'[^"\\\x00-\x1f\x7f]+')
_unquotedFastRegex = re.compile(r'[^\[\]{}:#@,|"\\\n\r\t \x00-\x1f\x7f/]+')
_headerIdColonRegex = re.compile(r"([a-zA-Z_$][a-zA-Z0-9_$]*)[ \t\n\r]*:")
_typeColonRegex = re.compile(r"(DGT|CHR|BLN|INT|RL|DT|TST|WD|STR|NUL)[ \t\n\r]*:")
_typeBraceRegex = re.compile(r"(DGT|CHR|BLN|INT|RL|DT|TST|WD|STR|NUL)[ \t\n\r]*(?=\{)")

tstTokenRegex = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:Z|[+-][0-9]{2}:[0-9]{2})"
)


class CisseScanner:
    """Single-pass lexical scanner enforcing UTF-8 validity and byte budgets."""

    def __init__(self, source: str, policy: SecurityPolicy) -> None:
        """Validate UTF-8 encoding and payload size against `policy.maxBytes`."""
        if source.isascii():
            rawLen = len(source)
        else:
            try:
                rawLen = len(source.encode("utf-8", errors="strict"))
            except UnicodeEncodeError as err:
                raise CisseSyntaxError(f"Invalid Unicode scalar in input: {err}", err.start) from err
        if rawLen > policy.maxBytes:
            raise CisseSecurityError(f"Payload size {rawLen} exceeds maxBytes ({policy.maxBytes})")
        self.src = source
        self.length = len(source)
        self.pos = 0
        self.policy = policy

    def eof(self) -> bool:
        """Return True when the cursor has reached the end of the input."""
        return self.pos >= self.length

    def peek(self, offset: int = 0) -> Optional[str]:
        """Return the character at cursor + offset without advancing."""
        idx = self.pos + offset
        return self.src[idx] if idx < self.length else None

    def startsWith(self, prefix: str) -> bool:
        """Return True if the remaining stream starts with `prefix`."""
        return self.src.startswith(prefix, self.pos)

    def skipTrivia(self) -> None:
        """Advance past ASCII whitespace and # (non-#@) or // single-line comments."""
        m = _triviaRegex.match(self.src, self.pos)
        if m is not None:
            self.pos = m.end()

    def expect(self, expected: str) -> None:
        """Consume `expected` at the current offset or raise CisseSyntaxError."""
        if self.pos >= self.length or self.src[self.pos] != expected:
            raise CisseSyntaxError(f"Expected '{expected}', found '{self.peek() or 'EOF'}'", self.pos)
        self.pos += 1

    def scanIdentifier(self) -> str:
        """Scan an identifier matching [a-zA-Z_$][a-zA-Z0-9_$]*."""
        self.skipTrivia()
        m = _identTokenRegex.match(self.src, self.pos)
        if m is None:
            raise CisseSyntaxError("Expected valid identifier", self.pos)
        self.pos = m.end()
        return m.group(0)

    def scanString(self) -> Tuple[str, bool]:
        """Scan either a quoted or unquoted scalar token and return (value, isQuoted)."""
        self.skipTrivia()
        if self.pos < self.length and self.src[self.pos] == '"':
            return (self.scanQuotedString(), True)
        return (self.scanUnquotedString(), False)

    def decodeEscape(self) -> str:
        """Decode one JSON-compatible escape sequence inside a quoted string."""
        if self.eof():
            raise CisseSyntaxError("Unterminated escape sequence", self.pos)
        esc = self.src[self.pos]
        self.pos += 1
        if esc in escapeMap:
            return escapeMap[esc]
        if esc != "u":
            raise CisseSyntaxError(f"Illegal escape sequence '\\{esc}'", self.pos - 1)
        hexDigits = self.src[self.pos:self.pos + 4]
        if len(hexDigits) < 4 or not all(c in "0123456789abcdefABCDEF" for c in hexDigits):
            raise CisseSyntaxError("Invalid \\uXXXX Unicode escape", self.pos)
        self.pos += 4
        codePoint = int(hexDigits, 16)
        if 0xD800 <= codePoint <= 0xDFFF:
            raise CisseSyntaxError("Unpaired UTF-16 surrogate in \\uXXXX", self.pos - 4)
        return chr(codePoint)

    def assertStringBudget(self, byteCount: int) -> None:
        """Enforce the per-string UTF-8 byte cap."""
        if byteCount > self.policy.maxStringBytes:
            raise CisseSecurityError(f"String exceeds maxStringBytes ({self.policy.maxStringBytes})")

    def scanQuotedString(self) -> str:
        """Scan a double-quoted string using C-regex chunking while rejecting control bytes."""
        startOffset = self.pos
        self.expect('"')
        src = self.src
        length = self.length
        maxBytes = self.policy.maxStringBytes

        # Fast path: single unescaped chunk followed immediately by closing quote.
        m = _quotedChunkRegex.match(src, self.pos)
        if m is not None:
            end = m.end()
            if end < length and src[end] == '"':
                chunk = m.group(0)
                byteLen = len(chunk) if chunk.isascii() else len(chunk.encode("utf-8"))
                if byteLen > maxBytes:
                    raise CisseSecurityError(f"String exceeds maxStringBytes ({maxBytes})")
                self.pos = end + 1
                return chunk

        parts: List[str] = []
        byteCount = 0
        while self.pos < length:
            m = _quotedChunkRegex.match(src, self.pos)
            if m is not None:
                chunk = m.group(0)
                byteCount += len(chunk) if chunk.isascii() else len(chunk.encode("utf-8"))
                self.assertStringBudget(byteCount)
                parts.append(chunk)
                self.pos = m.end()
                if self.pos >= length:
                    break
            ch = src[self.pos]
            self.pos += 1
            if ch == '"':
                return "".join(parts)
            if ord(ch) <= 0x1F or ord(ch) == 0x7F:
                raise CisseSyntaxError(f"Unescaped control character 0x{ord(ch):02x}", self.pos - 1)
            decoded = self.decodeEscape()
            byteCount += 1 if decoded.isascii() else len(decoded.encode("utf-8"))
            self.assertStringBudget(byteCount)
            parts.append(decoded)

        raise CisseSyntaxError("Unterminated quoted string", startOffset)

    def scanUnquotedString(self) -> str:
        """Scan an unquoted token, recognizing ISO-8601 timestamps that contain ':'."""
        src = self.src
        pos = self.pos
        length = self.length

        # Check ISO-8601 TST pattern only when the token starts like YYYY-.
        if pos + 17 <= length and "0" <= src[pos] <= "9" and src[pos + 4] == "-":
            tstMatch = tstTokenRegex.match(src, pos)
            if tstMatch is not None:
                end = tstMatch.end()
                if end == length or src[end] in structuralDelims or src.startswith("//", end):
                    self.pos = end
                    return tstMatch.group(0)

        # Fast path: scan contiguous characters containing no structural delimiters or '/'.
        m = _unquotedFastRegex.match(src, pos)
        if m is not None:
            end = m.end()
            if end == length or src[end] in structuralDelims:
                token = m.group(0)
                byteLen = len(token) if token.isascii() else len(token.encode("utf-8"))
                self.assertStringBudget(byteLen)
                self.pos = end
                return token
            pos = end

        start = self.pos
        while pos < length:
            ch = src[pos]
            if ch in structuralDelims or (ch == "/" and pos + 1 < length and src[pos + 1] == "/"):
                break
            if ord(ch) <= 0x1F or ord(ch) == 0x7F:
                raise CisseSyntaxError(f"Control character 0x{ord(ch):02x} in token", pos)
            pos += 1

        if pos == start:
            self.pos = pos
            raise CisseSyntaxError(f"Unexpected token '{self.peek() or 'EOF'}'", self.pos)

        self.pos = pos
        token = src[start:pos]
        byteLen = len(token) if token.isascii() else len(token.encode("utf-8"))
        self.assertStringBudget(byteLen)
        return token


# ==============================================================================
# 3. RECURSIVE-DESCENT PARSER (Unified Delimiter & Lookahead Helpers)
# ==============================================================================

class ParseContext:
    """Mutable parser state tracking #@id definitions and cumulative item/depth budgets."""

    def __init__(self, scanner: CisseScanner, policy: SecurityPolicy) -> None:
        """Initialize parser state with a `CisseScanner` and active `SecurityPolicy`."""
        self.scanner = scanner
        self.policy = policy
        self.definitions: Dict[str, Union[CisseEntity, CisseArray]] = {}
        self.itemCount = 0

    def enterDepth(self, depth: int) -> None:
        """Verify container nesting depth does not exceed policy.maxDepth."""
        if depth > self.policy.maxDepth:
            raise CisseSecurityError(
                f"Nesting depth {depth} exceeds maxDepth ({self.policy.maxDepth}) at offset {self.scanner.pos}"
            )

    def countItem(self) -> None:
        """Increment and enforce the cumulative item counter against policy.maxItems."""
        self.itemCount += 1
        if self.itemCount > self.policy.maxItems:
            raise CisseSecurityError(
                f"Cumulative items exceeded maxItems ({self.policy.maxItems}) at offset {self.scanner.pos}"
            )


def lookaheadTypeFollowedBy(scanner: CisseScanner, delimiter: str, consume: bool) -> Optional[str]:
    """Check if a valid TYPE tag precedes `delimiter` (':' or '{'), optionally consuming it."""
    save = scanner.pos
    scanner.skipTrivia()
    pattern = _typeColonRegex if delimiter == ":" else _typeBraceRegex
    m = pattern.match(scanner.src, scanner.pos)
    if m is not None:
        scanner.pos = m.end() if consume else save
        return m.group(1)
    scanner.pos = save
    return None


def tryScanHeaderId(scanner: CisseScanner) -> Optional[str]:
    """Attempt to scan an identifier followed by ':'; restore cursor without exceptions if absent."""
    save = scanner.pos
    scanner.skipTrivia()
    m = _headerIdColonRegex.match(scanner.src, scanner.pos)
    if m is not None:
        scanner.pos = m.end()
        return m.group(1)
    scanner.pos = save
    return None


def readDelimitedEntries(
    scanner: CisseScanner,
    closingChar: str,
    contextName: str,
    parseItemFn: Callable[[], None],
) -> None:
    """Read comma- or pipe-delimited container entries (allowing trailing delimiter) until `closingChar`."""
    first = True
    while True:
        scanner.skipTrivia()
        if scanner.peek() == closingChar:
            scanner.pos += 1
            return
        if not first:
            sep = scanner.peek()
            if sep is None:
                raise CisseSyntaxError(f"Unterminated {contextName}", scanner.pos)
            if sep not in (",", "|"):
                raise CisseSyntaxError(f"Expected ',' or '|' in {contextName}, found '{sep}'", scanner.pos)
            scanner.pos += 1
            scanner.skipTrivia()
            if scanner.peek() == closingChar:
                scanner.pos += 1
                return
        first = False
        parseItemFn()


def parseEntityHeader(scanner: CisseScanner) -> Optional[str]:
    """Disambiguate an optional entity name `[Name: ...]` from an unnamed `[key: val]` property."""
    save = scanner.pos
    firstId = tryScanHeaderId(scanner)
    if firstId is None:
        return None
    scanner.skipTrivia()
    afterFirst = scanner.pos
    hasNestedKey = tryScanHeaderId(scanner) is not None
    scanner.pos = afterFirst
    if hasNestedKey or scanner.peek() in ("[", "{", "@", "]") or scanner.startsWith("#@"):
        return firstId
    scanner.pos = save
    return None


def parseEntity(ctx: ParseContext, depth: int) -> CisseEntity:
    """Parse a keyed/positional `[...]` entity container while enforcing depth and item budgets."""
    ctx.enterDepth(depth)
    scanner = ctx.scanner
    scanner.expect("[")
    scanner.skipTrivia()

    entityName = parseEntityHeader(scanner)
    props: Dict[str, CisseNode] = {}
    children: List[CisseNode] = []

    def parseEntry() -> None:
        """Parse one keyed property or positional child inside an entity."""
        ctx.countItem()
        propKey = tryScanHeaderId(scanner)
        if propKey is None:
            children.append(parseValue(ctx, depth + 1, None))
            return
        if not ctx.policy.allowDuplicateKeys and propKey in props:
            raise CisseSecurityError(f"Duplicate property key '{propKey}' in entity")
        explicitType = lookaheadTypeFollowedBy(scanner, ":", consume=True)
        props[propKey] = parseValue(ctx, depth + 1, explicitType)

    readDelimitedEntries(scanner, "]", "entity", parseEntry)
    return CisseEntity(name=entityName, properties=props, children=tuple(children))


def parseArray(ctx: ParseContext, depth: int) -> CisseArray:
    """Parse a `{...}` or `TYPE{...}` array container with optional array name."""
    ctx.enterDepth(depth)
    scanner = ctx.scanner
    elemType = lookaheadTypeFollowedBy(scanner, "{", consume=True)
    scanner.expect("{")
    scanner.skipTrivia()

    arrayName: Optional[str] = None
    if elemType is None and lookaheadTypeFollowedBy(scanner, ":", consume=False) is None:
        arrayName = tryScanHeaderId(scanner)
    elif elemType is not None:
        arrayName = tryScanHeaderId(scanner)
    items: List[CisseNode] = []

    def parseElement() -> None:
        """Parse one element inside an array, applying array or per-element type tags."""
        ctx.countItem()
        itemType = elemType or lookaheadTypeFollowedBy(scanner, ":", consume=True)
        items.append(parseValue(ctx, depth + 1, itemType))

    readDelimitedEntries(scanner, "}", "array", parseElement)
    return CisseArray(name=arrayName, elementType=elemType, items=tuple(items))


def parseContainerOrRef(ctx: ParseContext, depth: int) -> Optional[CisseNode]:
    """Parse an entity, array, anonymous `@[...]` ref, or `#@id` reference if present."""
    scanner = ctx.scanner
    ch = scanner.peek()
    if ch == "[":
        return parseEntity(ctx, depth)
    if ch == "{" or lookaheadTypeFollowedBy(scanner, "{", consume=False) is not None:
        return parseArray(ctx, depth)
    if ch == "@":
        scanner.pos += 1
        return CisseAnonymousRef(parseEntity(ctx, depth))
    if scanner.startsWith("#@"):
        scanner.pos += 2
        refId = scanner.scanIdentifier()
        if not ctx.policy.allowForwardRefs and refId not in ctx.definitions:
            raise CisseSyntaxError(f"Forward or undefined reference '#@{refId}' disallowed", scanner.pos)
        return CisseReference(refId)
    return None


def parseValue(ctx: ParseContext, depth: int, expectedType: Optional[str]) -> CisseNode:
    """Parse any compound node or scalar value, enforcing `expectedType` when provided."""
    ctx.scanner.skipTrivia()
    compound = parseContainerOrRef(ctx, depth)
    if compound is not None:
        if expectedType is not None:
            raise CisseTypeError(f"Cannot apply scalar type {expectedType} to compound node")
        return compound

    startPos = ctx.scanner.pos
    raw, isQuoted = ctx.scanner.scanString()
    return resolveScalar(raw, expectedType, isQuoted, startPos)


def parseDefinition(ctx: ParseContext) -> Union[CisseEntity, CisseArray]:
    """Parse a top-level `#@id` template definition bound to an entity or array."""
    scanner = ctx.scanner
    scanner.pos += 2
    defId = scanner.scanIdentifier()
    if defId in ctx.definitions:
        raise CisseSecurityError(f"Duplicate definition '#@{defId}'")
    scanner.skipTrivia()

    if scanner.peek() == "[":
        target: Union[CisseEntity, CisseArray] = parseEntity(ctx, depth=1)
    elif scanner.peek() == "{" or lookaheadTypeFollowedBy(scanner, "{", consume=False) is not None:
        target = parseArray(ctx, depth=1)
    else:
        raise CisseSyntaxError(f"Definition '#@{defId}' must bind to Entity or Array", scanner.pos)

    ctx.definitions[defId] = target
    return target


# ==============================================================================
# 4. ACYCLIC REFERENCE RESOLUTION & NATIVE PROJECTION
# ==============================================================================

def resolveReferences(doc: CisseDocument, policy: SecurityPolicy) -> CisseDocument:
    """Resolve all #@id references while rejecting cycles and enforcing maxExpandedNodes."""
    visiting: Set[str] = set()
    resolvedDefs: Dict[str, Union[CisseEntity, CisseArray]] = {}
    expandedCount = 0

    def resolveRefTarget(targetId: str) -> Union[CisseEntity, CisseArray]:
        """Resolve and memoize a `#@id` definition while detecting reference cycles."""
        if targetId in visiting:
            raise CisseSecurityError(f"Cyclic reference detected involving '#@{targetId}'")
        if targetId in resolvedDefs:
            return resolvedDefs[targetId]
        if targetId not in doc.definitions:
            raise CisseSyntaxError(f"Undefined reference '#@{targetId}'", 0)
        visiting.add(targetId)
        expanded = resolveNode(doc.definitions[targetId])
        visiting.remove(targetId)
        assert isinstance(expanded, (CisseEntity, CisseArray))
        resolvedDefs[targetId] = expanded
        return expanded

    def resolveNode(node: CisseNode) -> CisseNode:
        """Recursively expand AST references while enforcing `policy.maxExpandedNodes`."""
        nonlocal expandedCount
        expandedCount += 1
        if expandedCount > policy.maxExpandedNodes:
            raise CisseSecurityError(
                f"Reference expansion exceeded maxExpandedNodes ({policy.maxExpandedNodes})"
            )
        if isinstance(node, CisseReference):
            return resolveRefTarget(node.targetId)
        if isinstance(node, CisseAnonymousRef):
            resolvedEnt = resolveNode(node.entity)
            assert isinstance(resolvedEnt, CisseEntity)
            return CisseAnonymousRef(resolvedEnt)
        if isinstance(node, CisseArray):
            return CisseArray(node.name, node.elementType, tuple(resolveNode(i) for i in node.items))
        if isinstance(node, CisseEntity):
            return CisseEntity(
                node.name,
                {k: resolveNode(v) for k, v in node.properties.items()},
                tuple(resolveNode(c) for c in node.children),
            )
        return node

    for defId in doc.definitions:
        resolveRefTarget(defId)

    return CisseDocument(
        nodes=tuple(resolveNode(n) for n in doc.nodes),
        definitions=resolvedDefs,
    )


@dataclass
class _ProjectionBudget:
    """Tracks materialized node count and depth during projection to block DAG amplification."""

    policy: SecurityPolicy
    expandedNodes: int = 0

    def enter(self, depth: int) -> None:
        """Record one materialized node and enforce post-expansion depth and node limits."""
        if depth > self.policy.maxDepth:
            raise CisseSecurityError(
                f"Expanded nesting depth {depth} exceeds maxDepth ({self.policy.maxDepth})"
            )
        self.expandedNodes += 1
        if self.expandedNodes > self.policy.maxExpandedNodes:
            raise CisseSecurityError(
                f"Materialized expansion exceeded maxExpandedNodes ({self.policy.maxExpandedNodes})"
            )


def projectEntity(entity: CisseEntity, budget: Optional[_ProjectionBudget] = None, depth: int = 1) -> Any:
    """Project a CisseEntity AST node into a Python dict (wrapping named entities)."""
    out: Dict[str, Any] = {k: projectNode(v, budget, depth + 1) for k, v in entity.properties.items()}
    unnamed: List[Any] = []

    for child in entity.children:
        if isinstance(child, CisseEntity) and child.name:
            body = projectNode(child, budget, depth + 1)[child.name]
            existing = out.get(child.name)
            out[child.name] = (
                [*existing, body] if isinstance(existing, list)
                else [existing, body] if existing is not None
                else body
            )
        else:
            unnamed.append(projectNode(child, budget, depth + 1))

    if unnamed:
        out["_children"] = unnamed
    return {entity.name: out} if entity.name else out


def projectNode(node: CisseNode, budget: Optional[_ProjectionBudget] = None, depth: int = 1) -> Any:
    """Project any CisseNode into native Python objects while charging `_ProjectionBudget`."""
    if budget is not None:
        budget.enter(depth)
    if isinstance(node, CisseScalar):
        return node.raw if isinstance(node.value, (date, datetime)) else node.value
    if isinstance(node, CisseReference):
        return f"#@{node.targetId}"
    if isinstance(node, CisseAnonymousRef):
        return projectNode(node.entity, budget, depth)
    if isinstance(node, CisseArray):
        items = [projectNode(i, budget, depth + 1) for i in node.items]
        return {node.name: items} if node.name else items
    if isinstance(node, CisseEntity):
        return projectEntity(node, budget, depth)
    raise TypeError(f"Unsupported AST node: {type(node)}")


def parseDocument(
    source: str,
    policy: Optional[SecurityPolicy] = None,
    resolveRefs: bool = True,
) -> CisseDocument:
    """Parse a CISSE string into a CisseDocument AST and optionally resolve acyclic references."""
    activePolicy = policy or SecurityPolicy()
    ctx = ParseContext(CisseScanner(source, activePolicy), activePolicy)
    nodes: List[CisseNode] = []

    while True:
        ctx.scanner.skipTrivia()
        if ctx.scanner.eof():
            break
        if ctx.scanner.startsWith("#@"):
            nodes.append(parseDefinition(ctx))
            continue
        node = parseContainerOrRef(ctx, depth=1)
        if node is None:
            raise CisseSyntaxError(f"Unexpected top-level token '{ctx.scanner.peek()}'", ctx.scanner.pos)
        nodes.append(node)

    doc = CisseDocument(nodes=tuple(nodes), definitions=ctx.definitions)
    return resolveReferences(doc, activePolicy) if resolveRefs else doc


def loads(source: str, policy: Optional[SecurityPolicy] = None) -> List[Any]:
    """Parse a CISSE string, resolve references, and project to native Python objects under policy bounds."""
    activePolicy = policy or SecurityPolicy()
    doc = parseDocument(source, policy=activePolicy, resolveRefs=True)
    budget = _ProjectionBudget(activePolicy)
    return [projectNode(node, budget=budget, depth=1) for node in doc.nodes]


def loads_bytes(data: bytes, policy: Optional[SecurityPolicy] = None) -> List[Any]:
    """Enforce maxBytes on raw bytes, decode strict UTF-8, and parse the CISSE document."""
    activePolicy = policy or SecurityPolicy()
    if len(data) > activePolicy.maxBytes:
        raise CisseSecurityError(f"Payload size {len(data)} exceeds maxBytes ({activePolicy.maxBytes})")
    try:
        source = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as err:
        raise CisseSyntaxError(f"Invalid UTF-8 byte sequence: {err}", err.start) from err
    return loads(source, policy=activePolicy)


# ==============================================================================
# 4B. SAFE CISSE v1.0.0 SERIALIZER (Zero-Dependency)
# ==============================================================================

_reverseEscapeMap: Mapping[str, str] = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def _quoteString(value: str) -> str:
    """Encode a Python string as a quoted CISSE literal with JSON-compatible escapes."""
    out: List[str] = ['"']
    for ch in value:
        if ch in _reverseEscapeMap:
            out.append(_reverseEscapeMap[ch])
        elif ord(ch) <= 0x1F or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _formatScalar(value: Any, explicitTypes: bool) -> str:
    """Format a Python scalar into CISSE syntax with optional explicit `:TYPE:` tags."""
    if isinstance(value, bool):
        return f"BLN: {'true' if value else 'false'}" if explicitTypes else ("true" if value else "false")
    if isinstance(value, int):
        if not (int64Min <= value <= int64Max):
            raise CisseTypeError(f"64-bit integer overflow during serialization: {value}")
        return f"INT: {value}" if explicitTypes else str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CisseTypeError(f"Non-finite float cannot be serialized in CISSE: {value}")
        rendered = repr(value)
        if "." not in rendered and "e" not in rendered and "E" not in rendered:
            rendered += ".0"
        return f"RL: {rendered}" if explicitTypes else rendered
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise CisseTypeError("CISSE TST requires timezone-aware datetime")
        rendered = value.isoformat(timespec="seconds")
        return f"TST: {rendered}" if explicitTypes else rendered
    if isinstance(value, date):
        rendered = value.strftime("%Y%m%d")
        return f"DT: {rendered}" if explicitTypes else rendered
    if isinstance(value, str):
        if not explicitTypes and wordRegex.match(value) and value not in ("true", "false", "null") and not intRegex.match(value) and not dateRegex.match(value):
            return value
        quoted = _quoteString(value)
        return f"STR: {quoted}" if explicitTypes else quoted
    if value is None:
        return "NUL: null" if explicitTypes else "null"
    raise CisseTypeError(f"Unsupported Python type for CISSE serialization: {type(value).__name__}")


def _serializeNode(
    value: Any,
    depth: int,
    policy: SecurityPolicy,
    seenIds: Set[int],
    indent: int,
    level: int,
    separator: str,
    explicitTypes: bool,
) -> str:
    """Recursively serialize a Python object into CISSE while rejecting cycles and excess depth."""
    if depth > policy.maxDepth:
        raise CisseSecurityError(f"Serialization depth {depth} exceeds maxDepth ({policy.maxDepth})")

    if isinstance(value, Mapping):
        objId = id(value)
        if objId in seenIds:
            raise CisseSecurityError("Cyclic Python container detected during serialization")
        seenIds.add(objId)
        try:
            if not value:
                return "[]"
            pad = " " * (indent * (level + 1)) if indent > 0 else ""
            closePad = " " * (indent * level) if indent > 0 else ""
            joiner = f"{separator}\n{pad}" if indent > 0 else f" {separator} "
            parts: List[str] = []
            for k, v in value.items():
                if not isinstance(k, str) or not idRegex.match(k):
                    raise CisseSyntaxError(f"Invalid CISSE property identifier '{k}'", 0)
                renderedVal = _serializeNode(v, depth + 1, policy, seenIds, indent, level + 1, separator, explicitTypes)
                parts.append(f"{k}: {renderedVal}")
            if indent > 0:
                return "[\n" + pad + joiner.join(parts) + "\n" + closePad + "]"
            return "[" + joiner.join(parts) + "]"
        finally:
            seenIds.remove(objId)

    if isinstance(value, (list, tuple)):
        objId = id(value)
        if objId in seenIds:
            raise CisseSecurityError("Cyclic Python sequence detected during serialization")
        seenIds.add(objId)
        try:
            if not value:
                return "{}"
            pad = " " * (indent * (level + 1)) if indent > 0 else ""
            closePad = " " * (indent * level) if indent > 0 else ""
            joiner = f",\n{pad}" if indent > 0 else ", "
            parts = [
                _serializeNode(item, depth + 1, policy, seenIds, indent, level + 1, separator, explicitTypes)
                for item in value
            ]
            if indent > 0:
                return "{\n" + pad + joiner.join(parts) + "\n" + closePad + "}"
            return "{" + joiner.join(parts) + "}"
        finally:
            seenIds.remove(objId)

    return _formatScalar(value, explicitTypes)


def dumps(
    data: Any,
    *,
    entityName: Optional[str] = None,
    indent: int = 2,
    separator: str = "|",
    explicitTypes: bool = False,
    policy: Optional[SecurityPolicy] = None,
) -> str:
    """Serialize a Python Mapping or sequence into a CISSE v1.0.0 document."""
    if separator not in (",", "|"):
        raise ValueError("separator must be ',' or '|'")
    activePolicy = policy or SecurityPolicy()
    seenIds: Set[int] = set()
    if entityName is not None:
        if not idRegex.match(entityName):
            raise CisseSyntaxError(f"Invalid CISSE entity name '{entityName}'", 0)
        if not isinstance(data, Mapping):
            raise CisseTypeError("entityName requires top-level data to be a Mapping")
        body = _serializeNode(data, 1, activePolicy, seenIds, indent, 0, separator, explicitTypes)
        rendered = f"[{entityName}:" + body[1:]
    else:
        if not isinstance(data, (Mapping, list, tuple)):
            raise CisseTypeError("Top-level CISSE document must be a Mapping or sequence")
        rendered = _serializeNode(data, 1, activePolicy, seenIds, indent, 0, separator, explicitTypes)
    if len(rendered.encode("utf-8")) > activePolicy.maxBytes:
        raise CisseSecurityError(f"Serialized output exceeds maxBytes ({activePolicy.maxBytes})")
    return rendered


def _format_hocon_val(val: Any, indent: int, depth: int, seen: Set[int]) -> str:
    """Recursively format a Python value into HOCON (Human-Optimized Config Object Notation)."""
    obj_id = id(val)
    if isinstance(val, (Mapping, list, tuple)):
        if obj_id in seen:
            raise CisseSecurityError("Circular structure detected during HOCON serialization")
        seen.add(obj_id)
    try:
        ind = " " * (indent * depth)
        child_ind = " " * (indent * (depth + 1))
        if val is None:
            return "null"
        if isinstance(val, bool):
            return "true" if val else "false"
        if isinstance(val, int):
            return str(val)
        if isinstance(val, float):
            s = str(val)
            return s if ("." in s or "e" in s or "E" in s) else f"{s}.0"
        if isinstance(val, (date, datetime)):
            return f'"{val.isoformat()}"'
        if isinstance(val, str):
            return json.dumps(val, ensure_ascii=False)
        if isinstance(val, (list, tuple)):
            if not val:
                return "[]"
            items = [_format_hocon_val(x, indent, depth + 1, seen) for x in val]
            if len(items) <= 4 and all("\n" not in it for it in items):
                return "[" + ", ".join(items) + "]"
            return "[\n" + ",\n".join(f"{child_ind}{it}" for it in items) + f"\n{ind}]"
        if isinstance(val, Mapping):
            if not val:
                return "{}"
            lines = []
            for k, v in val.items():
                k_str = str(k)
                safe_key = k_str if (k_str and k_str.replace("_", "").replace("-", "").isalnum()) else json.dumps(k_str)
                if isinstance(v, Mapping) and v:
                    lines.append(f"{child_ind}{safe_key} {{\n{_format_hocon_mapping_body(v, indent, depth + 1, seen)}\n{child_ind}}}")
                else:
                    lines.append(f"{child_ind}{safe_key} = {_format_hocon_val(v, indent, depth + 1, seen)}")
            return "{\n" + "\n".join(lines) + f"\n{ind}}}"
        return json.dumps(str(val), ensure_ascii=False)
    finally:
        if isinstance(val, (Mapping, list, tuple)):
            seen.remove(obj_id)


def _format_hocon_mapping_body(d: Mapping[Any, Any], indent: int, depth: int, seen: Set[int]) -> str:
    """Format inner key-value pairs of a HOCON mapping block without surrounding braces."""
    child_ind = " " * (indent * (depth + 1))
    lines = []
    for k, v in d.items():
        k_str = str(k)
        safe_key = k_str if (k_str and k_str.replace("_", "").replace("-", "").isalnum()) else json.dumps(k_str)
        if isinstance(v, Mapping) and v:
            lines.append(f"{child_ind}{safe_key} {{\n{_format_hocon_mapping_body(v, indent, depth + 1, seen)}\n{child_ind}}}")
        else:
            lines.append(f"{child_ind}{safe_key} = {_format_hocon_val(v, indent, depth + 1, seen)}")
    return "\n".join(lines)


def to_hocon(data: Any, *, indent: int = 2) -> str:
    """Convert CISSE-projected data (or native Python structures) into valid HOCON format.
    
    Produces Human-Optimized Config Object Notation (HOCON) text compatible with
    Lightbend Config and pyhocon, rendering objects as nested blocks and formatting
    arrays, primitives, strings, and dates cleanly.
    """
    seen: Set[int] = set()
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], Mapping):
        # Flatten top-level single CISSE entity list into root HOCON object
        return _format_hocon_val(data[0], indent, 0, seen) + "\n"
    res = _format_hocon_val(data, indent, 0, seen)
    return (res if res.endswith("\n") else f"{res}\n")


def to_json(data: Any, *, indent: Optional[int] = 2) -> str:
    """Convert CISSE-projected data into RFC 8259 JSON format."""
    def _default_encoder(o: Any) -> Any:
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        return str(o)
    return json.dumps(data, indent=indent, ensure_ascii=False, default=_default_encoder)


# ==============================================================================
# 5. USAGE EXAMPLES DEVOPSSEC / IAC / KUBERNETES
# ==============================================================================

cisseExamples: Mapping[str, str] = {
    "1_civilRegistryFrance": """
        # French civil registry extract (Mairie de Versailles - Service Etat Civil)
        [ActeNaissance:
          commune: STR: "Versailles",
          departement: DGT: 7,
          code_insee: INT: 78646,
          nom: STR: "Moreau",
          prenoms: STR: "Camille, Claire",
          sexe: CHR: F,
          date_naissance: DT: 19940819,
          declare_le: TST: 1994-08-21T10:15:00+02:00,
          nationalite_francaise: BLN: true
        ]
    """,
    "2_familyGarageInventory": """
        // Household vehicles owned by Laurent Bernard in Lyon
        [Proprietaire:
          nom: Bernard |
          prenom: Laurent |
          ville: "Lyon 6e" |
          [Vehicule: marque: Peugeot | modele: "308 SW" | immatriculation: STR: "GK-412-TR" | annee: INT: 2022] |
          [Vehicule: marque: Renault | modele: "Zoe R135" | immatriculation: STR: "FM-889-LP" | annee: INT: 2020] |
          "Bonus_50"
        ]
    """,
    "3_boulangeriePosOrder": """
        # Point-of-sale receipt - Boulangerie du Marche, Le Chesnay
        [TicketCaisse:
          boutique: STR: "Boulangerie du Marche",
          caisse: DGT: 2,
          horodatage: TST: 2026-11-28T08:42:15+01:00,
          paiement_cb: BLN: true,
          lignes: {
            [Article: libelle: "Baguette Tradition" | qte: INT: 2 | prix_unitaire: RL: 1.35],
            [Article: libelle: "Croissant au beurre" | qte: INT: 3 | prix_unitaire: RL: 1.40],
            [Article: libelle: "Pain au chocolat" | qte: INT: 1 | prix_unitaire: RL: 1.50]
          },
          taux_tva: RL{5.5, 20.0},
          total_ttc: RL: 8.40
        ]
    """,
    "4_ovhBareMetalCluster": """
        // Production cluster topology hosted at OVHcloud Gravelines (gra11)
        #@nginxHealth [HealthCheck: path: "/nginx_status" | interval_sec: INT: 10 | retries: DGT: 3]
        #@publicPorts INT{80, 443}
        #@sysadmins   WD{amartin, sbenali, kdupont}

        [ClusterInfra:
          datacenter: WD: gra11,
          responsables: #@sysadmins,
          mise_en_service: DT: 20260914,
          noeuds: {
            [Serveur: hostname: "front-01.gra11.sysetele.fr" | ipv4: "51.91.142.18" | ports: #@publicPorts | sonde: #@nginxHealth],
            [Serveur: hostname: "front-02.gra11.sysetele.fr" | ipv4: "51.91.142.19" | ports: #@publicPorts | sonde: #@nginxHealth]
          },
          sauvegarde: @[BackupJob: cible: "s3://sysetele-pg-wal-eu" | chiffre: BLN: true]
        ]
    """,
    "5_postgresConnectionProfile": """
        # ERP PostgreSQL connection & pooling settings
        [PostgresConfig:
          application: STR: "sysetele-facturation",
          message_accueil: STR: "Connexion base \\"Facturation\\"\\nAcces restreint\\t[OK]",
          port: INT: 5432,
          timeout_sec: RL: 4.5,
          [Pool:
            hote: "pg-primary.lan.sysetele.com" |
            min_conn: INT: 4 |
            max_conn: INT: 25 |
            ssl_requis: BLN: true
          ],
          origines_autorisees: {
            "https://erp.sysetele.com",
            "https://compta.sysetele.com"
          }
        ]
    """,
    "6_weatherStationLoRa": """
        // Outdoor LoRaWAN weather station reading (Plateau de Saclay)
        [ReleveMeteo:
          station_id: STR: "LORA-SACLAY-04",
          firmware: WD: v1_8_3,
          releve_utc: TST: 2026-11-28T20:00:00Z,
          temperatures_c: RL{6.2, 5.9, 5.4, 5.1, 4.8},
          alertes: {
            @[Alerte: code: WD: GEL_PROCHE | niveau: DGT: 1 | acquittee: BLN: false],
            @[Alerte: code: WD: BATTERIE_OK | niveau: DGT: 0 | acquittee: BLN: true]
          }
        ]
    """,
    "7_minimalAndEdgeForms": """
        // Minimal valid forms: empty containers and trailing delimiters
        [CasLimites:
          objet_vide: [],
          section_vide: [Observations:],
          liste_vide: {},
          liste_entiers_vide: INT{},
          jours_feries_2026: DT{20260101, 20260501, 20260714, 20261225,},
          options_actives: [Options: mode_nuit: true | export_auto: false |]
        ]
    """,
    "8_hardenedKubernetesDeployment": """
        # Hardened Kubernetes 1.37 workload with reusable security profiles
        #@restrictedSecurityContext [SecurityContext:
          run_as_non_root: BLN: true |
          run_as_user: INT: 65532 |
          run_as_group: INT: 65532 |
          read_only_root_fs: BLN: true |
          allow_privilege_escalation: BLN: false |
          seccomp_type: WD: RuntimeDefault |
          drop_capabilities: WD{ALL}
        ]

        #@strictProbes [ProbeSet:
          liveness_path: "/livez" |
          readiness_path: "/readyz" |
          initial_delay_sec: INT: 5 |
          period_sec: INT: 10 |
          failure_threshold: DGT: 3
        ]

        [KubernetesDeployment:
          api_version: "apps/v1",
          cluster_target: WD: prod-eu-west-1,
          k8s_version: STR: "1.37.3",
          namespace: WD: payments-core,
          workload: STR: "sepa-clearing-worker",
          replicas: INT: 4,
          automount_service_account_token: BLN: false,
          image: [ContainerImage:
            registry: "registry.sysetele.internal/finops" |
            repository: "sepa-clearing-worker" |
            tag: "v2.14.0" |
            digest: "sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08" |
            cosign_verified: BLN: true
          ],
          security_context: #@restrictedSecurityContext,
          probes: #@strictProbes,
          resources: [ResourceQuota:
            cpu_request_m: INT: 250 |
            cpu_limit_m: INT: 1000 |
            memory_request_mi: INT: 512 |
            memory_limit_mi: INT: 1024
          ]
        ]
    """,
    "9_ciliumZeroTrustNetworkPolicy": """
        // Cilium 1.20 eBPF Layer-3/Layer-7 zero-trust network policy
        #@tlsPorts INT{443, 8443}

        [CiliumNetworkPolicy:
          api_version: "cilium.io/v2",
          cilium_version: STR: "1.20.5",
          name: WD: isolate-ledger-api,
          namespace: WD: payments-core,
          endpoint_selector: [MatchLabels: app: ledger-api | tier: backend],
          ingress_rules: {
            [IngressRule:
              from_namespace: WD: api-gateway |
              from_service_account: WD: envoy-gateway-sa |
              ports: #@tlsPorts |
              protocol: WD: TCP |
              l7_http_methods: WD{GET, POST} |
              l7_allowed_paths: {"/v2/ledger/entries", "/v2/ledger/reconcile"}
            ]
          },
          egress_rules: {
            [EgressRule:
              to_fqdn: "pg-ledger.eu-west-1.rds.amazonaws.com" |
              port: INT: 5432 |
              protocol: WD: TCP |
              tls_enforcement: BLN: true
            ],
            [EgressRule:
              to_kube_dns: BLN: true |
              port: INT: 53 |
              protocol: WD: UDP
            ]
          }
        ]
    """,
    "10_kyvernoCelAdmissionAndSupplyChain": """
        # Kyverno 1.20 CEL ValidatingPolicy & Sigstore image attestation gate
        [KyvernoValidatingPolicy:
          api_version: "policies.kyverno.io/v1",
          kyverno_version: STR: "1.20.0",
          policy_name: WD: require-signed-distroless-images,
          validation_action: WD: Deny,
          audit_logged: BLN: true,
          excluded_namespaces: WD{kube-system, cilium-system, kyverno},
          attestation_rule: [SigstoreVerifier:
            issuer: "https://token.actions.githubusercontent.com" |
            subject_regex: "^https://github\\\\.com/adypappi/.+\\\\.github/workflows/release\\\\.yml@refs/tags/v.+$" |
            rekor_url: "https://rekor.sigstore.dev" |
            require_sbom_cyclonedx: BLN: true |
            max_critical_cves: DGT: 0 |
            max_high_cves: DGT: 0
          ],
          cel_expressions: {
            "object.spec.template.spec.containers.all(c, c.image.contains('@sha256:'))",
            "object.spec.template.spec.securityContext.runAsNonRoot == true",
            "!object.spec.template.spec.hostNetwork && !object.spec.template.spec.hostPID"
          }
        ]
    """,
    "11_iacOpenTofuClusterBlueprint": """
        // Declarative IaC cluster blueprint (OpenTofu / Crossplane reconciliation state)
        #@encryptedKmsVolume [BlockDevice:
          volume_type: WD: gp3 |
          size_gb: INT: 120 |
          iops: INT: 6000 |
          encrypted: BLN: true |
          kms_key_alias: "alias/prod-eks-ebs-cmk"
        ]

        [IacEnvironmentStack:
          stack_id: STR: "tf-prod-eu-west-1-core",
          provisioner: WD: opentofu,
          state_backend: "s3://sysetele-tfstate-lock/prod/k8s.tfstate",
          last_applied_at: TST: 2026-11-28T18:45:00Z,
          compliance_frameworks: WD{ISO-27001, PCI-DSS-4, SOC2-TYPE2},
          control_plane: [ManagedK8s:
            kubernetes_version: STR: "1.37.3" |
            endpoint_public_access: BLN: false |
            endpoint_private_access: BLN: true |
            secrets_envelope_kms: BLN: true |
            enabled_audit_logs: WD{api, audit, authenticator, scheduler}
          ],
          node_pools: {
            [NodePool:
              name: WD: system-critical |
              instance_types: WD{m7g_large, m7g_xlarge} |
              min_nodes: INT: 3 |
              max_nodes: INT: 6 |
              os_image: WD: bottlerocket |
              cgroup_version: DGT: 2 |
              root_disk: #@encryptedKmsVolume
            ],
            [NodePool:
              name: WD: workloads-spot |
              instance_types: WD{c7g_2xlarge, c7g_4xlarge} |
              min_nodes: INT: 2 |
              max_nodes: INT: 24 |
              os_image: WD: bottlerocket |
              cgroup_version: DGT: 2 |
              root_disk: #@encryptedKmsVolume
            ]
          },
          drift_check: @[DriftReport:
            drifted_resources: DGT: 0 |
            plan_sha256: "3a7bd3e2360a3d29eea436fcfb7e44c735d117c42d1c1835420b6b9942dd4f1b" |
            approved_by: WD: secops-bot
          ]
        ]
    """,
    "12_cisBenchmarkScanReport": """
        # Automated Trivy / Kubescape DevSecOps CI gate report
        [SecurityScanReport:
          pipeline_run_id: STR: "gha-994812047",
          commit_sha: "e4d909c290d0fb1ca068ffaddf22cbd0",
          scanned_at: TST: 2026-11-28T21:10:00Z,
          cis_benchmark_version: STR: "1.10",
          compliance_score_pct: RL: 98.4,
          gate_passed: BLN: true,
          severity_counts: INT{0, 0, 2, 11},
          suppressed_findings: {
            @[ExceptionTicket:
              cve_id: "CVE-2026-41092" |
              package: "libssl3" |
              reason: "Not reachable in static distroless binary" |
              expires_on: DT: 20261215 |
              approver: WD: adjiguiba
            ]
          }
        ]
    """,
    "13_nullAndOptionalFields": """
        # Optional / nullable fields using NUL (v1.1.0)
        [ServiceEndpoint:
          name: WD: billing-api |
          proxy: NUL: null |
          backup_url: null |
          literal_null_text: "null" |
          nullable_ports: NUL{null, null}
        ]
    """,
}


def runExamples() -> None:
    """Execute built-in CISSE usage examples and security invariant checks."""
    import json

    for title, payload in cisseExamples.items():
        print(f"=== {title} ===")
        parsed = loads(payload)
        print(json.dumps(parsed, indent=2, ensure_ascii=False))

    # Security invariant verification (ISO-25010)
    securityTests: Tuple[Tuple[str, str, SecurityPolicy], ...] = (
        ("Duplicate key rejection", "[Utilisateur: role: lecteur, role: admin]", SecurityPolicy()),
        ("Cyclic reference detection", "#@a [Noeud: suivant: #@b] #@b [Noeud: suivant: #@a]", SecurityPolicy(allowForwardRefs=True)),
        ("Max depth limit", "[[[[valeur: 1]]]]", SecurityPolicy(maxDepth=2)),
        ("Invalid Gregorian date", "[Evenement: jour: DT: 20260230]", SecurityPolicy()),
        ("Illegal string escape", '[Message: texte: "echappement\\xinvalide"]', SecurityPolicy()),
    )

    print("=== Security Invariant Checks ===")
    for label, badPayload, customPolicy in securityTests:
        try:
            loads(badPayload, policy=customPolicy)
            raise AssertionError(f"Expected failure for {label}")
        except CisseError as err:
            print(f"[BLOCKED] {label}: {err}")


if __name__ == "__main__":
    runExamples()