# Vāgdhenu Studio

A local [Streamlit](https://streamlit.io) app that turns Sanskrit verses from **pasted text, a `.txt` file or a PDF**
into chanted audio, using the open [Vāgdhenu](https://github.com/prathoshap/vagdhenu) Sanskrit chant TTS model
(Prof. Prathosh, IISc Bengaluru) running on your own computer.

## What it does

1. **Input**: type/paste verses, upload a `.txt`, or upload a PDF and pick a page range. Text from PDFs is
   extracted with PyMuPDF, misplaced `ि` signs and doubled vowel signs are repaired, and you can edit the result.
2. **Verses**: the text is split into verses (at `॥`, or at blank lines, or one per line), verse numbers like
   `॥ ४-७ ॥` and non-Sanskrit lines (headings, page numbers) are dropped, and each verse's **meter (chandas)
   is auto-detected**. You can untick verses, fix their text or override the meter in a table.
3. **Render**: each verse is chanted by the model, with a progress bar and time estimate. Settings: GPU/CPU,
   voice, quality (64/32/16 steps), pace, seed, guidance, silence between verses, WAV/FLAC/MP3.
4. **Results**: play each verse, play the whole recitation, download it, or download everything as a zip
   (with a `manifest.json` listing each verse, its meter and its file).

Audio is written to `outputs/<project>/`. Each verse file is keyed by its text, meter and settings, so if a
long PDF job is interrupted, rendering again only does the verses that are missing.

Any Indian script works as input (Devanagari, Kannada, Telugu, Malayalam, Tamil, Bengali, Gujarati, Gurmukhi,
Oriya, Grantha); the model's own text front end converts it.

## Requirements

- **Linux with an NVIDIA GPU** (CUDA 12.1+ driver) is the target. Upstream validated the model on Python 3.10
  with torch 2.4.1. A CPU-only install also works but takes minutes per verse.
- **Apple silicon Macs** are supported through the upstream MLX port.
- About 2 GB of disk for weights (downloaded from Hugging Face on setup).

## Install

```bash
git clone https://github.com/chrollo1921/vag-dhenu.git
cd vag-dhenu

# with conda (recommended if you use Anaconda):
conda create -n vagdhenu python=3.10 -y
conda activate vagdhenu
bash scripts/setup.sh

# or without conda: the script makes .venv/ with python3.10
bash scripts/setup.sh
```

`scripts/setup.sh` does everything:

- clones the upstream model code at a pinned, tested commit into `third_party/vagdhenu` and NVIDIA BigVGAN into
  `third_party/BigVGAN`,
- installs torch (CUDA 12.1 if `nvidia-smi` sees a GPU, else CPU; `TORCH=cpu` or `TORCH=cu121` to force),
  IndicF5 and the rest of the model stack, plus the app's own requirements,
- downloads the voice and vocoder weights into `models/`.

## Run

```bash
bash scripts/run.sh        # or: streamlit run app.py
```

Then open http://localhost:8501. The sidebar's **Setup check** shows anything that's missing. The first render
loads the model (and fetches the BigVGAN base and vocos configs from Hugging Face once), which takes a minute;
later renders reuse the loaded model.

## Run on a free cloud GPU

No NVIDIA GPU? These notebooks set everything up on a free GPU, where a verse takes seconds instead of minutes:

| | |
|---|---|
| [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/chrollo1921/vag-dhenu/blob/main/notebooks/colab.ipynb) | **Google Colab**, free T4 GPU for a few hours a session. Choose *Runtime → Change runtime type → T4 GPU* first. |
| [![Open in Kaggle](https://kaggle.com/static/images/open-in-kaggle.svg)](https://kaggle.com/kernels/welcome?src=https://github.com/chrollo1921/vag-dhenu/blob/main/notebooks/kaggle.ipynb) | **Kaggle**, about 30 free GPU hours a week. Turn on *Accelerator → GPU* and *Internet* in the notebook settings (needs a phone-verified account). |

Each notebook installs the app in a Python 3.10 environment, downloads the weights (5–8 minutes, once per
session), and then lets you either:

- **open the web app** through a temporary public `https://….trycloudflare.com` link (`scripts/serve_public.sh`;
  anyone with the link can use it while the notebook runs), or
- **render in the notebook**: paste verses or pick a `.txt`/PDF, then play the results and download a zip.

The same two scripts work on any Linux GPU machine, for example a Lightning AI Studio terminal:
`bash scripts/setup.sh`, then `bash scripts/serve_public.sh`, or render without the UI:

```bash
python scripts/render.py verses.txt                        # outputs/verses/: one file per verse, full recitation, zip
python scripts/render.py book.pdf --pages 3-10 --quality good --format mp3
python scripts/render.py --help
```

Cloud machines are wiped when the session ends, so download your audio before you close it.

## Tips

- **PDFs**: PDFs with real Unicode text work best. Scanned PDFs have no text layer: run OCR first (for example
  `ocrmypdf -l san in.pdf out.pdf`). PDFs typeset with old non-Unicode fonts extract as gibberish; the app warns when
  little of the extracted text is Indic script.
- **Meters**: detection needs a complete verse (4 pādas, or 32 syllables for anuṣṭubh). Rows marked `guess`
  fall back to vasantatilakā; pick the right meter in the table for best results. Prose works with `gadya`.
- **Speed**: "Good (32 steps)" is about twice as fast as the production setting and usually sounds close.
- Keep the browser tab open while rendering: Streamlit stops a run if you change a setting mid-run, but every
  finished verse is already saved and is reused.

## Configuration

Environment variables: `VAGDHENU_SRC`, `VAGDHENU_BIGVGAN`, `VAGDHENU_MODELS`, `VAGDHENU_HF`,
`VAGDHENU_MLX_MODEL`, `VAGDHENU_OUTPUTS` (see `vagdhenu_app/engine.py`).

## Development

```bash
pip install -r requirements-dev.txt
pytest
```

The tests cover text/PDF parsing and drive the whole UI with a fake renderer, so they run without the model.

## Credits and licences

- Model, text front end and reference chants: [prathoshap/vagdhenu](https://github.com/prathoshap/vagdhenu)
  (Apache-2.0), weights at [huggingface.co/prathoshap/vagdhenu](https://huggingface.co/prathoshap/vagdhenu).
  Built on AI4Bharat IndicF5 (MIT), F5-TTS and NVIDIA BigVGAN-v2 (see their licences).
- The voice is the upstream author's own. Per the model card, use it for recitation, study and accessibility,
  and do not use it to impersonate anyone.
- PyMuPDF is AGPL-licensed.
