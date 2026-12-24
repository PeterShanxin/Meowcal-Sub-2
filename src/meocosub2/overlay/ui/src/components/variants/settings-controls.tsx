import type { JSX, ReactNode } from "react";
import "./settings-controls.css";

export function Heading({ eyebrow, title }: { eyebrow: string; title: string }): JSX.Element {
  return (
    <>
      <div
        style={{
          fontSize: 11,
          letterSpacing: 1.8,
          color: "var(--text-label)",
          fontWeight: 700,
          textTransform: "uppercase",
        }}
      >
        {eyebrow}
      </div>
      <h2
        style={{
          margin: "6px 0 22px",
          fontSize: 24,
          fontWeight: 500,
          letterSpacing: -0.4,
          color: "var(--text-heading)",
        }}
      >
        {title}
      </h2>
    </>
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

export const inputStyle = {
  width: "100%",
  padding: "10px 12px",
  borderRadius: 8,
  background: "rgba(255,255,255,0.03)",
  border: "1px solid rgba(255,255,255,0.06)",
  color: "var(--text-heading)",
  fontSize: 13,
  fontFamily: "var(--font-mono)",
};

export function TextInput({
  value,
  onChange,
  placeholder,
  type,
  readOnly,
  label,
  startHere,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
  readOnly?: boolean;
  label?: string;
  /** Takes the focus when the settings open. */
  startHere?: boolean;
}): JSX.Element {
  return (
    <input
      data-start-here={startHere || undefined}
      type={type ?? "text"}
      aria-label={label}
      readOnly={readOnly}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      style={inputStyle}
    />
  );
}

export function NumberInput({
  value,
  onChange,
  min,
  max,
  step,
}: {
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
}): JSX.Element {
  return (
    <input
      type="number"
      value={Number.isFinite(value) ? value : 0}
      min={min}
      max={max}
      step={step}
      onChange={(e) => onChange(Number(e.target.value))}
      style={inputStyle}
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
