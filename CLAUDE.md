# Motion Mirror: notes for Claude Code

Local-first wellbeing copilot. Webcam -> signals -> YAML rules -> notification. Video never leaves the PC and is never stored. See README.md for the product and privacy promises; they are requirements, not marketing.

## Architecture (src/motion_mirror/)
- `camera.py` OpenCV capture. Frames stay in memory.
- `perception.py` MediaPipe Face + Pose Landmarker -> `Signals`. The ONLY module that imports MediaPipe.
- `signals.py` the only data crossing out of perception: a few floats per frame.
- `calibration.py` per-user baseline (median of a few seconds sitting well), JSON in `~/.motion-mirror/`.
- `aggregator.py` smoothing + relative metrics + continuous sitting time.
- `rules.py` + `default_rules.yaml` YAML rules, sustain time, cooldown, hourly limit, snooze.
- `notifier.py` desktop-notifier with print fallback.
- `pipeline.py`, `cli.py` loop and commands.
- `report.py` optional `contribute` command: guided session (`Session`), anonymous aggregate report, strict whitelist `validate_report`. `tools/merge_reports.py` (maintainer) merges reports into a CSV.

## Rules for changes
- Never write frames or images to disk, never add network calls at runtime (model download is the one explicit exception, in `cli.py`).
- No administrator mode, multi-user reporting or sending data to third parties (EU AI Act, see README "Intended use"). The only exception is `contribute`: it writes ONE local report file of anonymous aggregates; the user reads it and shares it by hand. The program itself never uploads it.
- Any field added to the report must be added to `validate_report` AND to `CONSENT_TEXT` in the same change, with a test. Never add images, landmarks, free text, dates, hostnames or any identifier.
- Keep perception swappable: other modules must not import MediaPipe or OpenCV types beyond `camera.py`.
- Everything except `camera.py` and `perception.py` must be testable without a camera or models. Time is passed in as `now`, never read inside logic.

## Roadmap
v0.1 posture + sedentary + calibration (this). v0.2 blink/yawn/fatigue + adaptive Pomodoro. v0.3 NeuroBrix phrases the messages (keep YAML templates as fallback, NeuroBrix is optional at runtime and has no documented HTTP/Python API in its README: integrate through its CLI `serve`/`run`, and verify against current docs). v0.4 mood check-in, voice (NeuroBrix Whisper-V3-Turbo / Kokoro-82M), community rules.

## Dev
```
pip install -e ".[dev]"
pytest
```
