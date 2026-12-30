//! CLI & local host OpenAPI v3.0.3 server for CISSE format management.

use std::env;
use std::fs;
use std::hint::black_box;
use std::io::{self, Read};
use std::time::Instant;

use cisse_rs::http_server::{dispatch_request, serve};
use cisse_rs::service::{CisseManagementApi, CisseManagementService};
use cisse_rs::{loads, loads_bytes, JsonValue, SecurityPolicy};

/// Entry point supporting `--openapi`, `--parse-json`, `--bench <path> [trials] [warmup]`, `--serve <addr>`, or a local host demonstration run.
fn main() {
    let args: Vec<String> = env::args().collect();
    let policy = SecurityPolicy::default();
    let service = CisseManagementService::new(policy.clone());

    if args.iter().any(|a| a == "--openapi") {
        println!("{}", service.openapi_yaml());
        return;
    }

    if args.iter().any(|a| a == "--parse-json") {
        let mut buf = Vec::new();
        if let Err(err) = io::stdin().read_to_end(&mut buf) {
            eprintln!("stdin read error: {err}");
            std::process::exit(1);
        }
        match loads_bytes(&buf, policy) {
            Ok(vals) => {
                println!("{}", JsonValue::Array(vals).to_json_string());
            }
            Err(err) => {
                eprintln!("{err}");
                std::process::exit(2);
            }
        }
        return;
    }

    if let Some(pos) = args.iter().position(|a| a == "--bench") {
        let Some(path) = args.get(pos + 1) else {
            eprintln!("Usage: cisse-api --bench <file> [trials] [warmup]");
            std::process::exit(1);
        };
        let trials: usize = args.get(pos + 2).and_then(|s| s.parse().ok()).unwrap_or(21);
        let warmup: usize = args.get(pos + 3).and_then(|s| s.parse().ok()).unwrap_or(4);
        let src = fs::read_to_string(path).unwrap_or_else(|e| {
            eprintln!("Failed to read {path}: {e}");
            std::process::exit(1);
        });
        let mut count = 0usize;
        for _ in 0..warmup {
            let res = loads(black_box(&src), policy.clone()).unwrap_or_else(|e| {
                eprintln!("Parse error on {path}: {e}");
                std::process::exit(1);
            });
            count = res.len();
        }
        let mut raw_samples_ms: Vec<f64> = Vec::with_capacity(trials);
        for _ in 0..trials {
            let t0 = Instant::now();
            let res = loads(black_box(&src), policy.clone()).expect("validated in warmup");
            black_box(res);
            raw_samples_ms.push(t0.elapsed().as_secs_f64() * 1000.0);
        }
        let mut sorted = raw_samples_ms.clone();
        sorted.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let pct = |p: f64| -> f64 {
            if sorted.len() == 1 {
                return sorted[0];
            }
            let pos = p * ((sorted.len() - 1) as f64);
            let lo = pos.floor() as usize;
            let hi = pos.ceil() as usize;
            let frac = pos - (lo as f64);
            sorted[lo] * (1.0 - frac) + sorted[hi] * frac
        };
        let min_ms = sorted[0];
        let p25_ms = pct(0.25);
        let median_ms = pct(0.50);
        let p75_ms = pct(0.75);
        let p95_ms = pct(0.95);
        let max_ms = *sorted.last().unwrap();
        let iqr_ms = p75_ms - p25_ms;
        let mean_ms = sorted.iter().sum::<f64>() / (sorted.len() as f64);
        let variance = if sorted.len() > 1 {
            sorted.iter().map(|x| (x - mean_ms) * (x - mean_ms)).sum::<f64>()
                / ((sorted.len() - 1) as f64)
        } else {
            0.0
        };
        let stdev_ms = variance.sqrt();
        let samples_json: String = raw_samples_ms
            .iter()
            .map(|v| format!("{v:.4}"))
            .collect::<Vec<_>>()
            .join(",");
        println!(
            "{{\"median_ms\":{median_ms:.4},\"iqr_ms\":{iqr_ms:.4},\"p25_ms\":{p25_ms:.4},\"p75_ms\":{p75_ms:.4},\"p95_ms\":{p95_ms:.4},\"min_ms\":{min_ms:.4},\"max_ms\":{max_ms:.4},\"mean_ms\":{mean_ms:.4},\"stdev_ms\":{stdev_ms:.4},\"trials\":{trials},\"warmup\":{warmup},\"top_nodes\":{count},\"samples_ms\":[{samples_json}]}}"
        );
        return;
    }

    if let Some(pos) = args.iter().position(|a| a == "--serve") {
        let addr = args
            .get(pos + 1)
            .map(String::as_str)
            .unwrap_or("127.0.0.1:8080");
        eprintln!("CISSE OpenAPI v3 server listening on http://{addr}");
        if let Err(err) = serve(addr, &service, policy.max_bytes) {
            eprintln!("Server error: {err}");
            std::process::exit(1);
        }
        return;
    }

    let sample = r#"
        // Local host service profile in CISSE v1.0.0
        #@health [HealthCheck: path: "/health" | interval_sec: INT: 10 | retries: DGT: 3]

        [LocalHostService:
          host: WD: localhost |
          port: INT: 8080 |
          tls_enabled: BLN: false |
          updated_at: TST: 2026-12-27T17:13:30+01:00 |
          endpoints: {"/health", "/openapi.yaml", "/v1/cisse/parse"} |
          health: #@health
        ]
    "#;

    let parse_resp = dispatch_request(&service, "POST", "/v1/cisse/parse", sample.as_bytes());
    println!("POST /v1/cisse/parse -> HTTP {}", parse_resp.status);
    println!("{}", String::from_utf8_lossy(&parse_resp.body));

    let fmt_resp = dispatch_request(&service, "POST", "/v1/cisse/format", sample.as_bytes());
    println!("\nPOST /v1/cisse/format -> HTTP {}", fmt_resp.status);
    println!("{}", String::from_utf8_lossy(&fmt_resp.body));

    let hocon_resp = dispatch_request(&service, "POST", "/v1/cisse/to-hocon", sample.as_bytes());
    println!("\nPOST /v1/cisse/to-hocon -> HTTP {}", hocon_resp.status);
    println!("{}", String::from_utf8_lossy(&hocon_resp.body));
}
