//! Table-driven CISSE type validation and deterministic inference.

use crate::error::{CisseError, CisseResult};
use crate::model::{CisseScalar, CisseType, ScalarValue};

/// Validation interface for a primitive CISSE scalar type.
pub trait TypeValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue>;
}

struct StrValidator;
impl TypeValidator for StrValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        Some(ScalarValue::Text(raw.to_string()))
    }
}

struct IntValidator;
impl TypeValidator for IntValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        if !is_valid_int_syntax(raw) {
            return None;
        }
        raw.parse::<i64>().ok().map(ScalarValue::Int)
    }
}

struct RealValidator;
impl TypeValidator for RealValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        if !is_valid_real_syntax(raw) {
            return None;
        }
        let val = raw.parse::<f64>().ok()?;
        val.is_finite().then_some(ScalarValue::Real(val))
    }
}

struct BoolValidator;
impl TypeValidator for BoolValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        match raw {
            "true" => Some(ScalarValue::Bool(true)),
            "false" => Some(ScalarValue::Bool(false)),
            _ => None,
        }
    }
}

struct DigitValidator;
impl TypeValidator for DigitValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        let b = raw.as_bytes();
        if b.len() == 1 && b[0].is_ascii_digit() {
            Some(ScalarValue::Text(raw.to_string()))
        } else {
            None
        }
    }
}

struct CharValidator;
impl TypeValidator for CharValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        (raw.chars().count() == 1).then(|| ScalarValue::Text(raw.to_string()))
    }
}

struct WordValidator;
impl TypeValidator for WordValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        (!raw.is_empty()
            && raw
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-'))
        .then(|| ScalarValue::Text(raw.to_string()))
    }
}

struct DateValidator;
impl TypeValidator for DateValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        is_valid_gregorian_date(raw).then(|| ScalarValue::Text(raw.to_string()))
    }
}

struct TimestampValidator;
impl TypeValidator for TimestampValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        is_valid_iso8601_timestamp(raw).then(|| ScalarValue::Text(raw.to_string()))
    }
}

struct NullValidator;
impl TypeValidator for NullValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue> {
        (raw == "null").then_some(ScalarValue::Null)
    }
}

/// Return the static validator implementation for a given `CisseType`.
pub fn validator_for(ty: CisseType) -> &'static dyn TypeValidator {
    match ty {
        CisseType::Str => &StrValidator,
        CisseType::Int => &IntValidator,
        CisseType::Rl => &RealValidator,
        CisseType::Bln => &BoolValidator,
        CisseType::Nul => &NullValidator,
        CisseType::Dgt => &DigitValidator,
        CisseType::Chr => &CharValidator,
        CisseType::Wd => &WordValidator,
        CisseType::Dt => &DateValidator,
        CisseType::Tst => &TimestampValidator,
    }
}

/// Resolve a scanned scalar token using an explicit tag or the specificity-first `Infer(w)` cascade.
pub fn resolve_scalar(
    raw: String,
    explicit_type: Option<CisseType>,
    is_quoted: bool,
    offset: usize,
) -> CisseResult<CisseScalar> {
    if let Some(ty) = explicit_type {
        let value = validator_for(ty).validate(&raw).ok_or_else(|| {
            CisseError::type_err(format!("Invalid {} value '{raw}'", ty.tag()), offset)
        })?;
        return Ok(CisseScalar {
            value_type: ty,
            raw,
            value,
        });
    }

    if is_quoted {
        return Ok(CisseScalar {
            value_type: CisseType::Str,
            value: ScalarValue::Text(raw.clone()),
            raw,
        });
    }

    const INFERENCE_CHAIN: [CisseType; 6] = [
        CisseType::Bln,
        CisseType::Nul,
        CisseType::Tst,
        CisseType::Dt,
        CisseType::Rl,
        CisseType::Int,
    ];

    for ty in INFERENCE_CHAIN {
        if let Some(value) = validator_for(ty).validate(&raw) {
            return Ok(CisseScalar {
                value_type: ty,
                raw,
                value,
            });
        }
    }

    if is_valid_int_syntax(&raw) {
        return Err(CisseError::type_err(
            format!("64-bit integer overflow '{raw}'"),
            offset,
        ));
    }

    Ok(CisseScalar {
        value_type: CisseType::Str,
        value: ScalarValue::Text(raw.clone()),
        raw,
    })
}

