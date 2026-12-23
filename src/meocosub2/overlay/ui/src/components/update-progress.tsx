import type { JSX } from "react";
import { t } from "../i18n";
import "./update-progress.css";

/** Stands where the update buttons were while the app downloads and installs. */
export function UpdateProgress({ percent }: { percent: number | null }): JSX.Element {
  const label = percent === 100 ? t("Installing…") : t("Downloading");
  return (
    <div className="update-progress">
      <span role="status">{label}</span>
      {percent !== null && percent < 100 && <span>{percent}%</span>}
      <progress aria-label={label} max={100} value={percent ?? 0} />
    </div>
  );
}
