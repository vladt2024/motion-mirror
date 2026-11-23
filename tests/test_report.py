import copy
import json

import pytest

from motion_mirror import report as rep
from motion_mirror.calibration import Baseline, CalibrationError
from motion_mirror.rules import load_rules
from motion_mirror.signals import Signals

BASELINE = Baseline(neck_ratio=0.5, shoulder_tilt=1.0, face_width=0.2)


def good(neck=0.5, tilt=1.0, face=0.2):
    return Signals(present=True, neck_ratio=neck, shoulder_tilt=tilt, face_width=face)


def run_session(frame_for, fps=10.0, **kwargs):
    """Drive a Session with synthetic frames. frame_for(stage, state) -> Signals."""
    rules, _ = load_rules()
    session = rep.Session(rules, **kwargs)
    stage, state = "calibration", "ready"
    now = 0.0
    events_seen = []
    while not session.finished and now < 1000:
        for ev in session.feed(frame_for(stage, state), now):
            events_seen.append(ev)
            stage, state = ev.stage, ev.kind
        now += 1.0 / fps
    return session, events_seen


def frame_for(stage, state):
    if stage == "slouch":
        return good(neck=0.35)  # 0.7 of baseline -> below the 0.85 threshold
    if stage == "lean_in":
        return good(face=0.3)  # 1.5 of baseline -> above the 1.25 threshold
    if stage == "shoulder_tilt":
        return good(tilt=15.0)  # 14 degrees off baseline -> above 8
    return good()


# --- percentile ---------------------------------------------------------------


def test_percentile_basic():
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert rep.percentile(values, 0) == 1.0
    assert rep.percentile(values, 50) == 3.0
    assert rep.percentile(values, 100) == 5.0
    assert rep.percentile(values, 25) == 2.0
    assert rep.percentile(values, 90) == pytest.approx(4.6)


def test_percentile_single_and_empty():
    assert rep.percentile([7.0], 95) == 7.0
    with pytest.raises(ValueError):
        rep.percentile([], 50)


# --- collector ----------------------------------------------------------------


def test_collector_counts_and_rule_hits():
    rules, _ = load_rules()
    c = rep.PhaseCollector(rules)
    for _ in range(3):
        c.add(True, {"neck_ratio_rel": 0.7, "tilt_dev": 1.0, "face_width_rel": 1.0})
    c.add(True, {"neck_ratio_rel": 1.0, "tilt_dev": None, "face_width_rel": 1.0})
    c.add(False, {})
    out = c.result()
    assert out["frames"] == 5
    assert out["frames_present"] == 4
    assert out["metrics"]["neck_ratio_rel"]["n"] == 4
    assert out["metrics"]["tilt_dev"]["n"] == 3
    assert out["rule_hits"]["slouch"] == pytest.approx(0.75)
    assert out["rule_hits"]["shoulder_tilt"] == 0.0
    assert "sedentary" not in out["rule_hits"]  # sitting_minutes is not reported


def test_collector_with_no_data_gives_nulls_not_errors():
    rules, _ = load_rules()
    out = rep.PhaseCollector(rules).result()
    assert out["metrics"]["neck_ratio_rel"] == {"n": 0, "p5": None, "p25": None, "p50": None, "p75": None, "p95": None}
    assert out["rule_hits"]["slouch"] is None


# --- session ------------------------------------------------------------------


def test_session_runs_all_phases_in_order():
    session, events = run_session(frame_for, capture_seconds=5, calibration_seconds=5, ready_seconds=1)
    assert session.finished
    assert [e.stage for e in events if e.kind == "capture"] == [
        "calibration", "sit_well", "slouch", "lean_in", "shoulder_tilt",
    ]
    assert set(session.results) == {p.name for p in rep.PHASES}
    assert session.baseline.neck_ratio == pytest.approx(0.5)


def test_session_phases_trigger_the_expected_rules():
    session, _ = run_session(frame_for, capture_seconds=5, calibration_seconds=5, ready_seconds=1)
    r = session.results
    assert r["sit_well"]["rule_hits"]["slouch"] == 0.0
    assert r["slouch"]["rule_hits"]["slouch"] == 1.0
    assert r["lean_in"]["rule_hits"]["too_close"] == 1.0
    assert r["shoulder_tilt"]["rule_hits"]["shoulder_tilt"] == 1.0
    assert r["slouch"]["metrics"]["neck_ratio_rel"]["p50"] == pytest.approx(0.7, abs=1e-3)


