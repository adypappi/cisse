use std::collections::BTreeMap;

use cisse_rs::http_server::{dispatch_request, handle_http_stream};
use cisse_rs::service::CisseManagementService;
use cisse_rs::{loads, loads_bytes, CisseError, JsonValue, SecurityPolicy};

/// Minimal RFC 8259 JSON parser using only `std` so conformance tests execute
/// `../conformance_vectors.json` directly without duplicating test cases in Rust.
struct MiniJsonParser<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> MiniJsonParser<'a> {
    fn new(src: &'a str) -> Self {
        Self {
            bytes: src.as_bytes(),
            pos: 0,
        }
    }

    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() && matches!(self.bytes[self.pos], b' ' | b'\t' | b'\r' | b'\n') {
            self.pos += 1;
        }
    }

    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn parse_all(mut self) -> Result<JsonValue, String> {
        let v = self.parse_value()?;
        self.skip_ws();
        if self.pos != self.bytes.len() {
            return Err(format!("trailing bytes at offset {}", self.pos));
        }
        Ok(v)
    }

    fn parse_value(&mut self) -> Result<JsonValue, String> {
        self.skip_ws();
        match self.peek() {
            Some(b'{') => self.parse_object(),
            Some(b'[') => self.parse_array(),
            Some(b'"') => self.parse_string().map(JsonValue::Str),
            Some(b't') => self.expect_lit(b"true", JsonValue::Bool(true)),
            Some(b'f') => self.expect_lit(b"false", JsonValue::Bool(false)),
            Some(b'n') => self.expect_lit(b"null", JsonValue::Null),
            Some(b'-' | b'0'..=b'9') => self.parse_number(),
            other => Err(format!("unexpected byte {other:?} at offset {}", self.pos)),
        }
    }

    fn expect_lit(&mut self, lit: &[u8], val: JsonValue) -> Result<JsonValue, String> {
        if self.bytes[self.pos..].starts_with(lit) {
            self.pos += lit.len();
            Ok(val)
        } else {
            Err(format!("expected literal at offset {}", self.pos))
        }
    }

    fn parse_object(&mut self) -> Result<JsonValue, String> {
        self.pos += 1; // '{'
        let mut map = BTreeMap::new();
        self.skip_ws();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Ok(JsonValue::Object(map));
        }
        loop {
            self.skip_ws();
            let key = self.parse_string()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return Err(format!("expected ':' at offset {}", self.pos));
            }
            self.pos += 1;
            let val = self.parse_value()?;
            map.insert(key, val);
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b'}') => {
                    self.pos += 1;
                    return Ok(JsonValue::Object(map));
                }
                other => return Err(format!("expected ',' or '}}' at offset {}, got {other:?}", self.pos)),
            }
        }
    }

    fn parse_array(&mut self) -> Result<JsonValue, String> {
        self.pos += 1; // '['
        let mut items = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Ok(JsonValue::Array(items));
        }
        loop {
            items.push(self.parse_value()?);
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b']') => {
                    self.pos += 1;
                    return Ok(JsonValue::Array(items));
                }
                other => return Err(format!("expected ',' or ']' at offset {}, got {other:?}", self.pos)),
            }
        }
    }

    fn parse_hex4(&mut self) -> Result<u16, String> {
        if self.pos + 4 > self.bytes.len() {
            return Err("truncated \\uXXXX escape".to_string());
        }
        let s = std::str::from_utf8(&self.bytes[self.pos..self.pos + 4])
            .map_err(|e| e.to_string())?;
        self.pos += 4;
        u16::from_str_radix(s, 16).map_err(|e| e.to_string())
    }

    fn parse_string(&mut self) -> Result<String, String> {
        if self.peek() != Some(b'"') {
            return Err(format!("expected '\"' at offset {}", self.pos));
        }
        self.pos += 1;
        let mut out = String::new();
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            if b == b'"' {
                self.pos += 1;
                return Ok(out);
            }
            if b == b'\\' {
                self.pos += 1;
                let esc = self.peek().ok_or_else(|| "unterminated escape".to_string())?;
                self.pos += 1;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'b' => out.push('\u{0008}'),
                    b'f' => out.push('\u{000C}'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        let code = self.parse_hex4()?;
                        if (0xD800..=0xDBFF).contains(&code) {
                            if self.bytes.get(self.pos..self.pos + 2) != Some(b"\\u") {
                                return Err("unpaired high surrogate in JSON".to_string());
                            }
                            self.pos += 2;
                            let lo = self.parse_hex4()?;
                            let cp = 0x10000 + (((code as u32 - 0xD800) << 10) | (lo as u32 - 0xDC00));
                            let ch = char::from_u32(cp).ok_or_else(|| "invalid surrogate pair".to_string())?;
                            out.push(ch);
                        } else {
                            let ch = char::from_u32(code as u32).ok_or_else(|| "invalid unicode scalar".to_string())?;
                            out.push(ch);
                        }
                    }
                    other => return Err(format!("unsupported JSON escape byte {other}")),
                }
            } else {
                let s = std::str::from_utf8(&self.bytes[self.pos..]).map_err(|e| e.to_string())?;
                let ch = s.chars().next().ok_or_else(|| "unexpected EOF".to_string())?;
                out.push(ch);
                self.pos += ch.len_utf8();
            }
        }
        Err("unterminated JSON string".to_string())
    }

    fn parse_number(&mut self) -> Result<JsonValue, String> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        let mut is_float = false;
        while let Some(b) = self.peek() {
            match b {
                b'0'..=b'9' => self.pos += 1,
                b'.' | b'e' | b'E' | b'+' | b'-' => {
                    is_float = true;
                    self.pos += 1;
                }
                _ => break,
            }
        }
        let raw = std::str::from_utf8(&self.bytes[start..self.pos]).map_err(|e| e.to_string())?;
        if is_float {
            raw.parse::<f64>().map(JsonValue::Real).map_err(|e| e.to_string())
        } else {
            raw.parse::<i64>().map(JsonValue::Int).map_err(|e| e.to_string())
        }
    }
}

