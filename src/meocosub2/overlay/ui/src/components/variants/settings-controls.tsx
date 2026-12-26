import type { JSX, ReactNode } from "react";
import "./settings-controls.css";

export function Heading({ title }: { title: string }): JSX.Element {
  return <h2 className="settings-title">{title}</h2>;
}

/** Settings that belong together, in one box and apart from the others. */
export function SettingsGroup({
  label,
  children,
}: {
  label?: string;
  children: ReactNode;
}): JSX.Element {
  return (
    <section className="settings-group" aria-label={label}>
      {label && <h3>{label}</h3>}
      <div className="settings-rows">{children}</div>
    </section>
  );
}

/** One setting: its name, what the current choice means, and the control. */
export function SettingsRow({
  label,
  detail,
  children,
}: {
  label: string;
  detail?: string;
  children?: ReactNode;
}): JSX.Element {
  return (
    <div className="settings-row">
      <div className="settings-row-text">
        <strong>{label}</strong>
        {detail && <small>{detail}</small>}
      </div>
      {children}
    </div>
  );
}

export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: ReactNode;
  hint?: string;
}): JSX.Element {
  return (
    <div>
      <div
        style={{
          fontSize: 11,
          color: "var(--text-label)",
          letterSpacing: 0.4,
          textTransform: "uppercase",
          fontWeight: 700,
          marginBottom: 6,
        }}
      >
        {label}
      </div>
      {children}
      {hint && <div style={{ fontSize: 11, color: "var(--text-label)", marginTop: 4 }}>{hint}</div>}
    </div>
  );
}

export function TextInput({
  value,
  onChange,
  placeholder,
  type,
  label,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
  label?: string;
}): JSX.Element {
  return (
    <input
      className="settings-input"
      type={type ?? "text"}
      aria-label={label}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

export function Toggle({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
}): JSX.Element {
  return (
    <label className="settings-toggle">
      <span
        style={{
          flexShrink: 0,
          width: 34,
          height: 20,
          borderRadius: 10,
          background: checked ? "var(--accent-tint)" : "rgba(255,255,255,0.06)",
          border: `1px solid ${checked ? "var(--accent-ring)" : "rgba(255,255,255,0.08)"}`,
          position: "relative",
          transition: "background 0.2s",
        }}
      >
        <span
          style={{
            position: "absolute",
            top: 2,
            left: checked ? 16 : 2,
            width: 14,
            height: 14,
            borderRadius: 7,
            background: checked ? "var(--accent-hex)" : "#6a6a76",
            transition: "left 0.2s, background 0.2s",
          }}
        />
      </span>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span style={{ fontSize: 13, color: "var(--text-body)" }}>{label}</span>
    </label>
  );
}