def test_ready_windows_are_not_measured():
    # Frames during every "ready" window are garbage; they must not leak into any phase.
    rules, _ = load_rules()
    ready, calib, capture = 2.0, 5.0, 5.0
    session = rep.Session(rules, capture_seconds=capture, calibration_seconds=calib, ready_seconds=ready)
    boundaries = []  # (start, end) of each ready window after calibration
    t = ready + calib
    for _ in rep.PHASES:
        boundaries.append((t, t + ready))
        t += ready + capture

    now = 0.0
    while not session.finished and now < 200:
        in_ready = any(a <= now < b for a, b in boundaries)
        session.feed(good(neck=5.0) if in_ready else good(), now)
        now += 0.1

    assert session.finished
    for name, result in session.results.items():
        assert result["rule_hits"]["slouch"] == 0.0, name
        assert result["metrics"]["neck_ratio_rel"]["p95"] == pytest.approx(1.0, abs=1e-3), name
        assert 49 <= result["frames"] <= 51, name  # 5 s at 10 fps; the 2 s of "ready" is excluded


def test_calibration_failure_is_raised():
    rules, _ = load_rules()
    session = rep.Session(rules, capture_seconds=2, calibration_seconds=2, ready_seconds=0)
    with pytest.raises(CalibrationError):
        now = 0.0
        while not session.finished and now < 100:
            session.feed(Signals(present=False), now)
            now += 0.1


def test_invalid_durations():
    rules, _ = load_rules()
    with pytest.raises(ValueError):
        rep.Session(rules, capture_seconds=0)


# --- report and validation ----------------------------------------------------


@pytest.fixture
def valid_report():
    session, _ = run_session(frame_for, capture_seconds=5, calibration_seconds=5, ready_seconds=1)
    return rep.build_report(
        session.baseline,
        session.results,
        {"glasses": "no", "camera": "laptop"},
        report_id="a" * 32,
        os_name="windows",
    )


def test_built_report_is_valid_and_json_serialisable(valid_report):
    assert rep.validate_report(valid_report) == []
    again = json.loads(json.dumps(valid_report))
    assert rep.validate_report(again) == []
    assert valid_report["context"] == {"glasses": "no", "camera": "laptop", "light": "skipped"}


def test_report_contains_only_numbers_choices_and_ids(valid_report):
    """Privacy guard: every leaf is a number, null, or one of the whitelisted strings."""
    allowed_strings = {valid_report["app_version"], valid_report["os"], valid_report["report_id"]}
    for choices in rep.CONTEXT_CHOICES.values():
        allowed_strings.update(choices)

    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                yield from walk(v)
        else:
            yield node

    for leaf in walk(valid_report):
        assert leaf is None or isinstance(leaf, (int, float)) or leaf in allowed_strings


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(name="Ana"),  # extra top-level key
        lambda r: r["context"].update(notes="free text"),  # extra context key
        lambda r: r["context"].update(glasses="maybe"),  # not an allowed choice
        lambda r: r.update(os="MyLaptop-01"),  # computer name must not fit
        lambda r: r.update(report_id="not-hex"),
        lambda r: r.update(schema_version=99),
        lambda r: r["baseline"].update(neck_ratio="0.5"),
        lambda r: r["baseline"].update(neck_ratio=float("nan")),
        lambda r: r["phases"].update(extra_phase=r["phases"]["slouch"]),
        lambda r: r["phases"]["slouch"].update(image="base64..."),
        lambda r: r["phases"]["slouch"]["metrics"].update(landmarks=[1, 2]),
        lambda r: r["phases"]["slouch"].update(frames_present=10**6),
        lambda r: r["phases"]["slouch"]["rule_hits"].update(slouch=1.5),
        lambda r: r["phases"]["slouch"]["rule_hits"].update({"Name With Spaces": 0.1}),
    ],
)
def test_validation_rejects_anything_outside_the_schema(valid_report, mutate):
    bad = copy.deepcopy(valid_report)
    mutate(bad)
    assert rep.validate_report(bad) != []


def test_validation_rejects_non_objects():
    assert rep.validate_report([]) != []
    assert rep.validate_report("text") != []
    assert rep.validate_report(None) != []


def test_consent_text_matches_what_is_collected():
    # If a field is added to the report, the consent text must be revisited on purpose.
    assert "NEVER contains" in rep.CONSENT_TEXT
    assert "Nothing is sent anywhere" in rep.CONSENT_TEXT.replace("\n", " ").replace("  ", " ")
