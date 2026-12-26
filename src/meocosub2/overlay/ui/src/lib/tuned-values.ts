import type { BackendConfig } from "./types";

/** Technical values without a control. A viewer can have changed them in an
 * earlier version or in the configuration file. */
const tunedValues = (config: BackendConfig) => ({
  intervalMs: config.capture.intervalMs,
  matching: config.matching,
  timeoutS: config.translation.timeoutS,
  orgFallback: config.subtitleSources.opensubtitles.enableOrgFallback,
});

export function hasTunedValues(config: BackendConfig, defaults: BackendConfig): boolean {
  return JSON.stringify(tunedValues(config)) !== JSON.stringify(tunedValues(defaults));
}

export function withoutTunedValues(config: BackendConfig, defaults: BackendConfig): BackendConfig {
  const { intervalMs, matching, timeoutS, orgFallback } = tunedValues(defaults);
  const { subtitleSources } = config;
  return {
    ...config,
    capture: { ...config.capture, intervalMs },
    matching,
    translation: { ...config.translation, timeoutS },
    subtitleSources: {
      ...subtitleSources,
      opensubtitles: { ...subtitleSources.opensubtitles, enableOrgFallback: orgFallback },
    },
  };
}

const NOT_STYLE = ["port", "showInScreenCapture"];

/** The whole subtitle style, with the parts that have no control of their own. */
export function withDefaultStyle(config: BackendConfig, defaults: BackendConfig): BackendConfig {
  const kept = Object.fromEntries(NOT_STYLE.map((key) => [key, config.overlay[key]]));
  return { ...config, overlay: { ...defaults.overlay, ...kept } };
}

export function hasDefaultStyle(config: BackendConfig, defaults: BackendConfig): boolean {
  return Object.entries(defaults.overlay).every(
    ([key, value]) => NOT_STYLE.includes(key) || config.overlay[key] === value,
  );
}
