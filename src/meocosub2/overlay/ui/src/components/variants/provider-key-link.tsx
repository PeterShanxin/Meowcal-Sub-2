import type { JSX } from "react";
import { useState } from "react";
import { isTauri, tauri } from "../../hooks/use-tauri";
import { t } from "../../i18n";

const providers = {
  opensubtitles: { name: "OpenSubtitles", url: "https://www.opensubtitles.com/en/consumers" },
  subdl: { name: "SubDL", url: "https://subdl.com/panel/api" },
  assrt: { name: "ASSRT", url: "https://secure.assrt.net/usercp.php" },
  tmdb: { name: "TMDb", url: "https://www.themoviedb.org/settings/api" },
} as const;

export function ProviderKeyLink({ provider }: { provider: keyof typeof providers }): JSX.Element {
  const [failed, setFailed] = useState(false);
  const { name, url } = providers[provider];
  return (
    <>
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={
          provider === "assrt"
            ? t("Get token from {provider}", { provider: name })
            : t("Get API key from {provider}", { provider: name })
        }
        onClick={(event) => {
          if (!isTauri()) return;
          event.preventDefault();
          setFailed(false);
          void tauri.openSubtitleProviderHelp(provider).catch(() => setFailed(true));
        }}
        style={{
          display: "inline-block",
          marginTop: 6,
          color: "var(--accent-hex)",
          fontSize: 12,
          textUnderlineOffset: 2,
        }}
      >
        {provider === "assrt" ? t("Get token") : t("Get API key")} <span aria-hidden>↗</span>
      </a>
      {failed && (
        <div role="status" style={{ color: "var(--danger-text)", marginTop: 4, fontSize: 11 }}>
          {t("Could not open the browser. You can copy the link and open it manually.")}
        </div>
      )}
    </>
  );
}
