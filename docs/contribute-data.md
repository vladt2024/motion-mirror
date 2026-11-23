# Contribute anonymous data (optional)

Thank you for wanting to help. Your contribution is used to tune the default thresholds for different faces, cameras and desks.

**What happens:** you do a guided session of about 3 minutes. Motion Mirror writes **one small `.json` file on your computer**. You read it and, only if you want to, you send it yourself. **The program sends nothing.**

## What the file contains

- Your 3 calibration numbers (ratios, not coordinates of your face).
- For each exercise, a few percentiles of the posture measurements and how often each default rule would have fired.
- Your operating system family (`windows`, `darwin`, `linux`) and the app version.
- Up to 3 multiple-choice answers: glasses, camera type, light. You can skip them.
- A random report id that is not linked to you.

**It never contains:** images or video, face or body landmarks, your name, email, IP address, computer name, dates or times.

## Steps

You need Motion Mirror installed and the models downloaded. If not, follow steps 1 to 6 of the [README](../README.md#install-step-by-step).

**1. Open a terminal in the project folder and activate the environment.**

Windows (cmd):

```
cd %USERPROFILE%\Downloads\motion-mirror-main
.venv\Scripts\activate
```

macOS / Linux:

```
cd ~/Downloads/motion-mirror-main
source .venv/bin/activate
```

**2. Get ready.** Sit at your usual workspace with normal light. Your face and both shoulders must be visible. You do not need to calibrate first: the session does its own calibration and **does not touch your saved calibration**.

**3. Run the session.**

```
motion-mirror contribute
```

Read the notice, type `y` and press Enter. Answer the 3 questions (or press Enter to skip them). Then follow the on-screen instructions. Each step gives you 5 seconds to get into position:

1. Calibration (10 s): sit well.
2. Sit well (30 s).
3. Slouch with your head forward (30 s).
4. Lean toward the screen as if reading small text (30 s).
5. Raise one shoulder or lean to one side (30 s).

When it finishes, the program prints the **complete content** of the report and saves it in the current folder as `motion-mirror-report-XXXXXXXX.json`.

**4. Read it.** Open the file with Notepad. It should match what is described above. To check it automatically:

```
motion-mirror check-report motion-mirror-report-XXXXXXXX.json
```

It must answer `OK`.

**5. Send it (only if you want to).** Open this link, paste the full content of the file and tick the boxes:

<https://github.com/vladt2024/motion-mirror/issues/new?template=data-contribution.yml>

> GitHub issues are **public**: anyone can read what you paste. The report has no personal data, but the decision is yours. If you prefer not to make it public, do not post it.

If you do not want to send it, just delete it. Motion Mirror does not use it for anything.

## Common problems

- **`Calibration failed: only N usable frames`**: your face or shoulders were not clearly visible. Sit a bit farther from the screen, improve the light and try again.
- **`Could not open camera 0`**: see the troubleshooting section of the README. For an external webcam add `--camera 1`.
- **To cancel:** press `Ctrl+C`. Nothing is saved.
- **Different timings:** `--phase-seconds 20` shortens each exercise.

## For the maintainer

`python tools/merge_reports.py dataset.csv reports/*.json` validates every report against the same strict schema (anything that does not fit, and duplicates, are skipped) and writes a CSV with one row per report and exercise.
