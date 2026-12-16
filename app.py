"""Vāgdhenu Studio — chant Sanskrit verses from text or PDF with the Vāgdhenu model, locally.

    streamlit run app.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time

import pandas as pd
import streamlit as st

from vagdhenu_app import audio as A
from vagdhenu_app import engine as E
from vagdhenu_app import text_input as T

OUTPUT_ROOT = os.environ.get("VAGDHENU_OUTPUTS", os.path.join(E.ROOT, "outputs"))
QUALITY = {  # label -> flow-matching steps (NFE). Upstream production uses 64.
    "Best (64 steps, production)": 64,
    "Good (32 steps, ~2x faster)": 32,
    "Draft (16 steps, ~4x faster)": 16,
}
SPLIT_LABELS = {
    "Auto: a verse ends at ॥ (blank lines if there is no ॥)": T.SPLIT_AUTO,
    "Every line is a verse": T.SPLIT_LINES,
    "Whole text is one verse": T.SPLIT_WHOLE,
}
SAMPLE = """वसुदेवसुतं देवं कंसचाणूरमर्दनम् ।
देवकीपरमानन्दं कृष्णं वन्दे जगद्गुरुम् ॥ १ ॥

शुक्लाम्बरधरं विष्णुं शशिवर्णं चतुर्भुजम् ।
प्रसन्नवदनं ध्यायेत् सर्वविघ्नोपशान्तये ॥ २ ॥

