import { localizeMessage, t } from "../i18n";

export function engineInstallProgress(message: string): string {
  const model = /^Model: (\d{1,3})%(?: \(ETA: ([1-9]\d{0,4})s\))?$/.exec(message);
  if (model) {
    const percent = model[1];
    const seconds = Number(model[2]);
    if (seconds >= 3600) {
      return t("Downloading model: {percent}% · About {hours} hr left", {
        percent,
        hours: Math.ceil(seconds / 3600),
      });
    }
    if (seconds >= 60) {
      return t("Downloading model: {percent}% · About {minutes} min left", {
        percent,
        minutes: Math.ceil(seconds / 60),
      });
    }
    if (seconds > 0) {
      return t("Downloading model: {percent}% · About {seconds} sec left", { percent, seconds });
    }
    return t("Downloading model: {percent}%", { percent });
  }
  const runtime = /^Runtime: (\d{1,3})%$/.exec(message);
  if (runtime) return t("Downloading engine: {percent}%", { percent: runtime[1] });
  if (message.startsWith("Downloading Tencent HY-MT")) return t("Downloading model…");
  if (message === "Model download waiting for data.") return t("Waiting for download data…");
  if (message === "Model download reconnecting.") return t("Reconnecting…");
  if (message === "Verifying the HY-MT model...") return t("Verifying the model…");
  return localizeMessage(message);
}
