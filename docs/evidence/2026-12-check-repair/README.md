# Check & Repair on Honor ARM64

These screenshots come from the Honor laptop’s built-in display on Windows 26H2 (26300.10075). The Before view uses Studio and its backend from main at `aff0b2fa` in the native test shell. The updated Studio uses its native Windows shell, the local backend, Core 0.2.6, Windows OCR and the separate subtitle matching engine. Test settings and subtitle files are isolated from the user’s profile.

| Previous Translation settings | Check & Repair after skipping acceleration |
| --- | --- |
| ![Previous translation settings](before.png) | ![Verified components with an optional acceleration download button](after.png) |

The initial pass checks local files. A previously dismissed upgrade offer leaves an explicit installation button on compatible devices. Installation reports transfer progress, runs the applicable Automatic trials, and refreshes the component results with a local check.

![Download, test and verify optional acceleration in the repair panel](install-acceleration.gif)

| During verification | After a refused download |
| --- | --- |
| ![Current operation and elapsed time on the native Studio](checking.png) | ![Failed subtitle matching recovery with healthy translation and OCR](offline.png) |

## Device results

| Scenario | Observed result |
| --- | --- |
| Empty optional profile | The check left translation and matching uninstalled. |
| Healthy configured profile | Translation, subtitle matching and Windows OCR (en-US) passed. |
| Same-size corruption | Verified local assets restored the damaged translation and matching runtime DLLs offline. |
| Missing matching model | The first pass requested consent. With connections refused only matching failed, with a retry control. |
| Recovery | An online retry fetched the missing matching model. The following check reported healthy translation, matching and OCR. A separate restored-engine test matched the expected synthetic subtitle. |
| Skipped acceleration | With the official ARM64 Core, the persisted profile reported `offer: false`, `canDownload: true` and a 112,588,240-byte component. The repair row offered installation. The actual app downloaded the component, tested the available translation paths and rechecked the installed files. |

The fixture uses Core’s existing claim and skip operations for the dismissed-offer state. The visible Studio controls perform the installation and repair. The offline proxy affects only the test process. Saved settings and the synthetic subtitle file retained their hashes.
