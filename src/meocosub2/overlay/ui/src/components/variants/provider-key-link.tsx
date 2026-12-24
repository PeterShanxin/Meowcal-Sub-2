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
        onClick={(event) => {
          if (!isTauri()) return;
          event.preventDefault();
          setFailed(false);
          void tauri.openSubtitleProviderHelp(provider).catch(() => setFailed(true));
        }}
        style={{ color: "var(--accent-hex)", fontSize: 13, textUnderlineOffset: 2 }}
      >
        {t("Open the key page at {provider}", { provider: name })} <span aria-hidden>↗</span>
      </a>
      {failed && (
        <div role="status" style={{ color: "var(--danger-text)", marginTop: 4, fontSize: 11 }}>
          {t("Could not open the browser. You can copy the link and open it manually.")}
        </div>
      )}
    </>
  );
}
