import { type JSX, useEffect, useRef, useState } from "react";
import type { BackendConfig, EngineStatus } from "../../lib/types";
import type { AssetRepair } from "../../hooks/use-asset-repair";
import { isTauri } from "../../hooks/use-tauri";
import { localizeError, t } from "../../i18n";
import { Kbd } from "../primitives";
import { DiagnosticsSection } from "./diagnostics-section";
import { GeneralSection } from "./general-section";
import { RepairSection } from "./repair-section";
import { useDefaultConfig, useSettingsDraft } from "./settings-draft";
import { SourcesSection } from "./sources-section";
import { StyleSection } from "./style-section";
import { TranslationSection } from "./translation-section";
import { UpdatesSection } from "./updates-section";

type SectionId =
  | "general"
  | "sources"
  | "translation"
  | "style"
  | "repair"
  | "updates"
  | "diagnostics";

interface Section {
  id: SectionId;
  label: string;
}

const sections = (): Section[] => [
  { id: "general", label: t("General") },
  { id: "sources", label: t("Subtitle sources") },
  { id: "translation", label: t("Translation") },
  { id: "style", label: t("Subtitle style") },
  { id: "repair", label: t("Check & Repair") },
  { id: "updates", label: t("Updates") },
  { id: "diagnostics", label: t("Diagnostics") },
];

const SETTINGS_CLOSE_ANIMATION_MS = 160;

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "a[href]",
  '[tabindex]:not([tabindex="-1"])',
].join(",");

