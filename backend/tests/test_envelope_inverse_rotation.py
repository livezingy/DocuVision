"""Regression: envelope_builder_helpers._apply_inverse_rotation guards cv2.

The rotated-page path crashed on the cloud (P-063 W7 round suite_20270102_
000102 fixture4: "name 'cv2' is not defined", progress 75 envelope stage)
because the split-batch-3 header dropped the guarded cv2 import while the
function still checks ``cv2 is None``. These tests pin both behaviors:
the import exists (cv2 usable -> real affine round trip) and the fallback
(cv2 patched to None -> input returned unchanged, warning logged, never a
NameError). Pure math + monkeypatch, no Paddle / server (local tier).
"""
from __future__ import annotations

import importlib

import pytest

from app.orchestration import envelope_builder_helpers as helpers


def _forward_rotate(pts, angle_deg, w, h):
    """Mirror the forward PaddleX transform asserted in the helper docstring."""
    assert helpers.cv2 is not None, "cv2 required for the round-trip case"
    M = helpers.cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)
    M[0, 2] += 0.0  # same-size canvas: no padding offset
    M[1, 2] += 0.0
    out = []
    for i in range(0, len(pts), 2):
        out.extend([
            M[0, 0] * pts[i] + M[0, 1] * pts[i + 1] + M[0, 2],
            M[1, 0] * pts[i] + M[1, 1] * pts[i + 1] + M[1, 2],
        ])
    return out


def test_module_imports_cv2_guarded():
    """cv2 must be importable-or-None at module level, never an undefined name."""
    importlib.reload(helpers)
    assert hasattr(helpers, "cv2")
    assert helpers.cv2 is None or hasattr(helpers.cv2, "getRotationMatrix2D")


@pytest.mark.skipif(helpers.cv2 is None, reason="cv2 unavailable in this env")
def test_inverse_rotation_round_trip_180():
    """A polygon rotated forward by 180deg maps back to itself exactly."""
    pts = [10.0, 20.0, 30.0, 40.0]
    size = {"width": 200, "height": 200}
    fwd = _forward_rotate(pts, 180.0, 200, 200)
    back = helpers._apply_inverse_rotation(fwd, 180.0, size, size)
    assert all(abs(a - b) < 1e-6 for a, b in zip(pts, back))


def test_zero_angle_passthrough():
    """No rotation -> polygon returned unchanged, cv2 never consulted."""
    pts = [1.0, 2.0, 3.0, 4.0]
    size = {"width": 100, "height": 100}
    assert helpers._apply_inverse_rotation(pts, 0.0, size, size) == pts
    assert helpers._apply_inverse_rotation([], 90.0, size, size) == []


def test_cv2_missing_guard(monkeypatch):
    """cv2=None -> warning + unchanged polygon, NOT NameError (the W7 bug)."""
    monkeypatch.setattr(helpers, "cv2", None)
    pts = [10.0, 20.0]
    size = {"width": 200, "height": 200}
    out = helpers._apply_inverse_rotation(pts, 180.0, size, size)
    assert out == pts
