"""Anonymous, aggregate report for the optional `contribute` command.

Pure logic: no camera, no network, no clock. The report contains only a few dozen
numbers (percentiles per guided posture phase) plus three optional multiple-choice
answers. It is written to a local file; the user reads it and decides whether to send it.
"""

from __future__ import annotations

import math
import platform
import re
import uuid
from dataclasses import dataclass

from . import __version__
from .aggregator import Aggregator, Metrics
from .calibration import Baseline, Calibrator
from .rules import Rule
from .signals import Signals

SCHEMA_VERSION = 1

# Metrics that go in a report. sitting_minutes is left out: it says nothing about posture.
REPORT_METRICS = ("neck_ratio_rel", "tilt_dev", "face_width_rel")
STAT_KEYS = ("p5", "p25", "p50", "p75", "p95")

CONTEXT_CHOICES: dict[str, tuple[str, ...]] = {
    "glasses": ("yes", "no", "skipped"),
    "camera": ("laptop", "external", "skipped"),
    "light": ("good", "dim", "backlit", "skipped"),
}
CONTEXT_QUESTIONS = {
    "glasses": "Do you wear glasses?",
    "camera": "Which camera do you use?",
    "light": "How is the light on your face?",
}

OS_FAMILIES = ("windows", "darwin", "linux", "other")

CONSENT_TEXT = """\
Contribute anonymous posture data (optional)
============================================
This helps tune the default thresholds for different faces, cameras and desks.

You will do a 10-second calibration and four short guided exercises (sit well,
slouch, lean toward the screen, tilt a shoulder). Nothing is sent anywhere.
Motion Mirror writes ONE small file on your computer. You read it, and only if
you want to, you send it yourself.

The file contains ONLY:
  - your calibration numbers (three ratios, not coordinates of your face),
  - a few percentiles of posture measurements for each exercise,
  - how often each default rule would have fired,
  - your operating system family (windows / darwin / linux), the app version,
  - up to three multiple-choice answers (glasses, camera type, light),
  - a random report id (not linked to you).

The file NEVER contains: images or video, face or body landmarks, your name,
email, IP address, computer name, dates or times.
"""


@dataclass(frozen=True)
class Phase:
    name: str
    instruction: str


PHASES: tuple[Phase, ...] = (
    Phase("sit_well", "Sit the way you want to sit while working: back supported, screen at eye level."),
    Phase("slouch", "Let your head and shoulders sink forward, as when you are tired."),
    Phase("lean_in", "Lean toward the screen as if you were reading very small text."),
    Phase("shoulder_tilt", "Raise one shoulder a little, or lean to one side."),
)
CALIBRATION_INSTRUCTION = (
    "Calibration: sit well, back supported, screen at eye level, relaxed shoulders. "
    "Keep your face and both shoulders in view."
)


# --- statistics -----------------------------------------------------------------


def percentile(sorted_values: list[float], q: float) -> float:
    """Linear-interpolated percentile (q in 0..100) of an already sorted, non-empty list."""
    if not sorted_values:
        raise ValueError("percentile of an empty list")
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = math.ceil(pos)
    frac = pos - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def _round(x: float) -> float:
    return round(x, 4)


class PhaseCollector:
    """Accumulates the metrics of one guided phase and summarises them."""

    def __init__(self, rules: list[Rule]):
        self._rules = [r for r in rules if r.metric in REPORT_METRICS]
        self._frames = 0
        self._present = 0
        self._values: dict[str, list[float]] = {m: [] for m in REPORT_METRICS}
        self._valid: dict[str, int] = {r.id: 0 for r in self._rules}
        self._hits: dict[str, int] = {r.id: 0 for r in self._rules}

    def add(self, present: bool, metrics: Metrics) -> None:
        self._frames += 1
        if not present:
            return
        self._present += 1
        for name in REPORT_METRICS:
            value = metrics.get(name)
            if value is not None:
                self._values[name].append(value)
        for rule in self._rules:
            value = metrics.get(rule.metric)
            if value is None:
                continue
            self._valid[rule.id] += 1
            if rule.triggered(value):
                self._hits[rule.id] += 1

    def result(self) -> dict:
        metrics: dict[str, dict] = {}
        for name, values in self._values.items():
            values = sorted(values)
            entry: dict = {"n": len(values)}
            for key in STAT_KEYS:
                entry[key] = _round(percentile(values, float(key[1:]))) if values else None
            metrics[name] = entry
        rule_hits = {
            rid: (_round(self._hits[rid] / self._valid[rid]) if self._valid[rid] else None)
            for rid in self._valid
        }
        return {
            "frames": self._frames,
            "frames_present": self._present,
            "metrics": metrics,
            "rule_hits": rule_hits,
        }


