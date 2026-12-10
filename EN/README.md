# DanioDrive 1.7.0

English edition for Windows. The program tracks one zebrafish in overhead video of an annular or square arena. The square arena offers optional dark silhouette tracking in version 1.7.0.

On the **Video** tab, choose **Edit fish position** once. Click the trunk midpoint and step to the next frame with the arrow keys. Each click saves immediately. Use **Finish editing** to return to ordinary playback.

In **Square arena**, select **Darker than background** to enable the **Track dark fish silhouette** checkbox. It starts unchecked for each new recording and is independent of **Fixed camera**. To compare modes, process the same recording twice with the same corners and camera setting. The result records the choice in `Geometry.json` as `dark_silhouette`.

## Start

On 64-bit Windows 10 or 11, double-click **DanioDrive.exe** in the prepared local working folder. To install the English edition, run **DanioDrive-1.7.0-EN-Setup.exe**. For the source archive, follow **Run from source** below.

For a first trial, open **Examples/Square - dark model.avi**, select **Square arena**, mark the four inner corners in order and use **Darker than background** with a 20% wall band. The [User Guide](<User Guide.txt>) covers annular tracking, optional dark silhouette tracking, square geometry, manual event review, calibration, batch processing and saved results.

## Saved work

New analyses use English filenames and reports. CSV tables use semicolons as delimiters and decimal points for numbers. To resume a Russian result, choose **Open result…** and select its original trajectory CSV or linked reversal report. Keep its files together with their original names. Existing observer decisions retain their original on-disk vocabulary when edited from the English interface. Text entered by an observer and source video names are displayed as recorded.

## Run from source

Use Windows x64, CPython 3.14 with Tcl/Tk and the pinned dependencies.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\Components\danio.py
```

Source runs use the local Videos and Results folders. With a locally built English installer, the Start menu shortcut is **DanioDrive (EN)**. Installed runs continue to use Documents\Danio Fish Movement for existing videos and results.

## Verification and packaging

```powershell
.\.venv\Scripts\python.exe Examples/check_square.py Results/Test
.\.venv\Scripts\python.exe Examples/check_square.py Results/Test --light
.\.venv\Scripts\python.exe Examples/check_square_turns.py
.\.venv\Scripts\python.exe Examples/check_slow_reversal.py
.\.venv\Scripts\python.exe Examples/check_manual_reversals.py
.\.venv\Scripts\python.exe Examples/check_ring_silhouette.py
```

Each synthetic square recording has 170 frames, with 159 tracked positions and four zone transitions. The remaining checks exercise heading changes, ring reversal timing, manual decisions and silhouette detection. These fixtures test software behavior under known inputs.

To build the offline installer, invoke `Build/build.py` with the path to the Inno Setup 6 compiler (ISCC.exe) and the x64 Microsoft.VC143.CRT redistributable directory. The builder packages the active Python environment and tests the staged runtime before compiling the installer.
