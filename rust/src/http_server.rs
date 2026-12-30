//! Zero-dependency HTTP/1.1 OpenAPI v3 server for CISSE format management.

use std::collections::BTreeMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::time::Duration;

use crate::error::CisseError;
use crate::model::JsonValue;
use crate::serializer::FormatOptions;
use crate::service::CisseManagementApi;

const MAX_HEADER_BYTES: usize = 16 * 1024;
const MAX_HEADER_LINES: usize = 128;

/// Minimal HTTP response payload produced by `dispatch_request`.
pub struct HttpResponse {
    pub status: u16,
    pub content_type: &'static str,
    pub body: Vec<u8>,
}

impl HttpResponse {
    /// Build a JSON HTTP response.
    pub fn json(status: u16, value: &JsonValue) -> Self {
        Self {
            status,
            content_type: "application/json; charset=utf-8",
            body: value.to_json_string().into_bytes(),
        }
    }

    /// Build a plain-text or YAML HTTP response.
    pub fn text(status: u16, content_type: &'static str, body: impl Into<Vec<u8>>) -> Self {
        Self {
            status,
            content_type,
            body: body.into(),
        }
    }

    /// Build a JSON error response with explicit HTTP status code and error kind.
    pub fn error_json(status: u16, kind: &str, message: impl Into<String>) -> Self {
        let mut map = BTreeMap::new();
        map.insert("error".to_string(), JsonValue::Str(message.into()));
        map.insert("kind".to_string(), JsonValue::Str(kind.to_string()));
        Self::json(status, &JsonValue::Object(map))
    }

    /// Convert a `CisseError` into an OpenAPI-compliant `ErrorResponse` JSON payload.
    pub fn from_error(err: &CisseError) -> Self {
        Self::error_json(err.http_status(), err.kind_name(), err.to_string())
    }
}

/// Route an HTTP method/path/body tuple to the `CisseManagementApi` service.
pub fn dispatch_request<S: CisseManagementApi>(
    service: &S,
    method: &str,
    path: &str,
    body: &[u8],
) -> HttpResponse {
    match (method, path) {
        ("GET", "/health") => HttpResponse::json(200, &service.health_json()),
        ("GET", "/openapi.yaml") => {
            HttpResponse::text(200, "application/yaml; charset=utf-8", service.openapi_yaml())
        }
        ("POST", "/v1/cisse/validate") => match service.validate_bytes(body) {
            Ok(report) => HttpResponse::json(200, &report.to_json()),
            Err(err) => HttpResponse::from_error(&err),
        },
        ("POST", "/v1/cisse/parse") => match service.parse_bytes_to_json(body) {
            Ok(nodes) => {
                let mut map = BTreeMap::new();
                map.insert("valid".to_string(), JsonValue::Bool(true));
                map.insert("nodes".to_string(), JsonValue::Array(nodes));
                HttpResponse::json(200, &JsonValue::Object(map))
            }
            Err(err) => HttpResponse::from_error(&err),
        },
        ("POST", "/v1/cisse/to-json") => match service.parse_bytes_to_json(body) {
            Ok(nodes) => HttpResponse::json(200, &JsonValue::Array(nodes)),
            Err(err) => HttpResponse::from_error(&err),
        },
        ("POST", "/v1/cisse/to-hocon") => match service.parse_bytes_to_hocon(body) {
            Ok(hocon) => HttpResponse::text(200, "application/hocon; charset=utf-8", hocon),
            Err(err) => HttpResponse::from_error(&err),
        },
        ("POST", "/v1/cisse/format") => {
            match service.format_bytes(body, FormatOptions::default()) {
                Ok(formatted) => HttpResponse::text(200, "text/plain; charset=utf-8", formatted),
                Err(err) => HttpResponse::from_error(&err),
            }
        }
        _ => HttpResponse::error_json(404, "BadRequest", format!("Route {method} {path} not found")),
    }
}

/// Bind a blocking TCP listener at `addr` and serve OpenAPI v3 endpoints.
pub fn serve<S: CisseManagementApi>(
    addr: &str,
    service: &S,
    max_body_bytes: usize,
) -> std::io::Result<()> {
    let listener = TcpListener::bind(addr)?;
    for stream in listener.incoming() {
        if let Ok(stream) = stream {
            let _ = handle_connection(stream, service, max_body_bytes);
        }
    }
    Ok(())
}

