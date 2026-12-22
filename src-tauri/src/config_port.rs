pub(crate) fn config_path() -> std::path::PathBuf {
    let appdata = std::env::var_os("APPDATA").unwrap_or_else(|| ".".into());
    std::path::PathBuf::from(appdata).join("meowcal-sub-2/config.toml")
}

/// The settings text the backend will load. It uses its backup when the file is
/// damaged or locked, so the shell reads the same port and language from there.
pub(crate) fn stored_settings() -> Option<String> {
    let path = config_path();
    match std::fs::read(&path) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => None,
        read => read
            .ok()
            .and_then(settings_text)
            .or_else(|| settings_text(std::fs::read(path.with_file_name("config.bak.toml")).ok()?)),
    }
}

fn settings_text(bytes: Vec<u8>) -> Option<String> {
    let text = String::from_utf8(bytes).ok()?;
    let table: toml::Table = toml::from_str(&text).ok()?;
    (!table.is_empty()).then_some(text)
}

pub(crate) fn configured_port() -> u16 {
    stored_settings()
        .and_then(|raw| parse_overlay_port(&raw))
        .unwrap_or(if cfg!(feature = "microsoft-store") {
            8766
        } else {
            8765
        })
}

pub(crate) fn parse_overlay_port(raw: &str) -> Option<u16> {
    let value: toml::Value = toml::from_str(raw).ok()?;
    value
        .get("overlay")
        .and_then(|overlay| overlay.get("port"))
        .and_then(|port| port.as_integer())
        .and_then(|port| u16::try_from(port).ok())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn damaged_or_empty_settings_give_way_to_the_backup() {
        let text = "[overlay]\nport = 18765\n";
        assert_eq!(settings_text(text.into()).as_deref(), Some(text));
        for damaged in [&b""[..], b" \n", b"[overlay\nport", &[0; 64], &[0xff, 0xfe]] {
            assert_eq!(settings_text(damaged.to_vec()), None);
        }
    }

    #[test]
    fn overlay_port_reads_a_complete_config_document() {
        assert_eq!(parse_overlay_port("[overlay]\nport = 18765\n"), Some(18765));
        assert_eq!(parse_overlay_port("[overlay]\nport = 70000\n"), None);
        assert_eq!(parse_overlay_port("[overlay\nport = 18765\n"), None);
    }
}
