import type { JSX, ReactNode } from "react";
import { t } from "../../i18n";
import type { BackendConfig } from "../../lib/types";
import { ProviderKeyLink } from "./provider-key-link";
import { Field, Heading, TextInput, Toggle } from "./settings-controls";
import type { SectionProps } from "./settings-draft";

type Sources = BackendConfig["subtitleSources"];

export function SourcesSection({ draft, update }: SectionProps): JSX.Element {
  const { opensubtitles, subdl, assrt, tmdb } = draft.subtitleSources;
  const set = <Name extends keyof Sources>(name: Name, patch: Partial<Sources[Name]>): void =>
    update((config) => ({
      ...config,
      subtitleSources: {
        ...config.subtitleSources,
        [name]: { ...config.subtitleSources[name], ...patch },
      },
    }));
  return (
    <>
      <Heading title={t("Subtitle sources")} />
      <p style={{ color: "var(--text-body)", fontSize: 13, lineHeight: 1.5, margin: "0 0 16px" }}>
        {t(
          "Choose a subtitle site, get a key or token from your account, then paste it below. Enable the source and save. One source is enough to search.",
        )}
      </p>
      <div style={{ display: "grid", gap: 14 }}>
        <SourceCard
          name="OpenSubtitles"
          enabled={opensubtitles.enabled}
          onEnable={(enabled) => set("opensubtitles", { enabled })}
        >
          <Field label={t("API key")} hint={t("Sign in and create an API consumer.")}>
            <TextInput
              value={opensubtitles.apiKey}
              onChange={(apiKey) => set("opensubtitles", { apiKey })}
              type="password"
              placeholder="sk-xxx"
            />
            <ProviderKeyLink provider="opensubtitles" />
          </Field>
        </SourceCard>
        <SourceCard
          name="SubDL"
          enabled={subdl.enabled}
          onEnable={(enabled) => set("subdl", { enabled })}
        >
          <Field label={t("API key")} hint={t("Generate a key in your account’s API panel.")}>
            <TextInput
              value={subdl.apiKey}
              onChange={(apiKey) => set("subdl", { apiKey })}
              type="password"
              placeholder={t("SubDL API key")}
            />
            <ProviderKeyLink provider="subdl" />
          </Field>
        </SourceCard>
        <SourceCard
          name="ASSRT"
          enabled={assrt.enabled}
          onEnable={(enabled) => set("assrt", { enabled })}
        >
          <Field
            label={t("Token")}
            hint={t("Sign in and copy the API token from your account panel.")}
          >
            <TextInput
              value={assrt.token}
              onChange={(token) => set("assrt", { token })}
              type="password"
            />
            <ProviderKeyLink provider="assrt" />
          </Field>
        </SourceCard>
      </div>

      <h3 style={{ margin: "30px 0 10px", fontSize: 13, color: "var(--text-muted)" }}>
        {t("Titles in several languages")}
      </h3>
      <SourceCard
        name={t("Combine the same title across languages")}
        enabled={tmdb.mergeEnabled}
        onEnable={(mergeEnabled) => set("tmdb", { mergeEnabled })}
      >
        <Field
          label={t("TMDb API key")}
          hint={t("Copy your v3 API key. This is optional and does not enable subtitle search.")}
        >
          <TextInput
            value={tmdb.apiKey}
            onChange={(apiKey) => set("tmdb", { apiKey })}
            type="password"
            placeholder="tmdb-v3-key"
          />
          <ProviderKeyLink provider="tmdb" />
        </Field>
      </SourceCard>
    </>
  );
}

function SourceCard({
  name,
  enabled,
  onEnable,
  children,
}: {
  name: string;
  enabled: boolean;
  onEnable: (enabled: boolean) => void;
  children: ReactNode;
}): JSX.Element {
  return (
    <div className="glass-panel" style={{ padding: "12px 18px 16px" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          marginBottom: 8,
        }}
      >
        <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text-heading)" }}>{name}</div>
        <Toggle
          checked={enabled}
          onChange={onEnable}
          label={enabled ? t("Enabled") : t("Disabled")}
        />
      </div>
      {children}
    </div>
  );
}
