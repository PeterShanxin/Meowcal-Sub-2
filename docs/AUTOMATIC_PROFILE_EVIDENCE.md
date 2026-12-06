# Native Automatic translation evidence

These checks used the built-in display of one Honor Windows ARM64 laptop. Each
new profile had the verified HY-MT model and base runtime before opening the
Studio. The acceptance harness used the real Tauri windows and a private
profile. The test shell started hidden so the harness could place it on the
built-in display before showing it. The harness kept the 688 × 160 OCR area
inside a clear 720 × 180 window that played two authored English captions.

The skip, restart, online progress, and sibling runs used Sub 2 tree
`a596dacb9a183be8c36285c312443314835e5f2b`, also published at commit
`a353765ea87d843fe11410a8dd2211cc2f3f3599` after a change to Git author
metadata. The offline fallback repeated the
same workflow at commit `20be9a6aa15d9ab9880577b7b18ac03a55b6014f` after the
dock warning and engine recovery fixes. Both ARM64 Core candidates reported
version 0.2.4 and protocol 1.

| Checks | Core executable SHA-256 |
| --- | --- |
| Skip, restart, online progress | `733fbad20050ae314ea11aec47ab52d64a0b6e1bbc9f1f38c0b091cedf9ff18e` |
| Verified sibling adoption and network failure | `5f3b004a9970be443387093c847734cdd3079f539a0611710c91701609c1cc96` |

## Start, skip, and restart

The normal **Start OCR and sync** action and the native capture selector opened
the 112.6 MB acceleration offer.

![The optional acceleration offer with Skip and start and Download and start](evidence/automatic-profile-offer.png)

| Action | Observed time | Result |
| --- | ---: | --- |
| Start through region confirmation to offer | 2.810 s | The offer listed both choices. |
| Skip and start to running | 0.233 s | Translation used the GPU. Settings still offered the component. |
| Start through region confirmation after restarting the same profile | 3.845 s | Translation resumed without a second offer. Settings still showed GPU. |

In both sessions the real subtitle plate and the backend returned the same
Chinese translation of “Please save me a seat.” The skip run showed
“请为我保留一个座位吧。” and the restart run showed “请为我留一个座位吧。”
Stop returned the app to idle before opening Settings.

## Download and start

The official source reached 60% of the first of two packages. The UI reported
remaining time in minutes. The test intentionally ended its observation
135.136 s after consent while the download was still progressing. A full
online delivery in Sub 2 remains outside this observation.

![The download dialog showing the first package in progress](evidence/automatic-profile-progress.png)

In a fresh profile, the harness let the offer appear before making a private
Sub 1 sibling partition available. The sibling contained 13 files verified
against the Core manifest and the accompanying notice. The process could not
reach the upstream source. **Download and start** adopted the verified files,
showed the performance check, selected NPU, and started the session in
32.326 s. Settings showed the NPU calibration result and offered recalibration.

![Settings showing automatic calibration selected NPU](evidence/automatic-profile-settings.png)

The real subtitle plate and backend both read “请为我在火车上保留一个座位吧。”
during the NPU run. The input was one of the two authored frames, “The train
leaves at noon.” and “Please save me a seat.” Stop returned this session
to idle too.

![The native plate rendering the Chinese translation in the NPU run](evidence/automatic-profile-subtitle.png)

With a fresh profile and an unreachable proxy scoped to the test process,
the upstream download failed. The app restored the verified base engine and
entered running after 16.696 s. The live dock displayed its warning marker.
The CPU translation and the native subtitle plate both showed
“请为我在火车上保留一个座位吧。” After Stop, the studio displayed the full
warning and Settings still offered the optional component.

![The studio explains that acceleration setup could not finish and translation remains available](evidence/automatic-profile-fallback.png)

## Subtitle file matching

The existing BGE model `bge-small-zh-v1.5-Q8_0` built vectors for three authored
SRT cues. The production matcher found the 1,000 ms cue
“中午十二点开往海边的列车发车。” from the paraphrase “去海边的火车正午出发。”
The hit used semantic matching and scored 78.612. The test used a verified
private copy of the existing model. The translation Core client stayed
uninitialized, so the match did not trigger Automatic.

The images show only the app WebViews. One near-bottom trial triggered the
harness's overlap guard before OCR. Successful runs used the mid-screen
region. Remaining coverage includes near-bottom plate placement across display
scales, the separate Settings recalibration action, and native x64.
