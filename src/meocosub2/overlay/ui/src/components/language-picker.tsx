import { useId, useRef, useState } from "react";
import { t, useLocale } from "../i18n";
import { displayName } from "../i18n/language-names";
import { currentScale } from "../lib/font-scale";
import type { LanguageOption } from "../lib/types";
import { useStore } from "../state/store";
import "./language-picker.css";

interface Props {
  side: "source" | "target";
  pair: { source: string; target: string };
  onChoose: (code: string) => void;
  settings?: boolean;
  disabled?: boolean;
}

/** By any name it goes by: in the interface, in English, in itself, or its code. */
export function findLanguages<T extends LanguageOption>(
  options: readonly T[],
  query: string,
  locale: string,
): T[] {
  const term = query.trim().toLocaleLowerCase(locale);
  return options.filter((o) =>
    [
      displayName(o.tag, o.label, locale),
      o.label,
      displayName(o.tag, o.label, o.tag),
      o.code,
      o.tag,
      ...o.aliases,
    ].some((s) => s.toLocaleLowerCase(locale).includes(term)),
  );
}

export function LanguagePicker({
  side,
  pair,
  onChoose,
  settings = false,
  disabled = false,
}: Props) {
  const locale = useLocale();
  const catalog = useStore((state) => state.languages);
  const id = useId();
  const popover = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const source = side === "source";
  const options = (source ? catalog?.sources : catalog?.targets) ?? [];
  const value = pair[side];
  const selected = options.find((o) => o.code.toLowerCase() === value.toLowerCase());
  const label = source ? t("Source language") : t("Target language");
  const term = query.trim().toLocaleLowerCase(locale);
  const matches = findLanguages(options, query, locale);
  const canSwap = catalog?.sources.some((o) => o.code.toLowerCase() === pair.target.toLowerCase());
  const custom =
    settings &&
    catalog?.customSourceTargetEnabled &&
    term &&
    ![...(catalog?.sources ?? []), ...(catalog?.targets ?? [])].some((o) =>
      [o.tag, ...o.aliases].some((code) => code.toLowerCase() === term),
    );
  const choose = (code: string) => {
    popover.current?.hidePopover();
    onChoose(code);
  };

  return (
    <>
      <button
        type="button"
        className={`language-trigger ${side}${settings ? " settings-language" : ""}`}
        popoverTarget={id}
        disabled={disabled}
        aria-label={
          source
            ? t("Source language: {language}", { language: value })
            : t("Target language: {language}", { language: value })
        }
        onClick={(event) => {
          const menu = popover.current;
          if (!menu) return;
          setQuery("");
          // A scroll that positioned the button can reach the page after the menu opens.
          const page = menu.closest(".studio-page");
          if (page) menu.dataset.openScrollTop = String(page.scrollTop);
          // Both are measured in window pixels, and the menu is placed in the page's own.
          const scale = currentScale();
          const rect = event.currentTarget.getBoundingClientRect();
          const [top, right, bottom] = [rect.top / scale, rect.right / scale, rect.bottom / scale];
          const below = window.innerHeight / scale - bottom - 12;
          const above = below < 220 && top > below;
          menu.style.left = `${Math.max(8, Math.min(right - 264, window.innerWidth / scale - 272))}px`;
          const height = Math.min(360, above ? top - 12 : below);
          menu.style.top = `${above ? top - height - 6 : bottom + 6}px`;
          menu.style.maxHeight = `${height}px`;
        }}
      >
        {settings && selected ? displayName(selected.tag, selected.label, locale) : value}
      </button>
      <div
        id={id}
        popover="auto"
        className="language-menu"
        ref={popover}
        onToggle={(event) => {
          if (event.newState === "open") search.current?.focus();
        }}
      >
        <strong>{label}</strong>
        {!!(options.length || settings) && (
          <input
            ref={search}
            type="search"
            aria-label={t("Find a language")}
            placeholder={settings ? t("Find a language or enter a code") : t("Find a language")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        )}
        <div className="language-choices">
          {matches.map((option) => {
            const blocked =
              !source && option.code.toLowerCase() === pair.source.toLowerCase() && !canSwap;
            return (
              <button
                type="button"
                key={option.tag}
                aria-pressed={selected === option}
                disabled={blocked}
                onClick={() => choose(option.code)}
              >
                <span>
                  {displayName(option.tag, option.label, locale)}
                  {blocked && <small>{t("Cannot swap. The target has no subtitle reader.")}</small>}
                </span>
                <span>{option.code}</span>
              </button>
            );
          })}
          {custom && (
            <button type="button" onClick={() => choose(query.trim())}>
              {t("Use custom code “{code}”", { code: query.trim() })}
            </button>
          )}
          {!options.length ? (
            <p>
              {t("Language choices are unavailable. Restart the app after restoring Meowcal Core.")}
            </p>
          ) : (
            !matches.length && !custom && <p>{t("No matching languages.")}</p>
          )}
        </div>
      </div>
    </>
  );
}
