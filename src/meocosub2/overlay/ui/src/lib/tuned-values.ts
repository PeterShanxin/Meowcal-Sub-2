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

/** The whole subtitle style, with the parts that have no control of their own. */
export function withDefaultStyle(config: BackendConfig, defaults: BackendConfig): BackendConfig {
  return { ...config, overlay: { ...defaults.overlay, port: config.overlay.port } };
}

export function hasDefaultStyle(config: BackendConfig, defaults: BackendConfig): boolean {
  return Object.entries(defaults.overlay).every(
    ([key, value]) => key === "port" || config.overlay[key] === value,
  );
}