fn parse_json(src: &str) -> Result<JsonValue, String> {
    MiniJsonParser::new(src).parse_all()
}

#[test]
fn parses_all_nine_types_and_inference() {
    let doc = r#"
    [Types:
      d: DGT: 7 |
      i: INT: -42 |
      r: RL: 3.14 |
      b: BLN: true |
      c: CHR: A |
      w: WD: prod_eu-1 |
      s: STR: "hello\nworld" |
      dt: DT: 20261227 |
      ts: TST: 2026-12-27T17:13:30+01:00 |
      n: NUL: null |
      inf_n: null |
      q_null: "null" |
      inf_b: false |
      inf_i: 9001 |
      inf_r: -0.25 |
      inf_dt: 20260101 |
      inf_ts: 2026-12-27T16:00:00Z |
      inf_str: unquoted_word
    ]
    "#;

    let res = loads(doc, SecurityPolicy::default()).expect("valid document");
    let JsonValue::Object(root) = &res[0] else {
        panic!("expected object");
    };
    let JsonValue::Object(fields) = root.get("Types").expect("Types key") else {
        panic!("expected Types object");
    };
    assert_eq!(fields.get("d"), Some(&JsonValue::Str("7".to_string())));
    assert_eq!(fields.get("i"), Some(&JsonValue::Int(-42)));
    assert_eq!(fields.get("b"), Some(&JsonValue::Bool(true)));
    assert_eq!(fields.get("n"), Some(&JsonValue::Null));
    assert_eq!(fields.get("inf_n"), Some(&JsonValue::Null));
    assert_eq!(
        fields.get("q_null"),
        Some(&JsonValue::Str("null".to_string()))
    );
    assert_eq!(
        fields.get("ts"),
        Some(&JsonValue::Str("2026-12-27T17:13:30+01:00".to_string()))
    );
    assert_eq!(fields.get("inf_b"), Some(&JsonValue::Bool(false)));
    assert_eq!(fields.get("inf_i"), Some(&JsonValue::Int(9001)));
    assert_eq!(
        fields.get("inf_ts"),
        Some(&JsonValue::Str("2026-12-27T16:00:00Z".to_string()))
    );
}

#[test]
fn blocks_billion_laughs_dag_amplification() {
    let payload = "\
        #@a [N: x: 1, y: 2, z: 3, w: 4]\n\
        #@b [N: a: #@a, b: #@a, c: #@a, d: #@a]\n\
        #@c [N: a: #@b, b: #@b, c: #@b, d: #@b]\n\
        [Root: data: #@c]";
    let policy = SecurityPolicy {
        max_expanded_nodes: 50,
        ..SecurityPolicy::default()
    };
    let err = loads(payload, policy).expect_err("must block DAG amplification");
    assert!(matches!(err, CisseError::Security { .. }));
}

#[test]
fn blocks_post_expansion_depth_limit() {
    let payload = "\
        #@a [A: [B: v: 1]]\n\
        #@b [C: sub: #@a]\n\
        [Root: top: #@b]";
    let policy = SecurityPolicy {
        max_depth: 4,
        ..SecurityPolicy::default()
    };
    let err = loads(payload, policy).expect_err("must block post-expansion depth");
    assert!(matches!(err, CisseError::Security { .. }));
}

