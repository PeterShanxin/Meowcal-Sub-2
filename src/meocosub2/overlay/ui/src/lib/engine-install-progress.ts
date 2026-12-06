import { localizeMessage, t } from "../i18n";

export function engineInstallProgress(message: string): string {
  const download =
    /^(Model|Acceleration|Matching runtime|Subtitle matching model)(?: (\d+\/\d+))?: (\d{1,3})%(?: \(ETA: ([1-9]\d{0,4})s\))?$/.exec(
      message,
    );
  if (download) {
    const [, asset, part, percent, seconds] = download;
    const progress =
      asset === "Matching runtime"
        ? t("Downloading matching runtime: {percent}%", { percent })
        : asset === "Subtitle matching model"
          ? t("Downloading matching model: {percent}%", { percent })
          : asset === "Model"
            ? t("Downloading model: {percent}%", { percent })
            : part
              ? t("Downloading acceleration part {part}: {percent}%", { part, percent })
              : t("Downloading acceleration: {percent}%", { percent });
    const remaining = Number(seconds);
    if (remaining >= 3600) {
      return `${progress} · ${t("About {hours} hr left", { hours: Math.ceil(remaining / 3600) })}`;
    }
    if (remaining >= 60) {
      return `${progress} · ${t("About {minutes} min left", { minutes: Math.ceil(remaining / 60) })}`;
    }
    if (remaining > 0) {
      return `${progress} · ${t("About {seconds} sec left", { seconds: remaining })}`;
    }
    return progress;
  }
  const runtime = /^Runtime: (\d{1,3})%$/.exec(message);
  if (runtime) return t("Downloading engine: {percent}%", { percent: runtime[1] });
  if (message.startsWith("Downloading Tencent HY-MT")) return t("Downloading model…");
  if (
    message === "Model download waiting for data." ||
    message === "Acceleration download waiting for data."
  )
    return t("Waiting for download data…");
  if (
    message === "Model download reconnecting." ||
    message === "Acceleration download reconnecting."
  )
    return t("Reconnecting…");
  if (message === "Verifying the HY-MT model...") return t("Verifying the model…");
  return localizeMessage(message);
}
