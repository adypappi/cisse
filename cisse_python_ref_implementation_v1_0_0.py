"""
CISSE v1.0.0 Reference Parser & Serializer with zero external dependencies strictly Python standard libraries, flat module design
Authors: Dr. Ing. Djiguiba infracloud@sysetele.com
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import math
import re
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Set, Tuple, Union


class CisseError(Exception):
    """Base exception for CISSE parsing, type, and security faults."""


class CisseSyntaxError(CisseError):
    def __init__(self, message: str, position: int) -> None:
        self.position = position
        super().__init__(f"{message} at offset {position}")


class CisseTypeError(CisseError):
    pass


class CisseSecurityError(CisseError):
    pass


@dataclass(frozen=True)
class SecurityPolicy:
    maxBytes: int = 10 * 1024 * 1024
    maxDepth: int = 64
    maxItems: int = 100_000
    maxStringBytes: int = 1 * 1024 * 1024
    maxExpandedNodes: int = 250_000
    allowDuplicateKeys: bool = False
    allowForwardRefs: bool = False


@dataclass(frozen=True)
class CisseScalar:
    valueType: str
    raw: str
    value: Any


@dataclass(frozen=True)
class CisseReference:
    targetId: str


@dataclass(frozen=True)
class CisseAnonymousRef:
    entity: CisseEntity


@dataclass(frozen=True)
class CisseArray:
    name: Optional[str]
    elementType: Optional[str]
    items: Tuple[CisseNode, ...]


@dataclass(frozen=True)
class CisseEntity:
    name: Optional[str]
    properties: Mapping[str, CisseNode]
    children: Tuple[CisseNode, ...]


CisseNode = Union[CisseScalar, CisseReference, CisseAnonymousRef, CisseArray, CisseEntity]


@dataclass(frozen=True)
class CisseDocument:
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
    if not dateRegex.match(raw):
        return None
    try:
        return date(int(raw[0:4]), int(raw[4:6]), int(raw[6:8]))
    except ValueError:
        return None


def parseTimestampValue(raw: str) -> Optional[datetime]:
    if not tstRegex.match(raw):
        return None
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def parseIntValue(raw: str) -> Optional[int]:
    if not intRegex.match(raw):
        return None
    val = int(raw)
    return val if int64Min <= val <= int64Max else None


def parseRealValue(raw: str, allowIntForm: bool = False) -> Optional[float]:
    matched = realRegex.match(raw) or (allowIntForm and intRegex.match(raw))
    if not matched:
        return None
    val = float(raw)
    return val if math.isfinite(val) else None


def parseBoolValue(raw: str) -> Optional[bool]:
    return {"true": True, "false": False}.get(raw)


# FIXED: Injected the missing typeValidators dictionary that was causing the SyntaxError
typeValidators: Mapping[str, Callable[[str], Optional[Any]]] = {
    "STR": lambda raw: raw,
    "INT": parseIntValue,
    "RL": lambda raw: parseRealValue(raw, allowIntForm=False),
    "BLN": parseBoolValue,
    "DT": parseDateValue,
    "TST": parseTimestampValue,
    "WD": lambda raw: raw if wordRegex.match(raw) else None,
    "DGT": lambda raw: raw if raw.isdigit() else None,
    "CHR": lambda raw: raw if len(raw) == 1 else None,
}

validTypeTags: FrozenSet[str] = frozenset(typeValidators.keys())

inferenceChain: Tuple[Tuple[str, Callable[[str], Optional[Any]]], ...] = (
    ("BLN", parseBoolValue),
    ("TST", parseTimestampValue),
    ("DT", parseDateValue),
    ("RL", lambda raw: parseRealValue(raw, allowIntForm=False)),
    ("INT", parseIntValue),
)


def resolveScalar(raw: str, explicitType: Optional[str], isQuoted: bool, position: int) -> CisseScalar:
    if explicitType is not None:
        validator = typeValidators.get(explicitType)
        if validator is None:
            raise CisseTypeError(f"Unsupported type '{explicitType}' at offset {position}")
        parsed = validator(raw)
        if parsed is None:
            raise CisseTypeError(f"Invalid {explicitType} value '{raw}' at offset {position}")
        return CisseScalar(explicitType, raw, parsed)

    if isQuoted:
        return CisseScalar("STR", raw, raw)

    for typeTag, parserFn in inferenceChain:
        parsed = parserFn(raw)
        if parsed is not None:
            return CisseScalar(typeTag, raw, parsed)

    if intRegex.match(raw):
        raise CisseTypeError(f"64-bit integer overflow '{raw}' at offset {position}")

    return CisseScalar("STR", raw, raw)


# ==============================================================================
# 2. STREAM SCANNER (Flat State & Single-Pass Helpers)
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


class CisseScanner:
    def __init__(self, source: str, policy: SecurityPolicy) -> None:
        rawBytes = source.encode("utf-8", errors="strict")
        if len(rawBytes) > policy.maxBytes:
            raise CisseSecurityError(f"Payload size {len(rawBytes)} exceeds maxBytes ({policy.maxBytes})")
        self.src = source
        self.length = len(source)
        self.pos = 0
        self.policy = policy

    def eof(self) -> bool:
        return self.pos >= self.length

    def peek(self, offset: int = 0) -> Optional[str]:
        idx = self.pos + offset
        return self.src[idx] if idx < self.length else None

    def startsWith(self, prefix: str) -> bool:
        return self.src.startswith(prefix, self.pos)

    def skipTrivia(self) -> None:
        while self.pos < self.length:
            ch = self.src[self.pos]
            if ch in (" ", "\t", "\n", "\r"):
                self.pos += 1
            elif (ch == "#" and self.peek(1) != "@") or (ch == "/" and self.peek(1) == "/"):
                while self.pos < self.length and self.src[self.pos] not in ("\n", "\r"):
                    self.pos += 1
            else:
                break

    def expect(self, expected: str) -> None:
        if self.peek() != expected:
            raise CisseSyntaxError(f"Expected '{expected}', found '{self.peek() or 'EOF'}'", self.pos)
        self.pos += 1

    def scanIdentifier(self) -> str:
        self.skipTrivia()
        start = self.pos
        first = self.peek()
        if first is None or not idHeadRegex.match(first):
            raise CisseSyntaxError("Expected valid identifier", self.pos)
        self.pos += 1
        while self.pos < self.length and idCharRegex.match(self.src[self.pos]):
            self.pos += 1
        return self.src[start:self.pos]

    def scanString(self) -> Tuple[str, bool]:
        self.skipTrivia()
        return (self.scanQuotedString(), True) if self.peek() == '"' else (self.scanUnquotedString(), False)

    def decodeEscape(self) -> str:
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
        if byteCount > self.policy.maxStringBytes:
            raise CisseSecurityError(f"String exceeds maxStringBytes ({self.policy.maxStringBytes})")

    def scanQuotedString(self) -> str:
        startOffset = self.pos
        self.expect('"')
        chars: List[str] = []
        byteCount = 0

        while not self.eof():
            ch = self.src[self.pos]
            self.pos += 1
            if ch == '"':
                return "".join(chars)
            if ord(ch) <= 0x1F or ord(ch) == 0x7F:
                raise CisseSyntaxError(f"Unescaped control character 0x{ord(ch):02x}", self.pos - 1)
            decoded = self.decodeEscape() if ch == "\\" else ch
            byteCount += len(decoded.encode("utf-8"))
            self.assertStringBudget(byteCount)
            chars.append(decoded)

        raise CisseSyntaxError("Unterminated quoted string", startOffset)

    def scanUnquotedString(self) -> str:
        start = self.pos
        while not self.eof():
            ch = self.src[self.pos]
            if ch in structuralDelims or (ch == "/" and self.peek(1) == "/"):
                break
            if ord(ch) <= 0x1F or ord(ch) == 0x7F:
                raise CisseSyntaxError(f"Control character 0x{ord(ch):02x} in token", self.pos)
            self.pos += 1

        if self.pos == start:
            raise CisseSyntaxError(f"Unexpected token '{self.peek() or 'EOF'}'", self.pos)

        token = self.src[start:self.pos]
        self.assertStringBudget(len(token.encode("utf-8")))
        return token


# ==============================================================================
# 3. RECURSIVE-DESCENT PARSER (Unified Delimiter & Lookahead Helpers)
# ==============================================================================

class ParseContext:
    def __init__(self, scanner: CisseScanner, policy: SecurityPolicy) -> None:
        self.scanner = scanner
        self.policy = policy
        self.definitions: Dict[str, Union[CisseEntity, CisseArray]] = {}
        self.itemCount = 0

    def enterDepth(self, depth: int) -> None:
        if depth > self.policy.maxDepth:
            raise CisseSecurityError(
                f"Nesting depth {depth} exceeds maxDepth ({self.policy.maxDepth}) at offset {self.scanner.pos}"
            )

    def countItem(self) -> None:
        self.itemCount += 1
        if self.itemCount > self.policy.maxItems:
            raise CisseSecurityError(
                f"Cumulative items exceeded maxItems ({self.policy.maxItems}) at offset {self.scanner.pos}"
            )


def lookaheadTypeFollowedBy(scanner: CisseScanner, delimiter: str, consume: bool) -> Optional[str]:
    save = scanner.pos
    scanner.skipTrivia()
    for tag in validTypeTags:
        if scanner.startsWith(tag):
            after = scanner.pos + len(tag)
            while after < scanner.length and scanner.src[after] in (" ", "\t", "\n", "\r"):
                after += 1
            if after < scanner.length and scanner.src[after] == delimiter:
                scanner.pos = (after + 1 if delimiter == ":" else after) if consume else save
                return tag
    scanner.pos = save
    return None


def tryScanHeaderId(scanner: CisseScanner) -> Optional[str]:
    save = scanner.pos
    try:
        ident = scanner.scanIdentifier()
        scanner.skipTrivia()
        if scanner.peek() == ":":
            scanner.pos += 1
            return ident
    except CisseSyntaxError:
        pass
    scanner.pos = save
    return None


def readDelimitedEntries(
    scanner: CisseScanner,
    closingChar: str,
    contextName: str,
    parseItemFn: Callable[[], None],
) -> None:
    first = True
    while True:
        scanner.skipTrivia()
        if scanner.peek() == closingChar:
            scanner.pos += 1
            return
        if not first:
            sep = scanner.peek()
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
    ctx.enterDepth(depth)
    scanner = ctx.scanner
    scanner.expect("[")
    scanner.skipTrivia()

    entityName = parseEntityHeader(scanner)
    props: Dict[str, CisseNode] = {}
    children: List[CisseNode] = []

    def parseEntry() -> None:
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
    ctx.enterDepth(depth)
    scanner = ctx.scanner
    elemType = lookaheadTypeFollowedBy(scanner, "{", consume=True)
    scanner.expect("{")
    scanner.skipTrivia()

    arrayName = tryScanHeaderId(scanner)
    items: List[CisseNode] = []

    def parseElement() -> None:
        ctx.countItem()
        itemType = elemType or lookaheadTypeFollowedBy(scanner, ":", consume=True)
        items.append(parseValue(ctx, depth + 1, itemType))

    readDelimitedEntries(scanner, "}", "array", parseElement)
    return CisseArray(name=arrayName, elementType=elemType, items=tuple(items))


def parseContainerOrRef(ctx: ParseContext, depth: int) -> Optional[CisseNode]:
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
    visiting: Set[str] = set()
    resolvedDefs: Dict[str, Union[CisseEntity, CisseArray]] = {}
    expandedCount = 0

    def resolveRefTarget(targetId: str) -> Union[CisseEntity, CisseArray]:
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


def projectEntity(entity: CisseEntity) -> Any:
    out: Dict[str, Any] = {k: projectNode(v) for k, v in entity.properties.items()}
    unnamed: List[Any] = []

    for child in entity.children:
        if isinstance(child, CisseEntity) and child.name:
            body = projectNode(child)[child.name]
            existing = out.get(child.name)
            out[child.name] = (
                [*existing, body] if isinstance(existing, list)
                else [existing, body] if existing is not None
                else body
            )
        else:
            unnamed.append(projectNode(child))

    if unnamed:
        out["_children"] = unnamed
    return {entity.name: out} if entity.name else out


def projectNode(node: CisseNode) -> Any:
    if isinstance(node, CisseScalar):
        return node.raw if isinstance(node.value, (date, datetime)) else node.value
    if isinstance(node, CisseReference):
        return f"#@{node.targetId}"
    if isinstance(node, CisseAnonymousRef):
        return projectNode(node.entity)
    if isinstance(node, CisseArray):
        items = [projectNode(i) for i in node.items]
        return {node.name: items} if node.name else items
    if isinstance(node, CisseEntity):
        return projectEntity(node)
    raise TypeError(f"Unsupported AST node: {type(node)}")


def parseDocument(
    source: str,
    policy: Optional[SecurityPolicy] = None,
    resolveRefs: bool = True,
) -> CisseDocument:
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
    doc = parseDocument(source, policy=policy, resolveRefs=True)
    return [projectNode(node) for node in doc.nodes]


# ==============================================================================
# 5. USAGE EXAMOPLES DEVOPSSEC / IAC / KUBERNETES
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
            subject_regex: "^https://github\\.com/adypappi/.+\\.github/workflows/release\\.yml@refs/tags/v.+$" |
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
}


def runExamples() -> None:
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