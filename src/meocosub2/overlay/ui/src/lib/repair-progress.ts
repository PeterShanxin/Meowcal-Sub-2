import { t } from "../i18n";
import { engineInstallProgress } from "./engine-install-progress";

export function repairProgress(message: string): { label: string; percent?: number } {
  const stages: Record<string, string> = {
    "Repair: runtime": t("Verifying translation engine files…"),
    "Repair: model": t("Verifying the translation model…"),
    "Repair: restore": t("Restoring translation files…"),
    "Repair: acceleration": t("Verifying translation acceleration…"),
    "Repair: restoreAcceleration": t("Restoring translation acceleration…"),
    "Automatic: starting": t("Starting the selected translation engine…"),
    "Repair: start": t("Starting the translation engine…"),
    "Repair: sample": t("Testing a sample translation…"),
    "Repair: restart": t("Restarting the translation engine…"),
  };
  if (Object.hasOwn(stages, message)) return { label: stages[message] };
  const model = /^Repair: model (\d{1,3})%$/.exec(message);
  if (model && Number(model[1]) <= 100)
    return {
      label: t("Verifying the translation model · {percent}%", { percent: model[1] }),
      percent: Number(model[1]),
    };
  const trial = /^Automatic trial: (\d+)\/(\d+)$/.exec(message);
  if (trial)
    return {
      label: t("Testing translation performance · trial {current} of {total}", {
        current: trial[1],
        total: trial[2],
      }),
    };
  const files = /^Matching files: (\d+)\/(\d+)$/.exec(message);
  if (files && Number(files[2]) > 0 && Number(files[1]) <= Number(files[2]))
    return {
      label: t("Verifying subtitle matching · {checked}/{total} files", {
        checked: files[1],
        total: files[2],
      }),
      percent: (100 * Number(files[1])) / Number(files[2]),
    };
  const transfer =
    /^(?:Runtime|Model|Acceleration(?: \d+\/\d+)?|Matching runtime|Subtitle matching model): (\d{1,3})%(?: \(ETA: \d+s\))?$/.exec(
      message,
    );
  const label = engineInstallProgress(message);
  return transfer && Number(transfer[1]) <= 100
    ? { label, percent: Number(transfer[1]) }
    : { label };
}