/// Return `true` if `s` is a valid CISSE identifier (`[a-zA-Z_$][a-zA-Z0-9_$]*`).
pub fn is_valid_id(s: &str) -> bool {
    let mut bytes = s.bytes();
    let Some(first) = bytes.next() else {
        return false;
    };
    let head_ok = first.is_ascii_alphabetic() || first == b'_' || first == b'$';
    head_ok && bytes.all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'$')
}

/// Return `true` if `s` is a valid unquoted `WD` word token (`[a-zA-Z0-9_-]+`).
pub fn is_word_token(s: &str) -> bool {
    !s.is_empty()
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

pub fn is_valid_int_syntax(s: &str) -> bool {
    let rest = s.strip_prefix('-').unwrap_or(s);
    !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit())
}

fn is_valid_real_syntax(s: &str) -> bool {
    let rest = s.strip_prefix('-').unwrap_or(s);
    let Some((int_part, frac_part)) = rest.split_once('.') else {
        return false;
    };
    !int_part.is_empty()
        && !frac_part.is_empty()
        && int_part.bytes().all(|b| b.is_ascii_digit())
        && frac_part.bytes().all(|b| b.is_ascii_digit())
}

/// Validate a Gregorian calendar date in `YYYYMMDD` format (including leap years).
pub fn is_valid_gregorian_date(s: &str) -> bool {
    let b = s.as_bytes();
    if b.len() != 8 || !b.iter().all(|c| c.is_ascii_digit()) {
        return false;
    }
    let year: u32 = s[0..4].parse().unwrap_or(0);
    let month: u32 = s[4..6].parse().unwrap_or(0);
    let day: u32 = s[6..8].parse().unwrap_or(0);
    if year == 0 || !(1..=12).contains(&month) || day == 0 {
        return false;
    }
    let is_leap = (year % 4 == 0 && year % 100 != 0) || (year % 400 == 0);
    let max_day = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => if is_leap { 29 } else { 28 },
        _ => return false,
    };
    day <= max_day
}

/// Validate an ISO-8601 date-time string with explicit `Z` or `±HH:MM` offset.
pub fn is_valid_iso8601_timestamp(s: &str) -> bool {
    let b = s.as_bytes();
    // Minimum: YYYY-MM-DDTHH:MMZ (17 bytes)
    if b.len() < 17 {
        return false;
    }
    if b[4] != b'-' || b[7] != b'-' || b[10] != b'T' || b[13] != b':' {
        return false;
    }
    let date_digits = [&b[0..4], &b[5..7], &b[8..10]];
    if !date_digits.iter().all(|sl| sl.iter().all(u8::is_ascii_digit)) {
        return false;
    }
    let compact_date = format!("{}{}{}", &s[0..4], &s[5..7], &s[8..10]);
    if !is_valid_gregorian_date(&compact_date) {
        return false;
    }
    let hour: u32 = s[11..13].parse().unwrap_or(99);
    let min: u32 = s[14..16].parse().unwrap_or(99);
    if hour > 23 || min > 59 {
        return false;
    }

    let mut idx = 16;
    if idx < b.len() && b[idx] == b':' {
        if idx + 3 > b.len() || !b[idx + 1..idx + 3].iter().all(u8::is_ascii_digit) {
            return false;
        }
        let sec: u32 = s[idx + 1..idx + 3].parse().unwrap_or(99);
        if sec > 59 {
            return false;
        }
        idx += 3;
    }

    if idx == b.len() {
        return false;
    }
    if b[idx] == b'Z' {
        return idx + 1 == b.len();
    }
    if (b[idx] == b'+' || b[idx] == b'-') && idx + 6 == b.len() && b[idx + 3] == b':' {
        let oh: u32 = s[idx + 1..idx + 3].parse().unwrap_or(99);
        let om: u32 = s[idx + 4..idx + 6].parse().unwrap_or(99);
        return b[idx + 1..idx + 3].iter().all(u8::is_ascii_digit)
            && b[idx + 4..idx + 6].iter().all(u8::is_ascii_digit)
            && oh <= 23
            && om <= 59;
    }
    false
}
