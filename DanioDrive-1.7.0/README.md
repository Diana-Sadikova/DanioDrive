# DanioDrive 1.7.0

[Русская инструкция](README.ru.md)

DanioDrive tracks one fish in overhead video of an annular or square arena. Version 1.7.0 adds an optional dark silhouette detector for the square arena. Both language editions, five original recordings, video previews and reference trajectories for six runs are included.

## Start the English edition

1. Extract the whole ZIP to a writable folder on Windows 10 or 11 x64.
2. Open **Start-EN.cmd** in the extracted **DanioDrive-1.7.0** folder. A fresh installation requires 64-bit CPython 3.14 with Tcl/Tk and the Windows Python Launcher. On the first start, allow internet access to install the pinned dependencies. Later starts reuse the local Python environment.
3. Select **Open video…**, choose an original MP4 from **Videos**, select the arena and enter its settings. Select **Process recording**. Use **Result folder** to open the output. [Settings and English preview for each recording](Videos/README.md) · [English user guide](<EN/User Guide.txt>)

## Try square-arena tracking

Open [Liu S2](Videos/05-Liu-S2/liu-s2-original.mp4). Select **Square arena**, **Darker than background** and **Fixed camera**. Mark these four source-pixel corners clockwise from the top left: (43, 0), (305, 1), (305, 283), (45, 287). Use one contour, a 20% wall band and a search margin of 0 px. Process the clip once with **Track dark fish silhouette** off and once with it on. The independent **Fixed camera** setting stays on in both runs. The standard detector produced coordinates in 756/756 frames, the silhouette detector in 709/756. [Watch the two runs side by side](Videos/05-Liu-S2/liu-s2-tracking.mp4)

## Try a manual correction

Process [Cory](Videos/02-Cory/cory-original.mp4) with its two contours and dark silhouette setting. On frame 3214 (107.88 s), the automatic point jumps to the left wall while the fish is at the upper right. On the **Video** tab select **Edit fish position**, go to frame 3214 and click the trunk midpoint. **Restore automatic position** undoes the edit on that frame. **Finish editing** returns to playback. The corrected trajectory records the original and edited coordinates. Behavioural metrics and the automatic preview use the original trajectory.

## Reproduce the six reference runs

After the first start, open PowerShell in the extracted folder and run:

```powershell
.\.venv\Scripts\python.exe .\replay.py --language EN --output .\check-results
```

The script runs the English edition and compares each complete **Trajectory.csv** to the appropriate English reference by SHA-256. To run one configuration, add e.g. `--case 05-Liu-S2-silhouette`. Use a fresh output folder for each repetition. The Russian edition is available with `--language RU`. [English reference CSVs and geometries](Videos/Reference/EN/) · [All case IDs and hashes](Videos/settings.json) · [Verification summary](RELEASE-CHECK.en.md)

## Citation and rights

Diana G. Sadikova. *DanioDrive*, version 1.7.0. The original software and launch and replay scripts are licensed under **GNU GPL v3 or later**. The two laboratory excerpts and their previews are licensed by Diana G. Sadikova under **CC BY 4.0**. Each third-party recording retains its source license. [Citation file](CITATION.cff) · [Software license](LICENSE) · [Video credits and licenses](Videos/README.md#sources-and-rights)
