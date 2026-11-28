use windows::{
    core::{w, PCWSTR},
    Win32::UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL},
};

fn provider_url(provider: &str) -> Option<&'static str> {
    match provider {
        "opensubtitles" => Some("https://www.opensubtitles.com/en/consumers"),
        "subdl" => Some("https://subdl.com/panel/api"),
        "assrt" => Some("https://secure.assrt.net/usercp.php"),
        "tmdb" => Some("https://www.themoviedb.org/settings/api"),
        _ => None,
    }
}

#[tauri::command]
pub(crate) fn open_subtitle_provider_help(
    window: tauri::WebviewWindow,
    provider: String,
) -> Result<(), &'static str> {
    if window.label() != "main" {
        return Err("Only the studio window can open provider help.");
    }
    let url = provider_url(&provider).ok_or("Unknown subtitle provider.")?;
    let url: Vec<u16> = url.encode_utf16().chain([0]).collect();
    // Only the fixed destinations above may open outside the studio WebView.
    let result = unsafe {
        ShellExecuteW(
            None,
            w!("open"),
            PCWSTR(url.as_ptr()),
            PCWSTR::null(),
            PCWSTR::null(),
            SW_SHOWNORMAL,
        )
    };
    if result.0 as isize <= 32 {
        return Err("Could not open the browser.");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn provider_help_rejects_raw_urls_and_unknown_ids() {
        assert!(super::provider_url("https://subdl.com/panel/api").is_none());
        assert!(super::provider_url("unknown").is_none());
        for provider in ["opensubtitles", "subdl", "assrt", "tmdb"] {
            assert!(super::provider_url(provider).is_some());
        }
    }
}