export function SettingsView({
  initialConfig,
  onSave,
  onClose,
  open,
  engine,
  onInstallEngine,
  repair,
  preferredSection,
  refreshEngine,
  syncing,
}: {
  initialConfig: BackendConfig;
  onSave: (config: BackendConfig) => Promise<BackendConfig>;
  onClose: () => void;
  open: boolean;
  engine: EngineStatus | null;
  onInstallEngine: () => void;
  repair: AssetRepair;
  preferredSection?: SectionId;
  refreshEngine: () => Promise<void>;
  syncing: boolean;
}): JSX.Element {
  const [section, setSection] = useState<SectionId>("sources");
  const { draft, setDraft, dirty, setDirty } = useSettingsDraft(initialConfig, open);
  const defaults = useDefaultConfig(open);
  const [saving, setSaving] = useState(false);
  const [banner, setBanner] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [motionState, setMotionState] = useState<"hidden" | "open" | "closing">(
    open ? "open" : "hidden",
  );
  const backdropRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const closeTimerRef = useRef<number | null>(null);
  const previousFocusRef = useRef<Element | null>(null);

  useEffect(() => {
    if (open) {
      if (preferredSection) setSection(preferredSection);
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
        closeTimerRef.current = null;
      }
      setMotionState("open");
    } else {
      setMotionState((current) => {
        if (current === "open") {
          const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
          const delay = reducedMotion ? 0 : SETTINGS_CLOSE_ANIMATION_MS;
          closeTimerRef.current = window.setTimeout(() => {
            setMotionState("hidden");
            closeTimerRef.current = null;
          }, delay);
          return "closing";
        }
        return current;
      });
    }
  }, [open, preferredSection]);

  useEffect(() => {
    const el = backdropRef.current;
    if (!el) return;
    if (motionState === "hidden") {
      el.setAttribute("inert", "");
      el.setAttribute("aria-hidden", "true");
    } else {
      el.removeAttribute("inert");
      el.removeAttribute("aria-hidden");
    }
  }, [motionState]);

  useEffect(() => {
    if (motionState === "hidden") return;

    if (motionState === "open") {
      previousFocusRef.current = document.activeElement;
      closeButtonRef.current?.focus({ preventScroll: true });
    }

    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        if (dialogRef.current?.querySelector(":popover-open")) return;
        event.preventDefault();
        onClose();
        return;
      }

      if (event.key !== "Tab") {
        return;
      }

      const dialog = dialogRef.current;
      if (!dialog) {
        return;
      }

      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
        (element) => element.offsetParent !== null,
      );
      if (focusable.length === 0) {
        event.preventDefault();
        closeButtonRef.current?.focus({ preventScroll: true });
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      // Restore focus only when the closing animation finishes (closing → hidden).
      // The closure captures motionState at effect-run time, so this fires only
      // for the "closing" invocation's cleanup, not the "open" one.
      if (motionState === "closing") {
        const previousFocus = previousFocusRef.current;
        if (previousFocus instanceof HTMLElement && previousFocus.isConnected) {
          previousFocus.focus({ preventScroll: true });
        }
      }
    };
  }, [motionState, onClose]);

  useEffect(() => {
    return () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  const update = (patch: (c: BackendConfig) => BackendConfig): void => {
    setDraft((prev) => patch(prev));
    setDirty(true);
  };

  const save = async (): Promise<void> => {
    setSaving(true);
    setBanner(null);
    try {
      const next = await onSave(draft);
      setDraft(next);
      setDirty(false);
      setBanner({ kind: "ok", text: t("Settings saved.") });
    } catch (err: unknown) {
      const msg = err instanceof Error ? localizeError(err.message) : t("Save failed");
      setBanner({ kind: "error", text: msg });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      ref={backdropRef}
      className="settings-backdrop"
      data-motion={motionState}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      style={{
        position: "absolute",
        inset: 0,
        zIndex: 30,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "72px 28px 28px",
        background: "rgba(7,7,10,0.04)",
      }}
    >
      <div
        ref={dialogRef}
        className="settings-dialog glass-panel"
        role="dialog"
        aria-modal="true"
        aria-label={t("Settings")}
        onMouseDown={(event) => event.stopPropagation()}
        style={{
          position: "relative",
          width: "min(920px, calc(var(--view-width) - 48px))",
          height: "min(760px, calc(var(--view-height) - 112px))",
          minHeight: 0,
          display: "grid",
          gridTemplateColumns: "var(--settings-dialog-columns, 220px minmax(0, 1fr))",
          overflow: "hidden",
          boxShadow: "0 30px 86px rgba(0,0,0,0.42), 0 0 0 1px rgba(242,199,143,0.04)",
        }}
      >
        <button
          type="button"
          ref={closeButtonRef}
          onClick={onClose}
          aria-label={t("Close settings")}
          title={t("Close settings")}
          style={{
            position: "absolute",
            top: 14,
            right: 14,
            zIndex: 3,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            width: 30,
            height: 30,
            padding: 0,
            borderRadius: 7,
            border: "1px solid rgba(255,255,255,0.08)",
            background: "rgba(255,255,255,0.035)",
            color: "var(--text-muted)",
            cursor: "pointer",
          }}
        >
          <CloseIcon />
        </button>
        <aside className="settings-nav">
          <div className="settings-nav-title">{t("Settings")}</div>
          {sections()
            .filter((s) => s.id !== "updates" || isTauri())
            .map((s) => (
              <button
                type="button"
                key={s.id}
                className="settings-tab"
                aria-current={s.id === section}
                onClick={() => setSection(s.id)}
              >
                {s.label}
              </button>
            ))}
        </aside>

        <main
          style={{
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
            position: "relative",
            minWidth: 0,
            minHeight: 0,
          }}
        >
          <div
            style={{
              flex: 1,
              overflow: "auto",
              padding: "34px 28px 28px",
              position: "relative",
            }}
          >
            {banner && (
              <div
                style={{
                  position: "absolute",
                  top: 18,
                  right: 58,
                  padding: "8px 12px",
                  borderRadius: 7,
                  fontSize: 12,
                  background: banner.kind === "ok" ? "rgba(74,222,128,0.1)" : "var(--danger-tint)",
                  color: banner.kind === "ok" ? "var(--ok-hex)" : "var(--danger-text)",
                  border: `1px solid ${banner.kind === "ok" ? "rgba(74,222,128,0.3)" : "var(--danger-ring)"}`,
                }}
              >
                {banner.text}
              </div>
            )}
            {section === "general" && <GeneralSection />}
            {section === "sources" && <SourcesSection draft={draft} update={update} />}
            {section === "translation" && (
              <TranslationSection
                open={open}
                draft={draft}
                update={update}
                defaults={defaults}
                engine={engine}
                onInstallEngine={onInstallEngine}
                refreshEngine={refreshEngine}
                syncing={syncing}
              />
            )}
            {section === "style" && (
              <StyleSection draft={draft} update={update} defaults={defaults} />
            )}
            {section === "repair" && (
              <RepairSection engine={engine} syncing={syncing} repair={repair} />
            )}
            {section === "updates" && <UpdatesSection />}
            {section === "diagnostics" && <DiagnosticsSection draft={draft} update={update} />}
          </div>

          <div
            style={{
              flexShrink: 0,
              padding: "14px 28px 20px",
              display: "flex",
              gap: 10,
              justifyContent: "space-between",
              alignItems: "center",
              background: "linear-gradient(to bottom, transparent, rgba(18,18,24,0.95) 30%)",
            }}
          >
            <button
              type="button"
              onClick={() => {
                setDraft(initialConfig);
                setDirty(false);
                setBanner(null);
              }}
              disabled={!dirty || saving}
              style={{
                padding: "10px 16px",
                borderRadius: 8,
                border: "1px solid rgba(255,255,255,0.1)",
                background: "transparent",
                color: "#a8a8b2",
                fontSize: 13,
                cursor: dirty ? "pointer" : "not-allowed",
                opacity: dirty ? 1 : 0.4,
              }}
            >
              {t("Reset")}
            </button>
            <div style={{ display: "flex", gap: 10 }}>
              <button
                type="button"
                onClick={onClose}
                style={{
                  padding: "10px 16px",
                  borderRadius: 8,
                  border: "1px solid rgba(255,255,255,0.08)",
                  background: "transparent",
                  color: "#a8a8b2",
                  fontSize: 13,
                  cursor: "pointer",
                }}
              >
                {t("Close settings")} <Kbd dim>Esc</Kbd>
              </button>
              <button
                type="button"
                onClick={save}
                disabled={!dirty || saving}
                style={{
                  padding: "10px 16px",
                  borderRadius: 8,
                  border: "none",
                  background: "linear-gradient(180deg, var(--accent-hex), var(--accent-deep))",
                  color: "#1a0f08",
                  fontSize: 13,
                  fontWeight: 600,
                  cursor: dirty ? "pointer" : "not-allowed",
                  opacity: dirty ? 1 : 0.5,
                }}
              >
                {saving ? t("Saving…") : t("Save changes")}
              </button>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}

function CloseIcon(): JSX.Element {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      aria-hidden
    >
      <path d="M6 6l12 12" />
      <path d="M18 6L6 18" />
    </svg>
  );
}
