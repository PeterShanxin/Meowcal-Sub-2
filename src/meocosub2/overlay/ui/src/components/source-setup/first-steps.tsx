import type { JSX } from "react";
import { t } from "../../i18n";
import { useStore } from "../../state/store";
import "./source-setup.css";

/** Where a viewer without a subtitle site starts: both ways to watch, side by side. */
export function FirstSteps({
  title,
  onTranslateScreen,
  onOpenSites,
}: {
  /** What was searched for before there was a site to ask. */
  title: string;
  onTranslateScreen: () => void;
  onOpenSites: () => void;
}): JSX.Element {
  const needsDownload = useStore((state) => state.engine?.phase === "needsSetup");
  return (
    <div className="first-steps">
      <h2>
        {title
          ? t("To search for “{title}”, set up a subtitle site first", { title })
          : t("Two ways to get subtitles")}
      </h2>
      <div className="first-steps-ways">
        <section>
          <h3>{t("Use subtitles made by people")}</h3>
          <p>
            {t(
              "They usually read better. The first time takes a few minutes: you sign up at a subtitle site, for free.",
            )}
          </p>
          <button type="button" className="site-primary" onClick={onOpenSites}>
            {t("Set up a subtitle site")}
          </button>
        </section>
        <section>
          <h3>{t("Translate the screen directly")}</h3>
          <p>
            {t(
              "No sign-up needed. AI reads the subtitles in the picture and translates as you watch.",
            )}
          </p>
          {needsDownload && <p>{t("The first time, it has to download about 1.1 GB.")}</p>}
          <button type="button" className="site-secondary" onClick={onTranslateScreen}>
            {t("Translate on-screen subtitles")}
          </button>
        </section>
      </div>
    </div>
  );
}
