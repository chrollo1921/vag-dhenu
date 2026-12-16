"""Drive the Streamlit UI end to end with a fake renderer (no model or GPU needed)."""
import os

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from vagdhenu_app import engine as E

APP = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.py")


class FakeEngine:
    calls = []

    def __init__(self, backend="cpu", voice_file=None, **kw):
        pass

    def set_params(self, nfe, cfg, speed):
        pass

    def render(self, text, meter, seed=60):
        FakeEngine.calls.append((text, meter))
        return 24000, (0.1 * np.sin(np.linspace(0, 400, 24000))).astype(np.float32)


@pytest.fixture
def app(tmp_path, monkeypatch):
    ready = E.SetupStatus(upstream=True, bigvgan=True, torch=True, f5_tts=True)
    monkeypatch.setattr(E, "check_setup", lambda: ready)
    monkeypatch.setattr(E, "ChantEngine", FakeEngine)
    monkeypatch.setenv("VAGDHENU_OUTPUTS", str(tmp_path))
    FakeEngine.calls = []
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def _button(at, label):
    return next(b for b in at.button if b.label.startswith(label))


def test_sample_split_render(app, tmp_path):
    _button(app, "Load sample verses").click().run()
    assert "वसुदेवसुतं" in app.text_area[0].value
    _button(app, "Split into verses").click().run()
    assert not app.exception
    _button(app, "🎧 Render 3").click().run()
    assert not app.exception, app.exception
    assert len(FakeEngine.calls) == 3
    if os.path.exists(os.path.join(E.UPSTREAM_SRC, "chant_text.py")):  # meter detection needs upstream code
        meters = [m for _, m in FakeEngine.calls]
        assert meters[0] == "anuṣṭubh" and meters[2] == "śārdūlavikrīḍita"
    out = tmp_path / "sample_stotras"
    names = sorted(os.listdir(out))
    assert "manifest.json" in names and "sample_stotras_full.wav" in names
    assert sum(n.endswith(".wav") for n in names) == 4

    # second run reuses the files on disk
    _button(app, "🎧 Render 3").click().run()
    assert len(FakeEngine.calls) == 3