/// Process a single raw HTTP/1.1 request stream with strict header/body framing limits.
///
/// Enforces:
/// - Bounded header block (`MAX_HEADER_BYTES` = 16 KiB, `MAX_HEADER_LINES` = 128; HTTP 431).
/// - Explicit rejection of `Transfer-Encoding` (including `chunked`) with HTTP 501.
/// - Strict single valid `Content-Length` required on `POST` (HTTP 411 if missing, HTTP 400 if invalid/duplicate).
/// - Pre-allocation byte cap `Content-Length <= max_body_bytes` (HTTP 413) with bounded `.take()` read.
pub fn handle_http_stream<S: CisseManagementApi, R: Read, W: Write>(
    reader_src: R,
    mut writer: W,
    service: &S,
    max_body_bytes: usize,
) -> std::io::Result<()> {
    let mut reader = BufReader::new(reader_src);
    let mut request_line = String::new();
    let mut header_bytes: usize = 0;

    let first_len = reader.read_line(&mut request_line)?;
    if first_len == 0 {
        return Ok(());
    }
    header_bytes += first_len;

    let response = if header_bytes > MAX_HEADER_BYTES {
        HttpResponse::error_json(431, "BadRequest", "Request line exceeds header byte limit")
    } else {
        let mut parts = request_line.split_whitespace();
        let method = parts.next().unwrap_or("");
        let path = parts.next().unwrap_or("");

        let mut content_length: Option<usize> = None;
        let mut has_transfer_encoding = false;
        let mut bad_header_error: Option<HttpResponse> = None;
        let mut header_count: usize = 0;

        loop {
            let mut header = String::new();
            let n = reader.read_line(&mut header)?;
            if n == 0 {
                break;
            }
            header_bytes += n;
            header_count += 1;
            if header_bytes > MAX_HEADER_BYTES || header_count > MAX_HEADER_LINES {
                bad_header_error = Some(HttpResponse::error_json(
                    431,
                    "BadRequest",
                    "HTTP headers exceed maximum size or line limit",
                ));
                break;
            }
            let trimmed = header.trim();
            if trimmed.is_empty() {
                break;
            }
            let Some((name, val)) = trimmed.split_once(':') else {
                bad_header_error = Some(HttpResponse::error_json(
                    400,
                    "BadRequest",
                    "Malformed HTTP header line",
                ));
                break;
            };
            if name.eq_ignore_ascii_case("Transfer-Encoding") {
                has_transfer_encoding = true;
            } else if name.eq_ignore_ascii_case("Content-Length") {
                if content_length.is_some() {
                    bad_header_error = Some(HttpResponse::error_json(
                        400,
                        "BadRequest",
                        "Duplicate Content-Length header rejected",
                    ));
                    break;
                }
                match val.trim().parse::<usize>() {
                    Ok(len) => content_length = Some(len),
                    Err(_) => {
                        bad_header_error = Some(HttpResponse::error_json(
                            400,
                            "BadRequest",
                            "Invalid Content-Length header",
                        ));
                        break;
                    }
                }
            }
        }

        if let Some(err_resp) = bad_header_error {
            err_resp
        } else if has_transfer_encoding {
            HttpResponse::error_json(
                501,
                "BadRequest",
                "Transfer-Encoding (e.g. chunked) is not supported; send explicit Content-Length",
            )
        } else if method == "POST" && content_length.is_none() {
            HttpResponse::error_json(
                411,
                "BadRequest",
                "POST requests require an explicit Content-Length header",
            )
        } else {
            let expected_len = content_length.unwrap_or(0);
            if expected_len > max_body_bytes {
                HttpResponse::from_error(&CisseError::PayloadTooLarge {
                    message: format!(
                        "Content-Length {expected_len} exceeds max_bytes ({max_body_bytes})"
                    ),
                })
            } else {
                let mut body = Vec::with_capacity(expected_len);
                if expected_len > 0 {
                    reader
                        .take(expected_len as u64)
                        .read_to_end(&mut body)?;
                }
                if body.len() != expected_len {
                    HttpResponse::error_json(
                        400,
                        "BadRequest",
                        format!(
                            "Incomplete HTTP body: expected {expected_len} bytes, received {}",
                            body.len()
                        ),
                    )
                } else {
                    dispatch_request(service, method, path, &body)
                }
            }
        }
    };

    let status_text = match response.status {
        200 => "OK",
        400 => "Bad Request",
        404 => "Not Found",
        411 => "Length Required",
        413 => "Payload Too Large",
        431 => "Request Header Fields Too Large",
        501 => "Not Implemented",
        _ => "Error",
    };

    let head = format!(
        "HTTP/1.1 {} {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nConnection: close\r\nX-Content-Type-Options: nosniff\r\n\r\n",
        response.status,
        status_text,
        response.content_type,
        response.body.len()
    );
    writer.write_all(head.as_bytes())?;
    writer.write_all(&response.body)?;
    writer.flush()
}

/// Read one HTTP/1.1 request with timeouts and bounded framing, then write the response.
fn handle_connection<S: CisseManagementApi>(
    stream: TcpStream,
    service: &S,
    max_body_bytes: usize,
) -> std::io::Result<()> {
    let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
    let reader_stream = stream.try_clone()?;
    handle_http_stream(reader_stream, stream, service, max_body_bytes)
}
