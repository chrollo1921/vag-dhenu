"""scripts/render.py end to end with a fake renderer (no model or GPU needed)."""
import importlib.util
import json
import os
import zipfile

import numpy as np

from vagdhenu_app import engine as E

ROOT = os.path.dirname(os.path.dirname(__file__))
spec = importlib.util.spec_from_file_location("render_cli", os.path.join(ROOT, "scripts", "render.py"))
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

TEXT = ("धर्मक्षेत्रे कुरुक्षेत्रे समवेता युयुत्सवः ।\nमामकाः पाण्डवाश्चैव किमकुर्वत सञ्जय ॥ १ ॥\n"
        "दृष्ट्वा तु पाण्डवानीकं व्यूढं दुर्योधनस्तदा ।\nआचार्यमुपसङ्गम्य राजा वचनमब्रवीत् ॥ २ ॥\n")


class FakeEngine:
    loads = 0
    calls = []

    def __init__(self, backend, voice_file, **kw):
        FakeEngine.loads += 1

    def render(self, text, meter, seed=60):
        FakeEngine.calls.append((text, meter))
        return 24000, (0.1 * np.sin(np.linspace(0, 400, 2400))).astype(np.float32)


def test_render_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "ChantEngine", FakeEngine)
    FakeEngine.loads, FakeEngine.calls = 0, []
    src = tmp_path / "gita.txt"
    src.write_text(TEXT, encoding="utf-8")
    out = tmp_path / "out"

    assert R.main([str(src), "--out", str(out), "--backend", "cpu", "--quality", "fast"]) == 0
    assert len(FakeEngine.calls) == 2 and FakeEngine.loads == 1
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert [v["#"] for v in m["verses"]] == [1, 2] and m["settings"]["nfe"] == 16
    assert (out / "gita_full.wav").exists()
    names = zipfile.ZipFile(out / "gita.zip").namelist()
    assert "gita_full.wav" in names and "manifest.json" in names and len(names) == 4

    # a second run reuses what is on disk and doesn't even load the model
    assert R.main([str(src), "--out", str(out), "--backend", "cpu", "--quality", "fast"]) == 0
    assert len(FakeEngine.calls) == 2 and FakeEngine.loads == 1


def test_render_cli_pdf_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "ChantEngine", FakeEngine)
    FakeEngine.calls = []
    pdf = os.path.join(ROOT, "tests", "data", "gita_sample.pdf")
    assert R.main([pdf, "--pages", "1", "--out", str(tmp_path), "--backend", "cpu"]) == 0
    assert FakeEngine.calls
