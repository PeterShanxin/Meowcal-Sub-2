import type { JSX } from "react";
import { t } from "../../i18n";

/** The original error, in the site's own words. It never carries a key. */
export function FailureDetail({ detail }: { detail: string }): JSX.Element | null {
  if (!detail) return null;
  return (
    <details className="failure-detail">
      <summary>{t("Technical details")}</summary>
      <code>{detail}</code>
    </details>
  );
}