#[test]
fn blocks_duplicate_keys_cycles_bad_dates_and_escapes() {
    assert!(matches!(
        loads("[U: role: a, role: b]", SecurityPolicy::default()),
        Err(CisseError::Security { .. })
    ));

    let forward_policy = SecurityPolicy {
        allow_forward_refs: true,
        ..SecurityPolicy::default()
    };
    assert!(matches!(
        loads("#@a [N: next: #@b] #@b [N: next: #@a]", forward_policy),
        Err(CisseError::Security { .. })
    ));

    assert!(matches!(
        loads("[E: d: DT: 20260230]", SecurityPolicy::default()),
        Err(CisseError::Type { .. })
    ));

    assert!(matches!(
        loads(r#"[M: s: "bad\xescape"]"#, SecurityPolicy::default()),
        Err(CisseError::Syntax { .. })
    ));

    assert!(matches!(
        loads(r#"[M: s: "\uD800"]"#, SecurityPolicy::default()),
        Err(CisseError::Syntax { .. })
    ));

    assert!(matches!(
        loads("[A: d: DGT: 12]", SecurityPolicy::default()),
        Err(CisseError::Type { .. })
    ));

    assert!(matches!(
        loads_bytes(b"[A: x: \xff\xfe]", SecurityPolicy::default()),
        Err(CisseError::Syntax { .. })
    ));

    assert!(matches!(
        loads("[A: n: NUL: nil]", SecurityPolicy::default()),
        Err(CisseError::Type { .. })
    ));
}

#[test]
fn matches_shared_conformance_vectors() {
    let manifest_dir = env!("CARGO_MANIFEST_DIR");
    let json_path = format!("{manifest_dir}/../conformance_vectors.json");
    let raw_json = std::fs::read_to_string(&json_path)
        .expect("conformance_vectors.json must exist at repository root");
    let parsed = parse_json(&raw_json).expect("conformance_vectors.json must be valid RFC 8259 JSON");

    let JsonValue::Object(root) = parsed else {
        panic!("conformance_vectors.json root must be a JSON object");
    };
    let Some(JsonValue::Str(version)) = root.get("version") else {
        panic!("conformance_vectors.json missing string 'version'");
    };
    assert_eq!(version, "1.1.0");

    let Some(JsonValue::Array(valid_cases)) = root.get("valid") else {
        panic!("conformance_vectors.json missing array 'valid'");
    };
    let Some(JsonValue::Array(invalid_cases)) = root.get("invalid") else {
        panic!("conformance_vectors.json missing array 'invalid'");
    };
    assert_eq!(valid_cases.len(), 15, "expected 15 valid conformance vectors");
    assert_eq!(invalid_cases.len(), 18, "expected 18 invalid conformance vectors");

    for entry in valid_cases {
        let JsonValue::Object(obj) = entry else {
            panic!("valid entry must be an object");
        };
        let Some(JsonValue::Str(name)) = obj.get("name") else {
            panic!("valid entry missing 'name'");
        };
        let Some(JsonValue::Str(cisse_src)) = obj.get("cisse") else {
            panic!("valid entry {name} missing 'cisse'");
        };
        let Some(JsonValue::Str(expected_json_str)) = obj.get("expected_json") else {
            panic!("valid entry {name} missing 'expected_json'");
        };

        let res = loads(cisse_src, SecurityPolicy::default())
            .unwrap_or_else(|e| panic!("valid vector {name} failed in Rust: {e}"));
        let actual_val = JsonValue::Array(res);
        let expected_val = parse_json(expected_json_str)
            .unwrap_or_else(|e| panic!("invalid expected_json in vector {name}: {e}"));

        // Verify both deep structural equivalence and canonical JSON serialization
        assert_eq!(
            actual_val, expected_val,
            "structural mismatch on shared vector {name}"
        );
        assert_eq!(
            actual_val.to_json_string(),
            *expected_json_str,
            "serialized JSON mismatch on shared vector {name}"
        );
    }

    for entry in invalid_cases {
        let JsonValue::Object(obj) = entry else {
            panic!("invalid entry must be an object");
        };
        let Some(JsonValue::Str(name)) = obj.get("name") else {
            panic!("invalid entry missing 'name'");
        };
        let Some(JsonValue::Str(bad_src)) = obj.get("cisse") else {
            panic!("invalid entry {name} missing 'cisse'");
        };
        assert!(
            loads(bad_src, SecurityPolicy::default()).is_err(),
            "expected Rust parser to reject invalid shared vector {name}"
        );
    }
}

#[test]
fn openapi_v3_service_endpoints_work() {
    let service = CisseManagementService::default();

    let health = dispatch_request(&service, "GET", "/health", b"");
    assert_eq!(health.status, 200);
    assert!(String::from_utf8_lossy(&health.body).contains("\"ok\""));

    let spec = dispatch_request(&service, "GET", "/openapi.yaml", b"");
    assert_eq!(spec.status, 200);
    assert!(String::from_utf8_lossy(&spec.body).starts_with("openapi: 3.0.3"));

    let payload = b"[Host: name: pstldev02 | port: INT: 8080]";
    let validate = dispatch_request(&service, "POST", "/v1/cisse/validate", payload);
    assert_eq!(validate.status, 200);
    assert!(String::from_utf8_lossy(&validate.body).contains("\"valid\":true"));

    let to_json = dispatch_request(&service, "POST", "/v1/cisse/to-json", payload);
    assert_eq!(to_json.status, 200);
    assert!(String::from_utf8_lossy(&to_json.body).contains("\"pstldev02\""));

    let to_hocon = dispatch_request(&service, "POST", "/v1/cisse/to-hocon", payload);
    assert_eq!(to_hocon.status, 200);
    let hocon_body = String::from_utf8_lossy(&to_hocon.body);
    assert!(hocon_body.contains("pstldev02"));
    assert!(hocon_body.contains("8080"));

    let fmt = dispatch_request(&service, "POST", "/v1/cisse/format", payload);
    assert_eq!(fmt.status, 200);
    let formatted = String::from_utf8_lossy(&fmt.body);
    assert!(formatted.contains("[Host:"));

    let bad = dispatch_request(&service, "POST", "/v1/cisse/validate", b"[Bad: x: 1, x: 2]");
    assert_eq!(bad.status, 400);
    assert!(String::from_utf8_lossy(&bad.body).contains("SecurityError"));
}

#[test]
fn http_framing_rejects_chunked_missing_or_oversized_content_length() {
    let service = CisseManagementService::default();

    // 1. Transfer-Encoding: chunked -> HTTP 501 Not Implemented
    let chunked_req = b"POST /v1/cisse/validate HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n5\r\n[A:1]\r\n0\r\n\r\n";
    let mut out = Vec::new();
    handle_http_stream(&chunked_req[..], &mut out, &service, 1024).expect("handle chunked");
    assert!(String::from_utf8_lossy(&out).starts_with("HTTP/1.1 501 Not Implemented"));

    // 2. POST without Content-Length -> HTTP 411 Length Required
    let no_len_req = b"POST /v1/cisse/validate HTTP/1.1\r\nHost: localhost\r\n\r\n[A: x: 1]";
    out.clear();
    handle_http_stream(&no_len_req[..], &mut out, &service, 1024).expect("handle missing len");
    assert!(String::from_utf8_lossy(&out).starts_with("HTTP/1.1 411 Length Required"));

    // 3. Duplicate Content-Length -> HTTP 400 Bad Request
    let dup_len_req = b"POST /v1/cisse/validate HTTP/1.1\r\nContent-Length: 9\r\nContent-Length: 9\r\n\r\n[A: x: 1]";
    out.clear();
    handle_http_stream(&dup_len_req[..], &mut out, &service, 1024).expect("handle dup len");
    assert!(String::from_utf8_lossy(&out).starts_with("HTTP/1.1 400 Bad Request"));

    // 4. Content-Length exceeding max_body_bytes -> HTTP 413 Payload Too Large
    let big_req = b"POST /v1/cisse/validate HTTP/1.1\r\nContent-Length: 2048\r\n\r\n";
    out.clear();
    handle_http_stream(&big_req[..], &mut out, &service, 1024).expect("handle oversized");
    assert!(String::from_utf8_lossy(&out).starts_with("HTTP/1.1 413 Payload Too Large"));

    // 5. Valid fixed-length POST -> HTTP 200 OK
    let ok_req = b"POST /v1/cisse/validate HTTP/1.1\r\nContent-Length: 9\r\n\r\n[A: x: 1]";
    out.clear();
    handle_http_stream(&ok_req[..], &mut out, &service, 1024).expect("handle valid");
    let ok_str = String::from_utf8_lossy(&out);
    assert!(ok_str.starts_with("HTTP/1.1 200 OK"));
    assert!(ok_str.contains("\"valid\":true"));
}