# --- guided session (state machine driven by `now`) -------------------------------


@dataclass(frozen=True)
class StageEvent:
    kind: str  # "ready" (get into position) or "capture" (measuring)
    stage: str  # "calibration" or a Phase name
    text: str
    seconds: float


class Session:
    """Runs calibration plus the guided phases over ONE continuous stream of frames.

    One continuous stream matters: MediaPipe needs strictly increasing timestamps,
    so the camera loop must not be restarted between phases.
    """

    def __init__(
        self,
        rules: list[Rule],
        capture_seconds: float = 30.0,
        calibration_seconds: float = 10.0,
        ready_seconds: float = 5.0,
    ):
        if capture_seconds <= 0 or calibration_seconds <= 0 or ready_seconds < 0:
            raise ValueError("durations must be positive (ready_seconds may be 0)")
        self._rules = rules
        stages = [("calibration", CALIBRATION_INSTRUCTION, calibration_seconds)]
        stages += [(p.name, p.instruction, capture_seconds) for p in PHASES]
        self._stages = stages
        self._ready = ready_seconds
        self._t0: float | None = None
        self._cur: tuple[int, str] = (0, "start")  # (stage index, "start"|"ready"|"capture")
        self._finished = False
        self._calibrator = Calibrator()
        self._baseline: Baseline | None = None
        self._aggregator: Aggregator | None = None
        self._collector: PhaseCollector | None = None
        self._results: dict[str, dict] = {}

    # boundaries -------------------------------------------------------------------

    def _bounds(self, index: int) -> tuple[float, float, float]:
        """(ready_start, capture_start, capture_end) of a stage, in seconds since t0."""
        start = 0.0
        for i, (_, _, dur) in enumerate(self._stages):
            if i == index:
                return start, start + self._ready, start + self._ready + dur
            start += self._ready + dur
        raise IndexError(index)

    # public -----------------------------------------------------------------------

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def baseline(self) -> Baseline | None:
        return self._baseline

    @property
    def results(self) -> dict[str, dict]:
        return dict(self._results)

    def feed(self, s: Signals, now: float) -> list[StageEvent]:
        """Give the session one frame's signals. Returns the stage changes this frame caused."""
        if self._finished:
            return []
        if self._t0 is None:
            self._t0 = now
        elapsed = now - self._t0
        events = self._advance(elapsed)
        if not self._finished and self._cur[1] == "capture":
            self._capture(s, now)
        return events

    # internals --------------------------------------------------------------------

    def _advance(self, elapsed: float) -> list[StageEvent]:
        events: list[StageEvent] = []
        while not self._finished:
            idx, state = self._cur
            if state == "start":
                self._cur = (0, "ready")
                events.append(self._event(0, "ready"))
                continue
            _, capture_start, capture_end = self._bounds(idx)
            if state == "ready" and elapsed >= capture_start:
                self._begin_capture(idx)
                self._cur = (idx, "capture")
                events.append(self._event(idx, "capture"))
                continue
            if state == "capture" and elapsed >= capture_end:
                self._end_capture(idx)
                if idx + 1 >= len(self._stages):
                    self._finished = True
                else:
                    self._cur = (idx + 1, "ready")
                    events.append(self._event(idx + 1, "ready"))
                continue
            break
        return events

    def _event(self, idx: int, kind: str) -> StageEvent:
        name, text, dur = self._stages[idx]
        return StageEvent(kind, name, text, self._ready if kind == "ready" else dur)

    def _begin_capture(self, idx: int) -> None:
        if idx == 0:
            return
        assert self._baseline is not None
        self._aggregator = Aggregator(self._baseline)  # fresh smoothing for every phase
        self._collector = PhaseCollector(self._rules)

    def _end_capture(self, idx: int) -> None:
        name = self._stages[idx][0]
        if idx == 0:
            self._baseline = self._calibrator.result()  # may raise CalibrationError
        else:
            assert self._collector is not None
            self._results[name] = self._collector.result()
            self._collector = None
            self._aggregator = None

    def _capture(self, s: Signals, now: float) -> None:
        if self._cur[0] == 0:
            self._calibrator.add(s)
            return
        assert self._aggregator is not None and self._collector is not None
        metrics = self._aggregator.update(s, now)
        self._collector.add(s.present, metrics)


# --- building and validating the report -------------------------------------------


def os_family() -> str:
    name = platform.system().lower()
    return name if name in OS_FAMILIES else "other"


def default_context() -> dict[str, str]:
    return {key: "skipped" for key in CONTEXT_CHOICES}


