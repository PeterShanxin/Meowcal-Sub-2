# Studio flow concept

Open `Meowcal-Sub-2-demo.html` in a browser. Search **Coast**, continue with the simulated account, choose a subtitle pair and start sync. Use the other release to inspect the timing warning. The recent list and local file chooser illustrate using existing subtitles without signing in. Settings → Advanced illustrates using a personal provider key.

This is a standalone, local-only UI prototype, not the served desktop studio. All title art, catalog data, account states, allowance counts and playback are synthetic. It does not read subtitle contents, capture the screen, call a provider, ask for actual credentials or store account information. The 10-file allowance is an illustrative value, not a product policy. The app's existing palette and brand mark are reused from v0.5.0. No build output or runtime files are changed.

## Proposed flow

- Home: title search, recently watched, a secondary local-file entry. No direct screen-translation entry.
- Results: pick film/episode, review recommended original and target release, change either if necessary.
- Ready: language pair and synchronization state; technical file information behind Subtitle details; primary Start sync.
- Account: sign in only for hosted search, with own provider keys under Advanced. Keep already downloaded or local subtitle files and on-device translation available independently.

A production implementation must use the actual Python catalog, preparation and subtitle validation contracts, native Tauri file/region selection, and the separately reviewed hosted identity, entitlement and provider service. It must retain keyboard, timing, editor and four playback paths. The synthetic UI is only evidence for the navigation/layout decision.

## Review

Using an existing Playwright installation with its Chromium headless shell:

```sh
python review_demo.py
```

For an already installed alternative Chromium executable, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. The script writes screenshots into an isolated temporary directory and checks desktop (1180px), compact (390px), narrow (320px), keyboard search focus, Escape closing, simulated sign-in, matching titles, changeable subtitle pair, mismatch warning, preparation, quota and repeat cache, region preview, local files without login, advanced key mode and language selection. It checks for JavaScript failures, network requests and horizontal overflow.

The test is a browser concept check only; full desktop and real provider verification does not apply until this concept is integrated with the runtime.
