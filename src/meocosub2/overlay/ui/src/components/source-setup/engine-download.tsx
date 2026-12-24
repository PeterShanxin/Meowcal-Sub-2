import type { JSX } from "react";
import { t } from "../../i18n";
import { engineInstallProgress } from "../../lib/engine-install-progress";
import { useStore } from "../../state/store";
import "./source-setup.css";

/** The on-screen translation was chosen, and it first has to arrive on this computer. */
export function EngineDownload(): JSX.Element {
  const percent = useStore((state) => state.engine?.installPercent ?? 0);
  const message = useStore((state) => state.engine?.message ?? "");
  return (
    <div className="engine-download">
      <h2>{engineInstallProgress(message)}</h2>
      <progress value={percent} max={100} aria-label={t("Download")} />
      <p>{t("About 1.1 GB, only this once. You can start as soon as it is here.")}</p>
    </div>
  );
}