या कुन्देन्दुतुषारहारधवला या शुभ्रवस्त्रावृता
या वीणावरदण्डमण्डितकरा या श्वेतपद्मासना ।
या ब्रह्माच्युतशङ्करप्रभृतिभिर्देवैः सदा वन्दिता
सा मां पातु सरस्वती भगवती निःशेषजाड्यापहा ॥ ३ ॥
"""

st.set_page_config(page_title="Vāgdhenu Studio", page_icon="🪔", layout="wide")

ss = st.session_state
ss.setdefault("source_text", "")
ss.setdefault("source_name", "my_chant")
ss.setdefault("verses", None)  # DataFrame
ss.setdefault("results", {})
ss.setdefault("split_id", 0)
ss.setdefault("pdf_info", None)


# ── cached resources ───────────────────────────────────────────────────────────────────────
@st.cache_data(show_spinner=False)
def setup_status():
    return E.check_setup()


@st.cache_data(show_spinner=False)
def bank():
    return E.load_bank()


@st.cache_resource(show_spinner=False, max_entries=1)
def get_engine(backend: str, voice_file: str) -> E.ChantEngine:
    return E.ChantEngine(backend=backend, voice_file=voice_file)


# ── callbacks ──────────────────────────────────────────────────────────────────────────────
def _load_sample():
    ss.source_text = SAMPLE
    ss.source_name = "sample_stotras"
    ss.verses = None


def _clear():
    ss.source_text = ""
    ss.verses = None
    ss.results = {}


def _use_file(text: str, name: str):
    ss.source_text = text
    ss.source_name = A.slugify(os.path.splitext(name)[0])
    ss.verses = None


def _split(mode: str):
    verses = T.split_verses(ss.source_text, mode)
    b = bank()
    rows = []
    for v in verses:
        meter, ok = E.detect_meter(v.text, b)
        rows.append({
            "Render": True,
            "#": v.index,
            "Verse": v.text.replace("\n", " "),
            "Meter": meter,
            "Auto-detected": "yes" if ok else "guess",
            "Syllables": v.aksharas,
        })
    ss.verses = pd.DataFrame(rows, columns=["Render", "#", "Verse", "Meter", "Auto-detected", "Syllables"])
    ss.results = {}
    ss.split_id += 1  # fresh table editor, so old edits don't leak onto the new verses


# ── sidebar: setup + settings ──────────────────────────────────────────────────────────────
status = setup_status()
meters = E.meter_names(bank()) or [E.FALLBACK_METER]

with st.sidebar:
    st.header("⚙️ Voice settings")
    backends = E.available_backends(status)
    labels = {"cuda": f"NVIDIA GPU ({status.gpu_name or 'CUDA'})", "cpu": "CPU (very slow)",
              "mlx": "Apple silicon (MLX)"}
    backend = st.selectbox("Run on", backends, format_func=lambda b: labels.get(b, b))
    if backend == "cpu":
        st.caption("CPU works but a single verse can take several minutes. Use Draft quality to test.")
    voice_label = st.selectbox("Voice", list(E.VOICES), disabled=backend == "mlx")
    quality = st.selectbox("Quality", list(QUALITY))
    speed = st.slider("Pace", 0.70, 1.20, 0.90, 0.05,
                      help="Upstream renders at 0.90. Lower is slower chanting.")
    seed = st.number_input("Seed", 0, 10_000, 60, help="Change it for a different take of the same verse.")
    with st.expander("More", expanded=False):
        cfg = st.slider("Guidance (CFG)", 1.0, 5.0, 3.0, 0.5, help="Upstream production value is 3.0.")
        gap = st.slider("Silence between verses (s)", 0.0, 5.0, 1.2, 0.1)
        fmt = st.selectbox("File format", list(A.FORMATS))
        rerender = st.checkbox("Re-render verses that already have audio", value=False,
                               help="Off: verses rendered before with the same settings are reused, so "
                                    "an interrupted long job picks up where it stopped.")

    st.divider()
    with st.expander("🩺 Setup check", expanded=not status.ready):
        if status.ready:
            st.success("Model code is installed.")
        for p in status.problems():
            st.warning(p)
        st.caption(f"Upstream code: `{E.UPSTREAM_SRC}`  \nWeights: `{E.MODELS_DIR}`  \n"
                   f"Outputs: `{OUTPUT_ROOT}`")
        if st.button("Check again"):
            setup_status.clear()
            bank.clear()
            st.rerun()

# ── header ─────────────────────────────────────────────────────────────────────────────────
st.title("🪔 Vāgdhenu Studio")
st.write("Turn Sanskrit verses from **text or a PDF** into chanted audio with the "
         "[Vāgdhenu](https://github.com/prathoshap/vagdhenu) model, running on this computer.")

# ── 1. input ───────────────────────────────────────────────────────────────────────────────
st.subheader("1 · Add your text")
tab_paste, tab_file = st.tabs(["✍️ Type or paste", "📄 Upload a file (.txt / .pdf)"])

with tab_paste:
    c1, c2, _ = st.columns([1, 1, 4])
    c1.button("Load sample verses", on_click=_load_sample)
    c2.button("Clear", on_click=_clear)
    st.caption("Any Indian script works (Devanagari, Kannada, Telugu, …). End each verse with ॥; "
               "put each pāda on its own line or separate pādas with ।. Verse numbers like ॥ १२ ॥ are removed.")

with tab_file:
    up = st.file_uploader("Text or PDF file", type=["txt", "md", "text", "pdf"])
    if up is not None:
        data = up.getvalue()
        if up.name.lower().endswith(".pdf"):
            try:
                n_pages = T.pdf_page_count(data)
            except Exception as e:
                st.error(f"Could not open this PDF: {e}")
                n_pages = 0
            if n_pages:
                c1, c2 = st.columns(2)
                first = c1.number_input("From page", 1, n_pages, 1)
                last = c2.number_input("To page", 1, n_pages, n_pages)
                fix_i = st.checkbox("Repair misplaced ि vowel signs (a common PDF problem)", value=True)
                if st.button(f"Extract text from pages {first}–{last}", type="primary"):
                    with st.spinner("Reading PDF…"):
                        text = T.read_pdf_bytes(data, int(first), int(last))
                        if fix_i:
                            text = T.fix_i_matra_order(text)
                    ratio = T.indic_ratio(text)
                    if not text.strip():
                        st.error("This PDF has no text layer (it is probably scanned). Run OCR on it first "
                                 "(for example `ocrmypdf -l san in.pdf out.pdf`) or paste the text.")
                    else:
                        _use_file(text, up.name)
                        ss.pdf_info = (up.name, ratio)
                        st.rerun()
        else:
            if st.button("Use this file", type="primary"):
                _use_file(T.read_text_bytes(data), up.name)
                ss.pdf_info = None
                st.rerun()

    if ss.pdf_info:
        name, ratio = ss.pdf_info
        if ratio < 0.5:
            st.warning(f"Only {ratio:.0%} of the text extracted from **{name}** is Indic script. The PDF may use a "
                       "legacy font, so the text can be garbled. Check it below before rendering.")
        else:
            st.success(f"Extracted text from **{name}**. Check it below; you can edit it.")

st.text_area("Text to chant (editable)", key="source_text", height=260,
             placeholder="Paste Sanskrit verses here, or load a file above…")

# ── 2. verses ──────────────────────────────────────────────────────────────────────────────
st.subheader("2 · Check the verses")
c1, c2 = st.columns([3, 1])
split_label = c1.selectbox("How to split the text", list(SPLIT_LABELS))
c2.write("")
c2.button("Split into verses", type="primary", disabled=not ss.source_text.strip(),
          on_click=_split, args=(SPLIT_LABELS[split_label],), width="stretch")

if ss.verses is not None and ss.verses.empty:
    st.warning("No Sanskrit verses found in the text. Check that it contains Indic script.")
elif ss.verses is not None:
    st.caption("Untick verses you don't want, fix the text, or change the meter. The meter picks the reference "
               "chant style; ‘guess’ means it couldn't be detected and a general-purpose meter was chosen.")
    edited = st.data_editor(
        ss.verses,
        key=f"verse_editor_{ss.split_id}",
        hide_index=True,
        width="stretch",
        num_rows="dynamic",
        column_config={
            "Render": st.column_config.CheckboxColumn(width="small"),
            "#": st.column_config.NumberColumn(width="small", disabled=True),
            "Verse": st.column_config.TextColumn(width="large", required=True),
            "Meter": st.column_config.SelectboxColumn(options=meters, required=True),
            "Auto-detected": st.column_config.TextColumn(width="small", disabled=True),
            "Syllables": st.column_config.NumberColumn(width="small", disabled=True),
        },
    )
    long_rows = edited[edited["Syllables"].fillna(0) > T.MAX_AKSHARAS_PER_VERSE]
    if not long_rows.empty:
        st.info(f"{len(long_rows)} verse(s) have more than {T.MAX_AKSHARAS_PER_VERSE} syllables; they may be "
                "two verses joined together. They will still render, pāda by pāda.")

    # ── 3. render ──────────────────────────────────────────────────────────────────────────
    st.subheader("3 · Render")
    todo = edited[edited["Render"].fillna(False) & edited["Verse"].fillna("").str.strip().astype(bool)]
    c1, c2 = st.columns([3, 1])
    project = A.slugify(c1.text_input("Project name (output folder)", value=ss.source_name))
    out_dir = os.path.join(OUTPUT_ROOT, project)
    c2.write("")
    go = c2.button(f"🎧 Render {len(todo)} verse(s)", type="primary", disabled=todo.empty or not status.ready,
                   width="stretch")
    if not status.ready:
        st.warning("The model isn't installed yet. See **Setup check** in the sidebar.")
    st.caption(f"Audio is saved to `{out_dir}`. Keep this tab open while it renders; changing settings "
               "mid-run stops it, but finished verses are kept and reused.")

    if go:
        nfe = QUALITY[quality]
        voice_file = E.VOICES[voice_label]
        settings = {"backend": backend, "voice": voice_file, "nfe": nfe, "cfg": cfg, "speed": speed,
                    "seed": int(seed)}
        ext = A.FORMATS[fmt]
        try:
            with st.spinner("Loading the model (first time downloads ~1.5 GB of weights)…"):
                eng = get_engine(backend, voice_file)
                eng.set_params(nfe, cfg, speed)
        except Exception as e:
            st.error(f"Could not load the model: {e}")
            st.stop()

        os.makedirs(out_dir, exist_ok=True)
        results, bar, msg = [], st.progress(0.0), st.empty()
        t0, n_new = time.time(), 0
        rows = list(todo.itertuples(index=False))
        for i, row in enumerate(rows):
            text, meter = str(row.Verse).strip(), str(row.Meter)
            key = A.render_key(text, meter, settings)
            num = int(row[1]) if pd.notna(row[1]) else i + 1
            path = os.path.join(out_dir, f"{num:04d}_{key}.{ext}")
            existing = [p for p in (path, os.path.splitext(path)[0] + ".wav") if os.path.exists(p)]
            eta = ""
            if n_new:
                per = (time.time() - t0) / n_new
                eta = f" · about {dt.timedelta(seconds=int(per * (len(rows) - i)))} left"
            msg.write(f"Verse {i + 1} of {len(rows)} ({meter}){eta}")
            rec = {"#": num, "text": text, "meter": meter, "path": None, "error": None}
            if existing and not rerender:
                rec["path"] = existing[0]
            else:
                try:
                    sr, au = eng.render(text, meter, seed=int(seed))
                    rec["path"] = A.write_audio(path, au, sr)
                    n_new += 1
                except Exception as e:
                    rec["error"] = str(e)
            results.append(rec)
            bar.progress((i + 1) / len(rows))

        ok = [r for r in results if r["path"]]
        if ok:
            clips, sr = [], E.SAMPLE_RATE
            for r in ok:
                sr, a = A.read_audio(r["path"])
                clips.append(a)
            full = A.join(clips, sr, gap)
            full_path = A.write_audio(os.path.join(out_dir, f"{project}_full.{ext}"), full, sr)
            manifest = {"project": project, "settings": settings, "gap_s": gap,
                        "created": dt.datetime.now().isoformat(timespec="seconds"),
                        "verses": [{**r, "file": os.path.basename(r["path"]) if r["path"] else None}
                                   for r in results]}
            with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)
            ss.results = {"items": results, "full": full_path, "dir": out_dir, "project": project}
        else:
            ss.results = {"items": results, "full": None, "dir": out_dir, "project": project}
        took = dt.timedelta(seconds=int(time.time() - t0))
        msg.write(f"Done in {took}: {len(ok)} of {len(rows)} verses ({n_new} newly rendered).")

# ── 4. results ─────────────────────────────────────────────────────────────────────────────
res = ss.results
if res and res.get("items"):
    st.subheader("4 · Listen and download")
    errors = [r for r in res["items"] if r["error"]]
    if errors:
        with st.expander(f"⚠️ {len(errors)} verse(s) failed", expanded=True):
            for r in errors:
                st.write(f"**#{r['#']}** {r['text']}")
                st.code(r["error"])
    if res.get("full") and os.path.exists(res["full"]):
        st.markdown("**Whole recitation**")
        st.audio(res["full"])
        files = [r["path"] for r in res["items"] if r["path"]]
        c1, c2 = st.columns(2)
        with open(res["full"], "rb") as f:
            c1.download_button("⬇️ Download whole recitation", f.read(), file_name=os.path.basename(res["full"]),
                               width="stretch")
        manifest = os.path.join(res["dir"], "manifest.json")
        c2.download_button("⬇️ Download all verses (.zip)",
                           A.zip_files(files + [res["full"]] + ([manifest] if os.path.exists(manifest) else [])),
                           file_name=f"{res['project']}.zip", mime="application/zip", width="stretch")
    st.markdown("**Verse by verse**")
    for r in res["items"]:
        if not r["path"]:
            continue
        c1, c2 = st.columns([2, 3])
        c1.markdown(f"**#{r['#']}** · _{r['meter']}_  \n{r['text']}")
        c2.audio(r["path"])
