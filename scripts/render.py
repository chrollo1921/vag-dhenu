"""Render verses to audio without the web UI (handy in Colab/Kaggle notebooks and for long PDFs).

    python scripts/render.py verses.txt                       # one file per verse + the whole recitation
    python scripts/render.py book.pdf --pages 3-10 --out outputs/gita2
    python scripts/render.py verses.txt --meter anuṣṭubh --quality fast --format mp3

Writes `<out>/<NNNN>_<key>.<ext>` per verse, `<out>/<name>_full.<ext>`, `manifest.json` and
`<out>/<name>.zip`. Verses already rendered with the same text, meter and settings are reused, so
an interrupted run picks up where it stopped.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vagdhenu_app import audio as A  # noqa: E402
from vagdhenu_app import engine as E  # noqa: E402
from vagdhenu_app import text_input as T  # noqa: E402

QUALITY = {"best": 64, "good": 32, "fast": 16}
SPLIT = {"auto": T.SPLIT_AUTO, "lines": T.SPLIT_LINES, "whole": T.SPLIT_WHOLE}


def read_input(path: str, pages: str | None) -> str:
    with open(path, "rb") as f:
        data = f.read()
    if path.lower().endswith(".pdf"):
        first, last = 1, None
        if pages:
            a, _, b = pages.partition("-")
            first, last = int(a), int(b or a)
        return T.read_pdf_bytes(data, first, last)
    return T.read_text_bytes(data)


def default_backend() -> str:
    return E.available_backends(E.check_setup())[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help=".txt or .pdf file with the verses")
    ap.add_argument("--pages", help="PDF page range, e.g. 3-10 (default: all pages)")
    ap.add_argument("--out", help="output folder (default: outputs/<input name>)")
    ap.add_argument("--split", choices=SPLIT, default="auto",
                    help="auto: a verse ends at ॥ (or blank lines); lines: one verse per line; whole: one verse")
    ap.add_argument("--meter", help="use this meter for every verse instead of auto-detecting it")
    ap.add_argument("--quality", choices=QUALITY, default="best", help="best=64, good=32, fast=16 steps")
    ap.add_argument("--voice", choices=["steered", "arm-a"], default="steered")
    ap.add_argument("--backend", choices=["cuda", "cpu", "mlx"], help="default: GPU if there is one")
    ap.add_argument("--speed", type=float, default=0.90, help="pace (lower is slower)")
    ap.add_argument("--cfg", type=float, default=3.0, help="guidance strength")
    ap.add_argument("--seed", type=int, default=60)
    ap.add_argument("--gap", type=float, default=1.0, help="seconds of silence between verses")
    ap.add_argument("--format", choices=["wav", "flac", "mp3"], default="wav")
    ap.add_argument("--rerender", action="store_true", help="render again even if a verse's file exists")
    a = ap.parse_args(argv)

    verses = T.split_verses(read_input(a.input, a.pages), SPLIT[a.split])
    if not verses:
        print("✗ no Sanskrit verses found in", a.input)
        return 1

    bank = E.load_bank()
    if a.meter:
        names = E.meter_names(bank)
        if names and a.meter not in names:
            print(f"✗ unknown meter {a.meter!r}. Known meters: {', '.join(names)}")
            return 1
    name = A.slugify(os.path.splitext(os.path.basename(a.input))[0])
    out_dir = a.out or os.path.join(os.environ.get("VAGDHENU_OUTPUTS", os.path.join(E.ROOT, "outputs")), name)
    os.makedirs(out_dir, exist_ok=True)

    backend = a.backend or default_backend()
    voice_file = E.VOICES["Arm-A voice (fallback)" if a.voice == "arm-a" else "Steered voice (recommended)"]
    nfe = QUALITY[a.quality]
    settings = {"backend": backend, "voice": voice_file, "nfe": nfe, "cfg": a.cfg, "speed": a.speed,
                "seed": a.seed}

    print(f"→ {len(verses)} verse(s), backend {backend}, {nfe} steps, output {out_dir}", flush=True)
    eng = None
    records, t0, n_new = [], time.time(), 0
    for i, v in enumerate(verses, 1):
        meter, known = (a.meter, True) if a.meter else E.detect_meter(v.text, bank)
        key = A.render_key(v.text, meter, settings)
        path = os.path.join(out_dir, f"{v.index:04d}_{key}.{a.format}")
        existing = [p for p in (path, os.path.splitext(path)[0] + ".wav") if os.path.exists(p)]
        rec = {"#": v.index, "text": v.text, "meter": meter, "meter_detected": known, "file": None, "error": None}
        first_line = v.text.split("\n")[0]
        if existing and not a.rerender:
            rec["file"] = existing[0]
            print(f"  [{i}/{len(verses)}] {meter}: already rendered", flush=True)
        else:
            if eng is None:
                print("→ loading the model…", flush=True)
                eng = E.ChantEngine(backend, voice_file, nfe=nfe, cfg=a.cfg, speed=a.speed)
            ts = time.time()
            try:
                sr, au = eng.render(v.text, meter, seed=a.seed)
                rec["file"] = A.write_audio(path, au, sr)
                n_new += 1
                print(f"  [{i}/{len(verses)}] {meter}{'' if known else ' (guess)'}: {first_line[:40]}… "
                      f"{time.time() - ts:.0f}s", flush=True)
            except Exception as e:  # keep going; one bad verse shouldn't lose the rest
                rec["error"] = str(e)
                print(f"  [{i}/{len(verses)}] ✗ {e}", flush=True)
        records.append(rec)

    ok = [r for r in records if r["file"]]
    if not ok:
        print("✗ nothing was rendered")
        return 1
    clips, sr = [], E.SAMPLE_RATE
    for r in ok:
        sr, au = A.read_audio(r["file"])
        clips.append(au)
    full = A.write_audio(os.path.join(out_dir, f"{name}_full.{a.format}"), A.join(clips, sr, a.gap), sr)
    manifest = os.path.join(out_dir, "manifest.json")
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"source": os.path.basename(a.input), "settings": settings, "gap_s": a.gap,
                   "full": os.path.basename(full),
                   "verses": [{**r, "file": r["file"] and os.path.basename(r["file"])} for r in records]},
                  f, ensure_ascii=False, indent=2)
    zip_path = os.path.join(out_dir, f"{name}.zip")
    with open(zip_path, "wb") as f:
        f.write(A.zip_files([r["file"] for r in ok] + [full, manifest]))

    failed = len(records) - len(ok)
    print(f"✓ {len(ok)} verse(s) ({n_new} new) in {time.time() - t0:.0f}s"
          + (f", {failed} failed" if failed else ""))
    print("  whole recitation:", full)
    print("  everything (zip):", zip_path)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
