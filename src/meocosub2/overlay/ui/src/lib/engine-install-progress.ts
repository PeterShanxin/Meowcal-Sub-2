import { getLocale, localizeMessage, t } from "../i18n";

export function downloadSize(bytes: number): string {
  return new Intl.NumberFormat(getLocale(), {
    style: "unit",
    unit: "megabyte",
    maximumFractionDigits: 1,
  }).format(bytes / 1_000_000);
}

function transferred(asset: string, part: string, percent: string, bytes: string): string {
  switch (asset) {
    case "Matching runtime":
      return t("Downloading matching runtime: {percent}%", { percent });
    case "Subtitle matching model":
      return t("Downloading matching model: {percent}%", { percent });
    case "Recognition pack":
      return t("Downloading recognizer pack: {percent}%", { percent });
    case "Runtime":
      return t("Downloading engine: {percent}%", { percent });
    case "Model":
      return bytes
        ? t("Downloading model: {size} ({percent}%)", {
            size: downloadSize(Number(bytes)),
            percent,
          })
        : t("Downloading model: {percent}%", { percent });
    default:
      return part
        ? t("Downloading acceleration part {part}: {percent}%", { part, percent })
        : t("Downloading acceleration: {percent}%", { percent });
  }
}

export function engineInstallProgress(message: string): string {
  const download =
    /^(Model|Runtime|Acceleration|Recognition pack|Matching runtime|Subtitle matching model)(?: (\d+\/\d+))?: (\d{1,3})%(?: \(ETA: ([1-9]\d{0,4})s\))?(?: \[bytes:(\d+)\])?$/.exec(
      message,
    );
  if (download) {
    const [, asset, part, percent, seconds, bytes] = download;
    const progress = transferred(asset, part, percent, bytes);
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
  const interruption =
    /^(?:Model|Runtime|Acceleration|Recognition pack|Matching runtime|Subtitle matching model) download (waiting for data|reconnecting|trying another source)\.$/.exec(
      message,
    );
  if (interruption) {
    return {
      "waiting for data": t("Waiting for download data…"),
      reconnecting: t("Reconnecting…"),
      "trying another source": t("Trying a backup download source…"),
    }[interruption[1] as "waiting for data" | "reconnecting" | "trying another source"];
  }
  const trial = /^Automatic trial: (\d+)\/(\d+)$/.exec(message);
  if (trial)
    return t("Testing translation performance · trial {current} of {total}", {
      current: trial[1],
      total: trial[2],
    });
  if (message === "Automatic: starting") return t("Starting the selected translation engine…");
  // Core switched this session to the CPU and is starting that engine.
  if (message === "inferenceCpuLocked") return t("Starting the translation engine…");
  if (message.startsWith("Downloading Tencent HY-MT")) return t("Downloading model…");
  if (message === "Verifying the HY-MT model...") return t("Verifying the model…");
  return localizeMessage(message);
}
