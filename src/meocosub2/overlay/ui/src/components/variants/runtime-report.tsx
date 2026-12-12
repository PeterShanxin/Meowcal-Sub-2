import { type JSX, useRef, useState } from "react";
import { api } from "../../hooks/use-api";
import { t } from "../../i18n";

export function RuntimeReport(): JSX.Element {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [report, setReport] = useState("");
  const manual = useRef<HTMLTextAreaElement>(null);

  async function copy(): Promise<void> {
    setBusy(true);
    setReport("");
    setMessage("");
    try {
      const latest = await api.getRuntimeDiagnostics();
      if (!latest) {
        setMessage(t("No report yet. Stop a translation session, then try again."));
        return;
      }
      const text = JSON.stringify(latest, null, 2);
      try {
        await navigator.clipboard.writeText(text);
        setMessage(t("Report copied."));
      } catch {
        setReport(text);
        setMessage(t("Press Ctrl+C to copy the selected report."));
        requestAnimationFrame(() => manual.current?.select());
      }
    } catch {
      setMessage(t("Could not load the report. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      style={{
        display: "grid",
        gap: 14,
        margin: "-10px 0 24px",
        paddingBottom: 24,
        borderBottom: "var(--glass-border)",
      }}
    >
      <p style={{ margin: 0, fontSize: 13, lineHeight: 1.55, color: "#a8a8b2" }}>
        {t(
          "Copy device and performance details from your last completed session. Reports stay on this device for seven days and contain no subtitle text.",
        )}
      </p>
      <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <button
          type="button"
          style={{
            padding: "9px 16px",
            borderRadius: 8,
            border: "1px solid var(--accent-ring)",
            background: "var(--accent-tint)",
            color: "var(--accent-text)",
            fontSize: 13,
            fontWeight: 600,
            cursor: busy ? "wait" : "pointer",
          }}
          disabled={busy}
          onClick={() => void copy()}
        >
          {t("Copy report")}
        </button>
        <span role="status" style={{ fontSize: 13 }}>
          {message}
        </span>
      </div>
      {report && (
        <textarea
          ref={manual}
          aria-label={t("Session report")}
          value={report}
          rows={6}
          readOnly
          style={{
            width: "100%",
            padding: 12,
            borderRadius: 8,
            border: "var(--glass-border)",
            background: "var(--glass-soft)",
            color: "var(--text-body)",
            font: "12px/1.5 var(--font-mono)",
            resize: "vertical",
            outlineColor: "var(--accent-hex)",
          }}
        />
      )}
    </section>
  );
}