def build_report(
    baseline: Baseline,
    phases: dict[str, dict],
    context: dict[str, str] | None = None,
    report_id: str | None = None,
    os_name: str | None = None,
) -> dict:
    ctx = default_context()
    ctx.update(context or {})
    return {
        "schema_version": SCHEMA_VERSION,
        "app_version": __version__,
        "os": os_name or os_family(),
        "report_id": report_id or uuid.uuid4().hex,
        "context": ctx,
        "baseline": {
            "neck_ratio": _round(baseline.neck_ratio),
            "shoulder_tilt": _round(baseline.shoulder_tilt),
            "face_width": _round(baseline.face_width),
        },
        "phases": phases,
    }


_TOP_KEYS = {"schema_version", "app_version", "os", "report_id", "context", "baseline", "phases"}
_BASELINE_KEYS = {"neck_ratio", "shoulder_tilt", "face_width"}
_PHASE_KEYS = {"frames", "frames_present", "metrics", "rule_hits"}
_METRIC_KEYS = {"n", *STAT_KEYS}
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_RULE_ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")


def _is_number(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _is_count(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and x >= 0


def _exact_keys(obj: object, allowed: set[str], where: str, problems: list[str]) -> bool:
    if not isinstance(obj, dict):
        problems.append(f"{where}: expected an object")
        return False
    extra = set(obj) - allowed
    missing = allowed - set(obj)
    if extra:
        problems.append(f"{where}: unexpected keys {sorted(extra)}")
    if missing:
        problems.append(f"{where}: missing keys {sorted(missing)}")
    return not extra and not missing


def validate_report(report: object) -> list[str]:
    """Return a list of problems. An empty list means the report matches the schema exactly.

    Strict on purpose: any key or value outside the whitelist is rejected, so a report
    can never carry anything but the numbers and choices described in CONSENT_TEXT.
    """
    problems: list[str] = []
    if not _exact_keys(report, _TOP_KEYS, "report", problems):
        return problems
    assert isinstance(report, dict)

    if report["schema_version"] != SCHEMA_VERSION:
        problems.append(f"schema_version must be {SCHEMA_VERSION}")
    if not (isinstance(report["app_version"], str) and _VERSION_RE.match(report["app_version"])):
        problems.append("app_version must look like 1.2.3")
    if report["os"] not in OS_FAMILIES:
        problems.append(f"os must be one of {OS_FAMILIES}")
    if not (isinstance(report["report_id"], str) and _ID_RE.match(report["report_id"])):
        problems.append("report_id must be 32 hex characters")

    ctx = report["context"]
    if _exact_keys(ctx, set(CONTEXT_CHOICES), "context", problems):
        for key, choices in CONTEXT_CHOICES.items():
            if ctx[key] not in choices:
                problems.append(f"context.{key} must be one of {choices}")

    base = report["baseline"]
    if _exact_keys(base, _BASELINE_KEYS, "baseline", problems):
        for key in _BASELINE_KEYS:
            if not _is_number(base[key]):
                problems.append(f"baseline.{key} must be a finite number")

    phases = report["phases"]
    if not isinstance(phases, dict) or not phases:
        problems.append("phases: expected a non-empty object")
        return problems
    allowed_phases = {p.name for p in PHASES}
    for name, phase in phases.items():
        where = f"phases.{name}"
        if name not in allowed_phases:
            problems.append(f"{where}: unknown phase")
            continue
        if not _exact_keys(phase, _PHASE_KEYS, where, problems):
            continue
        if not (_is_count(phase["frames"]) and _is_count(phase["frames_present"])):
            problems.append(f"{where}: frame counts must be non-negative integers")
        elif phase["frames_present"] > phase["frames"]:
            problems.append(f"{where}: frames_present exceeds frames")
        metrics = phase["metrics"]
        if _exact_keys(metrics, set(REPORT_METRICS), f"{where}.metrics", problems):
            for mname, entry in metrics.items():
                if not _exact_keys(entry, _METRIC_KEYS, f"{where}.metrics.{mname}", problems):
                    continue
                if not _is_count(entry["n"]):
                    problems.append(f"{where}.metrics.{mname}.n must be a non-negative integer")
                for key in STAT_KEYS:
                    if entry[key] is not None and not _is_number(entry[key]):
                        problems.append(f"{where}.metrics.{mname}.{key} must be a number or null")
        hits = phase["rule_hits"]
        if not isinstance(hits, dict):
            problems.append(f"{where}.rule_hits: expected an object")
        else:
            for rid, frac in hits.items():
                if not _RULE_ID_RE.match(str(rid)):
                    problems.append(f"{where}.rule_hits: bad rule id {rid!r}")
                if frac is not None and not (_is_number(frac) and 0.0 <= frac <= 1.0):
                    problems.append(f"{where}.rule_hits.{rid} must be between 0 and 1 or null")
    return problems
