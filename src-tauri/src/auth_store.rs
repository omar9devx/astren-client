//! Native account management for Astren Client v1.1 (Tauri v2).
//!
//! Implements strict Minecraft username validation, standard RFC 4122 UUID v3
//! offline player UUIDs (`MD5("OfflinePlayer:<name>")`) in pure panic-free Rust,
//! and account CRUD backed by `ConfigState`.

use crate::config_store::{ConfigState, sanitize_account_value};
use serde_json::{Value, json};
use std::time::{SystemTime, UNIX_EPOCH};

pub fn validate_english_username(username: &str) -> Result<String, String> {
    let trimmed = username.trim();
    if trimmed.len() < 3 || trimmed.len() > 16 {
        return Err("Username must be between 3 and 16 English characters.".into());
    }
    if !trimmed
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || b == b'_')
    {
        return Err("Username may only contain English letters (A-Z), digits (0-9), and '_'.".into());
    }
    Ok(trimmed.to_string())
}

/// Pure-Rust RFC 1321 MD5 digest (used exclusively for standard Minecraft OfflinePlayer UUID v3).
fn md5_digest(input: &[u8]) -> [u8; 16] {
    const S: [u32; 64] = [
        7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
        5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
        4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
        6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21,
    ];
    const K: [u32; 64] = [
        0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee, 0xf57c0faf, 0x4787c62a, 0xa8304613, 0xfd469501,
        0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be, 0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821,
        0xf61e2562, 0xc040b340, 0x265e5a51, 0xe9b6c7aa, 0xd62f105d, 0x02441453, 0xd8a1e681, 0xe7d3fbc8,
        0x21e1cde6, 0xc33707d6, 0xf4d50d87, 0x455a14ed, 0xa9e3e905, 0xfcefa3f8, 0x676f02d9, 0x8d2a4c8a,
        0xfffa3942, 0x8771f681, 0x6d9d6122, 0xfde5380c, 0xa4beea44, 0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70,
        0x289b7ec6, 0xeaa127fa, 0xd4ef3085, 0x04881d05, 0xd9d4d039, 0xe6db99e5, 0x1fa27cf8, 0xc4ac5665,
        0xf4292244, 0x432aff97, 0xab9423a7, 0xfc93a039, 0x655b59c3, 0x8f0ccc92, 0xffeff47d, 0x85845dd1,
        0x6fa87e4f, 0xfe2ce6e0, 0xa3014314, 0x4e0811a1, 0xf7537e82, 0xbd3af235, 0x2ad7d2bb, 0xeb86d391,
    ];

    let mut msg = input.to_vec();
    let bit_len = (input.len() as u64).wrapping_mul(8);
    msg.push(0x80);
    while (msg.len() % 64) != 56 {
        msg.push(0x00);
    }
    msg.extend_from_slice(&bit_len.to_le_bytes());

    let mut a0: u32 = 0x67452301;
    let mut b0: u32 = 0xefcdab89;
    let mut c0: u32 = 0x98badcfe;
    let mut d0: u32 = 0x10325476;

    for chunk in msg.chunks_exact(64) {
        let mut m = [0u32; 16];
        for (i, word) in m.iter_mut().enumerate() {
            let base = i * 4;
            *word = u32::from_le_bytes([
                chunk[base],
                chunk[base + 1],
                chunk[base + 2],
                chunk[base + 3],
            ]);
        }

        let (mut a, mut b, mut c, mut d) = (a0, b0, c0, d0);
        for i in 0..64 {
            let (f, g) = if i < 16 {
                ((b & c) | ((!b) & d), i)
            } else if i < 32 {
                ((d & b) | ((!d) & c), (5 * i + 1) % 16)
            } else if i < 48 {
                (b ^ c ^ d, (3 * i + 5) % 16)
            } else {
                (c ^ (b | (!d)), (7 * i) % 16)
            };
            let temp = d;
            d = c;
            c = b;
            let sum = a.wrapping_add(f).wrapping_add(K[i]).wrapping_add(m[g]);
            b = b.wrapping_add(sum.rotate_left(S[i]));
            a = temp;
        }

        a0 = a0.wrapping_add(a);
        b0 = b0.wrapping_add(b);
        c0 = c0.wrapping_add(c);
        d0 = d0.wrapping_add(d);
    }

    let mut out = [0u8; 16];
    out[0..4].copy_from_slice(&a0.to_le_bytes());
    out[4..8].copy_from_slice(&b0.to_le_bytes());
    out[8..12].copy_from_slice(&c0.to_le_bytes());
    out[12..16].copy_from_slice(&d0.to_le_bytes());
    out
}

pub fn offline_uuid(username: &str) -> String {
    let mut raw = md5_digest(format!("OfflinePlayer:{username}").as_bytes());
    raw[6] = (raw[6] & 0x0f) | 0x30; // Version 3
    raw[8] = (raw[8] & 0x3f) | 0x80; // RFC 4122 variant
    format!(
        "{:02x}{:02x}{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}{:02x}{:02x}{:02x}{:02x}",
        raw[0], raw[1], raw[2], raw[3],
        raw[4], raw[5],
        raw[6], raw[7],
        raw[8], raw[9],
        raw[10], raw[11], raw[12], raw[13], raw[14], raw[15]
    )
}

