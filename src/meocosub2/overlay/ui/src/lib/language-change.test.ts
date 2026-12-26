import { describe, expect, it } from "vitest";
import {
  LOCAL_TRANSLATION_ID,
  OCR_ONLY_ID,
  OCR_SOURCE_ID,
  SOURCE_TRANSLATION_ID,
} from "../state/mappers";
import {
  type OfferedFile,
  type Picks,
  picksAfterLanguageChange,
  type Side,
} from "./language-change";
import type { BackendResult } from "./types";

/** Files named by their language, best first: "zh-1" is Simplified Chinese. */
function side(language: string, changed: boolean, ...ids: string[]): Side {
  const files = ids.map(
    (id): OfferedFile => ({ id, raw: { language: id.split("-")[0] } as BackendResult }),
  );
  return { language, changed, files };
}

const picks = (source: string | null, target: string | null): Picks => ({ source, target });

describe("picksAfterLanguageChange", () => {
  it("keeps the source file and takes the best target file in the new language", () => {
    expect(
      picksAfterLanguageChange(
        picks("en-2", "fr-1"),
        side("en", false, "en-1", "en-2"),
        side("zh", true, "zh-1", "zh-2"),
      ),
    ).toEqual(picks("en-2", "zh-1"));
  });

  it("reverses the files with the pair", () => {
    expect(
      picksAfterLanguageChange(
        picks("en-2", "zh-2"),
        side("zh", true, "zh-1", "zh-2"),
        side("en", true, "en-1", "en-2"),
      ),
    ).toEqual(picks("zh-2", "en-2"));
  });

  it("translates by AI when no file is in the new language", () => {
    const source = side("en", false, "en-1");
    for (const target of ["fr-1", SOURCE_TRANSLATION_ID, LOCAL_TRANSLATION_ID]) {
      expect(picksAfterLanguageChange(picks("en-1", target), source, side("id", true))).toEqual(
        picks("en-1", LOCAL_TRANSLATION_ID),
      );
    }
  });

  it("reads the screen when the new source language has no file", () => {
    const source = side("ko", true);
    expect(
      picksAfterLanguageChange(picks("en-1", LOCAL_TRANSLATION_ID), source, side("zh", false)),
    ).toEqual(picks(OCR_SOURCE_ID, OCR_ONLY_ID));
    expect(
      picksAfterLanguageChange(picks("en-1", "zh-1"), source, side("zh", false, "zh-1")),
    ).toEqual(picks(OCR_SOURCE_ID, "zh-1"));
  });

  it("changes the script of a Chinese file only when that language changed", () => {
    const files = ["zh-1", "zht-1"];
    expect(
      picksAfterLanguageChange(
        picks("zht-1", "en-1"),
        side("zh", false, ...files),
        side("ja", true, "ja-1"),
      ),
    ).toEqual(picks("zht-1", "ja-1"));
    expect(
      picksAfterLanguageChange(
        picks("en-1", "zh-1"),
        side("en", false, "en-1"),
        side("zht", true, ...files),
      ),
    ).toEqual(picks("en-1", "zht-1"));
    expect(
      picksAfterLanguageChange(
        picks("en-1", "zh-1"),
        side("en", false, "en-1"),
        side("zht", true, "zh-2", "zh-1"),
      ),
    ).toEqual(picks("en-1", "zh-1"));
  });

  it("never uses one file for both sides", () => {
    expect(
      picksAfterLanguageChange(
        picks("zh-1", "en-1"),
        side("zh", false, "zh-1"),
        side("zht", true, "zh-1"),
      ),
    ).toEqual(picks("zh-1", LOCAL_TRANSLATION_ID));
  });

  it("keeps a translation inside the source file while both stay", () => {
    expect(
      picksAfterLanguageChange(
        picks("zh-1", SOURCE_TRANSLATION_ID),
        side("zht", true, "zh-1"),
        side("en", false, "en-1"),
      ),
    ).toEqual(picks("zh-1", SOURCE_TRANSLATION_ID));
  });

  it("leaves the steps the viewer has not reached open", () => {
    const source = side("en", false, "en-1");
    const target = side("zh", true, "zh-1");
    expect(picksAfterLanguageChange(picks(null, null), source, target)).toEqual(picks(null, null));
    expect(picksAfterLanguageChange(picks("en-1", null), source, target)).toEqual(
      picks("en-1", null),
    );
  });

  it("keeps reading the screen when that was chosen", () => {
    expect(
      picksAfterLanguageChange(
        picks("en-1", OCR_ONLY_ID),
        side("en", false, "en-1"),
        side("zh", true, "zh-1"),
      ),
    ).toEqual(picks("en-1", OCR_ONLY_ID));
  });
});
