import { type JSX, useEffect, useState } from "react";
import { t } from "../i18n";

export function WorkPoster({
  url,
  mediaType,
}: {
  url: string | null;
  mediaType: "movie" | "series";
}): JSX.Element {
  const [failed, setFailed] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new address gets its own attempt
  useEffect(() => setFailed(false), [url]);
  const shown = url && !failed ? url : null;
  return (
    <div className={`work-poster ${shown ? "has-image" : ""}`} aria-hidden>
      {shown ? (
        <img src={shown} alt="" loading="lazy" decoding="async" onError={() => setFailed(true)} />
      ) : (
        <span>{mediaType === "movie" ? t("MOV") : t("TV")}</span>
      )}
    </div>
  );
}