pub fn add_cracked_account_impl(store: &ConfigState, username: &str) -> Result<Value, String> {
    let clean = validate_english_username(username)?;
    let uuid = offline_uuid(&clean);
    let now_sec = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);

    let created = store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let accounts = root
            .entry("accounts")
            .or_insert_with(|| Value::Array(Vec::new()));
        let Some(list) = accounts.as_array_mut() else {
            return Err("Invalid accounts list in config.".into());
        };

        if let Some(existing) = list.iter().find(|acc| {
            acc.get("type").and_then(Value::as_str) == Some("cracked")
                && acc
                    .get("username")
                    .and_then(Value::as_str)
                    .is_some_and(|u| u.eq_ignore_ascii_case(&clean))
        }) {
            let existing_clone = existing.clone();
            if let Some(id) = existing_clone.get("id").and_then(Value::as_str) {
                root.insert("active_account_id".into(), Value::String(id.to_string()));
                root.insert("account_mode".into(), Value::String("cracked".into()));
            }
            return Ok(existing_clone);
        }

        let acc_id = format!("cracked-{}", uuid.chars().take(8).collect::<String>());
        let record = json!({
            "id": acc_id,
            "type": "cracked",
            "username": clean,
            "uuid": uuid,
            "created_at": now_sec,
            "access_token": "0"
        });
        list.push(record.clone());
        root.insert("active_account_id".into(), Value::String(acc_id));
        root.insert("account_mode".into(), Value::String("cracked".into()));
        Ok(record)
    })?;

    Ok(sanitize_account_value(&created))
}

pub fn set_active_account_impl(store: &ConfigState, account_id: &str) -> Result<Value, String> {
    let target = account_id.trim();
    if target.is_empty() {
        return Err("Account ID cannot be empty.".into());
    }
    let found = store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let selected = root
            .get("accounts")
            .and_then(Value::as_array)
            .and_then(|list| {
                list.iter()
                    .find(|acc| acc.get("id").and_then(Value::as_str) == Some(target))
                    .cloned()
            })
            .ok_or_else(|| format!("Account '{target}' not found."))?;
        let mode = selected
            .get("type")
            .and_then(Value::as_str)
            .unwrap_or("cracked")
            .to_string();
        root.insert("active_account_id".into(), Value::String(target.to_string()));
        root.insert("account_mode".into(), Value::String(mode));
        Ok(selected)
    })?;
    Ok(sanitize_account_value(&found))
}

pub fn remove_account_impl(store: &ConfigState, account_id: &str) -> Result<Vec<Value>, String> {
    let target = account_id.trim();
    let remaining = store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let accounts = root
            .entry("accounts")
            .or_insert_with(|| Value::Array(Vec::new()));
        let Some(list) = accounts.as_array_mut() else {
            return Err("Invalid accounts list in config.".into());
        };
        list.retain(|acc| acc.get("id").and_then(Value::as_str) != Some(target));
        let next_active = list
            .first()
            .and_then(|acc| acc.get("id").and_then(Value::as_str))
            .map(ToString::to_string);
        let cloned = list.clone();

        let was_active = root
            .get("active_account_id")
            .and_then(Value::as_str)
            == Some(target);
        if was_active {
            root.insert(
                "active_account_id".into(),
                next_active.map(Value::String).unwrap_or(Value::Null),
            );
        }
        Ok(cloned)
    })?;
    Ok(remaining.iter().map(sanitize_account_value).collect())
}

#[tauri::command]
pub fn list_accounts(state: tauri::State<'_, ConfigState>) -> Result<Vec<Value>, String> {
    let snap = state.snapshot()?;
    let list = snap
        .get("accounts")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    Ok(list.iter().map(sanitize_account_value).collect())
}

#[tauri::command]
pub fn add_cracked_account(
    state: tauri::State<'_, ConfigState>,
    username: String,
) -> Result<Value, String> {
    add_cracked_account_impl(&state, &username)
}

#[tauri::command]
pub fn set_active_account(
    state: tauri::State<'_, ConfigState>,
    account_id: String,
) -> Result<Value, String> {
    set_active_account_impl(&state, &account_id)
}

#[tauri::command]
pub fn remove_account(
    state: tauri::State<'_, ConfigState>,
    account_id: String,
) -> Result<Vec<Value>, String> {
    remove_account_impl(&state, &account_id)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::path::PathBuf;

    fn temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        std::env::temp_dir().join(format!("astren_auth_{tag}_{nanos}"))
    }

    #[test]
    fn offline_uuid_matches_minecraft_standard() {
        // Known Minecraft OfflinePlayer:Steve UUID v3
        assert_eq!(offline_uuid("Steve"), "5627dd98-e6be-3c21-b8a8-e92344183641");
    }

    #[test]
    fn username_validation_rejects_bad_inputs() {
        assert!(validate_english_username("Omar_99").is_ok());
        assert!(validate_english_username("ab").is_err());
        assert!(validate_english_username("bad name").is_err());
        assert!(validate_english_username("عمر").is_err());
    }

    #[test]
    fn cracked_account_crud_works_without_leaking_tokens() {
        let dir = temp_dir("crud");
        let store = ConfigState::load_at(dir.clone());
        let acc = add_cracked_account_impl(&store, "AstrenPlayer").ok();
        assert!(acc.is_some());
        let acc = acc.unwrap_or(Value::Null);
        assert!(acc.get("access_token").is_none());
        let id = acc.get("id").and_then(Value::as_str).unwrap_or("").to_string();
        assert!(set_active_account_impl(&store, &id).is_ok());
        let left = remove_account_impl(&store, &id).unwrap_or_default();
        assert!(left.is_empty());
        let _ = fs::remove_dir_all(dir);
    }
}
