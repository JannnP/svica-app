"""Offline translation to English (German, French, Italian), free and private.

Uses Argos Translate's model packages, but only the two small libraries needed to run them
(ctranslate2 + sentencepiece) instead of the whole argostranslate/stanza/torch stack.
The models are downloaded once into data/models/; after that nothing is sent anywhere.
Every translated text is stored in the 'translations' table, so it is translated only once.
If the models or libraries are missing, everything still works and shows the original text.

Download from the command line:  .venv\\Scripts\\python -m modules.jobs.translate
"""
from __future__ import annotations

import hashlib
import io
import re
import shutil
import sqlite3
import sys
import threading
import zipfile
from pathlib import Path
from typing import Callable, Iterable

from core.db import ROOT

MODELS_DIR = ROOT / "data" / "models"
LANGS = ("de", "fr", "it")
NAMES = {"de": "German", "fr": "French", "it": "Italian"}
# Argos package index: https://github.com/argosopentech/argospm-index (index.json)
PACKAGES = {
    "de": "https://argos-net.com/v1/translate-de_en-1_3.argosmodel",
    "fr": "https://argos-net.com/v1/translate-fr_en-1_9.argosmodel",
    "it": "https://argos-net.com/v1/translate-it_en-1_0.argosmodel",
}
BEAM_SIZE = 2           # 1 = fastest; Argos itself uses 4
MAX_CHARS = 20000       # longest text translated in one go (full ads are cut at this length anyway)

_lock = threading.Lock()
_translators: dict[str, tuple] = {}
status = {"state": "idle", "message": ""}   # download progress, shown on the Filters page


# ---------------------------------------------------------------- models

def model_dir(lang: str) -> Path:
    return MODELS_DIR / f"{lang}_en"


def installed(lang: str) -> bool:
    d = model_dir(lang)
    return (d / "model" / "model.bin").exists() and (d / "sentencepiece.model").exists()


def installed_langs() -> list[str]:
    return [l for l in LANGS if installed(l)]


def libraries_ok() -> bool:
    try:
        import ctranslate2  # noqa: F401
        import sentencepiece  # noqa: F401
        return True
    except ImportError:
        return False


def available(lang: str | None) -> bool:
    return bool(lang) and lang in LANGS and installed(lang) and libraries_ok()


def models_size_mb() -> float:
    if not MODELS_DIR.exists():
        return 0.0
    return sum(f.stat().st_size for f in MODELS_DIR.rglob("*") if f.is_file()) / 1e6


def download(langs: Iterable[str] = LANGS, progress: Callable[[str], None] = print) -> list[str]:
    """Download and unpack the model packages that are not installed yet. Returns the languages now installed."""
    import requests

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for lang in langs:
        if installed(lang):
            progress(f"{NAMES[lang]}: already installed")
            continue
        url = PACKAGES[lang]
        progress(f"{NAMES[lang]}: downloading {url}")
        buf = io.BytesIO()
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            done = 0
            for chunk in r.iter_content(1 << 20):
                buf.write(chunk)
                done += len(chunk)
                if total:
                    progress(f"{NAMES[lang]}: {done * 100 // total}% of {total // 1_000_000} MB")
        target = model_dir(lang)
        tmp = target.with_name(target.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(buf) as z:
            for info in z.infolist():
                parts = Path(info.filename).parts
                # keep only <package>/model/* and <package>/sentencepiece.model (not the stanza sentence splitter)
                if len(parts) < 2 or info.is_dir():
                    continue
                rel = Path(*parts[1:])
                if rel.parts[0] != "model" and rel.name != "sentencepiece.model":
                    continue
                out = tmp / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        shutil.rmtree(target, ignore_errors=True)
        tmp.rename(target)
        progress(f"{NAMES[lang]}: installed")
    return installed_langs()


def download_in_background(langs: Iterable[str] = LANGS) -> bool:
    """Start a download thread (for the Filters page button). False if one is already running."""
    if status["state"] == "running":
        return False

    def run():
        status.update(state="running", message="Starting…")
        try:
            got = download(langs, progress=lambda m: status.update(message=m))
            status.update(state="done", message=f"Installed: {', '.join(NAMES[l] for l in got) or 'none'} "
                                                f"({models_size_mb():.0f} MB). Press 'Re-check all ads' to translate titles.")
        except Exception as exc:  # noqa: BLE001 - shown to the user; the app keeps working without translation
            status.update(state="error", message=f"Download failed: {type(exc).__name__}: {exc}"[:300])

    threading.Thread(target=run, daemon=True).start()
    return True


# ---------------------------------------------------------------- translating

def _translator(lang: str):
    if lang not in _translators:
        import ctranslate2
        import sentencepiece

        d = model_dir(lang)
        _translators[lang] = (ctranslate2.Translator(str(d / "model"), device="cpu", inter_threads=1),
                              sentencepiece.SentencePieceProcessor(model_file=str(d / "sentencepiece.model")))
    return _translators[lang]


SENTENCE_END = re.compile(r"(?<=[.!?;:])\s+")


def _sentences(line: str) -> list[str]:
    return [s for s in SENTENCE_END.split(line) if s.strip()]


def translate_many(texts: list[str], lang: str) -> list[str]:
    """Translate texts (no cache). Keeps line breaks; each sentence is translated on its own."""
    if not texts:
        return []
    with _lock:
        model, sp = _translator(lang)
        plan, pieces = [], []           # plan[i] = list of lines, each a list of piece indexes (or None for blank)
        for text in texts:
            lines = []
            for line in (text or "")[:MAX_CHARS].split("\n"):
                idx = []
                for sent in _sentences(line.strip()):
                    idx.append(len(pieces))
                    pieces.append(sp.encode(sent[:1000], out_type=str))
                lines.append(idx)
            plan.append(lines)
        out = []
        if pieces:
            results = model.translate_batch(pieces, beam_size=BEAM_SIZE, max_batch_size=32, replace_unknowns=True,
                                            max_decoding_length=256)
            # some models return joined pieces ("for▁hotels"): turn every piece separator into a space
            out = [re.sub(r"\s+", " ", sp.decode(r.hypotheses[0]).replace("▁", " ")).strip() for r in results]
        return ["\n".join(" ".join(out[i] for i in line) for line in lines).strip() for lines in plan]


# ---------------------------------------------------------------- cache

def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS translations (hash TEXT NOT NULL, lang TEXT NOT NULL, text_en TEXT NOT NULL,"
                 " PRIMARY KEY (hash, lang))")
    conn.commit()


def _hash(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()


def cached(conn: sqlite3.Connection, texts: Iterable[str], lang: str) -> dict[str, str]:
    """Translations already in the cache (never translates). text -> English."""
    texts = [t for t in set(texts) if t and t.strip()]
    if not texts or lang not in LANGS:
        return {}
    init_db(conn)
    by_hash = {_hash(t): t for t in texts}
    out = {}
    keys = list(by_hash)
    for i in range(0, len(keys), 500):
        part = keys[i:i + 500]
        rows = conn.execute(f"SELECT hash, text_en FROM translations WHERE lang = ? AND hash IN ({','.join('?' * len(part))})",
                            [lang, *part]).fetchall()
        out.update({by_hash[h]: en for h, en in rows})
    return out


GLOSSARY_FILE = Path(__file__).resolve().parent / "glossary.json"
GENDER = re.compile(r"\s*\((?:[mwfhdxa]\s*/\s*)+[mwfhdxa]\)|\b[mwfhd](?:/[mwfhdx]){1,3}\b", re.I)
GENDER_SUFFIX = re.compile(r"(\w)[:*_/]-?inn?en\b|(\w)[:*_/]-?in\b")


def _glossary() -> dict:
    try:
        import json

        d = json.loads(GLOSSARY_FILE.read_text(encoding="utf-8"))
        return {"titles": {k.lower(): v for k, v in d.get("titles", {}).items()},
                "words": {k.lower(): v for k, v in d.get("words", {}).items()}}
    except (OSError, ValueError):
        return {"titles": {}, "words": {}}


def clean_for_model(text: str) -> str:
    """Gender markers ("Verkaufsberater:in", "(m/w/d)", "H/F") and tight slashes confuse the models."""
    if "\n" in text or len(text) > 200:
        return text
    t = GENDER.sub("", text)
    t = GENDER_SUFFIX.sub(lambda m: m.group(1) or m.group(2), t)
    t = re.sub(r"(?<=\w)\s*/\s*(?=\w)", " / ", t)
    return re.sub(r"\s+", " ", t).strip(" -–")


def _polish(original: str, cleaned: str, en: str, glossary: dict) -> str:
    """Whole-title glossary first, then replace words the model left untranslated."""
    hit = glossary["titles"].get(cleaned.lower().strip()) or glossary["words"].get(cleaned.lower().strip())
    if hit:  # one known job word ("Polisseur") is safer from the glossary than from the model ("Policeman")
        return hit
    hit = glossary["titles"].get(en.lower().strip())
    if hit:
        return hit
    return re.sub(r"[\wäöüéèàçâêîôûß'-]+", lambda m: glossary["words"].get(m.group(0).lower(), m.group(0)), en)


def translate(conn: sqlite3.Connection, texts: Iterable[str], lang: str) -> dict[str, str]:
    """Translate (using and filling the cache). Returns {} for languages that are not installed.
    Short texts the model returns unchanged are tried with the other installed models (a German title on a
    French ad), then polished with the job-word glossary."""
    texts = [t for t in dict.fromkeys(texts) if t and t.strip()]
    if not texts or not available(lang):
        return cached(conn, texts, lang)
    have = cached(conn, texts, lang)
    missing = [t for t in texts if t not in have]
    if missing:
        glossary = _glossary()
        cleaned = [clean_for_model(t) for t in missing]
        results = translate_many(cleaned, lang)
        for other in (l for l in LANGS if l != lang and available(l)):
            redo = [i for i, (c, en) in enumerate(zip(cleaned, results)) if len(c) <= 200 and en.strip().lower() == c.strip().lower()]
            if not redo:
                break
            for i, en in zip(redo, translate_many([cleaned[i] for i in redo], other)):
                if en.strip().lower() != cleaned[i].strip().lower():
                    results[i] = en
        for t, c, en in zip(missing, cleaned, results):
            en = _polish(t, c, en, glossary) if len(c) <= 200 else en
            have[t] = en
            conn.execute("INSERT OR REPLACE INTO translations (hash, lang, text_en) VALUES (?,?,?)", (_hash(t), lang, en))
        conn.commit()
    return have


# Chips are either written by the app (English), or an English label around words quoted from the ad,
# or a plain quote. Only the quoted words are translated; the label stays as it is.
APP_PHRASES = ("Not clearly", "Ad is in", "Preview only", "Job-Room", "[", "Scam", "Ad is written")
LABELS = ("Skilled role: ", "Entry-level job: ", "German level not stated: ")
SUFFIX = re.compile(r"^(.*?)( \((?:you have this|a plus, not a must|asks for: .*)\))$", re.S)


def chip_parts(phrase: str) -> tuple[str, str, str] | None:
    """(label before, quoted words, label after); None if the chip has no words from the ad."""
    if phrase.startswith(APP_PHRASES):
        return None
    pre = next((l for l in LABELS if phrase.startswith(l)), "")
    rest = phrase[len(pre):]
    m = SUFFIX.match(rest)
    quote, post = (m.group(1), m.group(2)) if m else (rest, "")
    return (pre, quote, post) if quote.strip() else None


def is_quote(phrase: str) -> bool:
    return chip_parts(phrase) is not None


def text_lang(text: str, ad_lang: str | None) -> str | None:
    """Language to translate a bit of an ad from: the ad's language, or (for ads detected as English that still
    contain German/French words) the bit's own language."""
    if ad_lang in LANGS:
        return ad_lang
    from modules.jobs.matcher import detect_language  # a pure helper; the matcher itself never translates

    lang = detect_language(text)
    return lang if lang in LANGS else None


def listing_texts(title: str, reasons: list) -> list[str]:
    """The short bits of one ad that are translated at scan time: its title and the words quoted in chips."""
    phrases = [r["phrase"] if isinstance(r, dict) else r.phrase for r in reasons]
    return [title] + [parts[1] for p in phrases if (parts := chip_parts(p))]


def english_chip(phrase: str, en: dict[str, str]) -> str | None:
    """The chip in English, using translations from `en` (quoted words -> English). None if nothing changes."""
    parts = chip_parts(phrase)
    if not parts:
        return None
    pre, quote, post = parts
    t = en.get(quote)
    if not t or t.strip().lower() == quote.strip().lower():
        return None
    return f"{pre}{t}{post}"


if __name__ == "__main__":
    print(f"Installing translation models into {MODELS_DIR}")
    if not libraries_ok():
        print("ctranslate2 / sentencepiece are missing: run .venv\\Scripts\\python -m pip install -r requirements.txt")
        sys.exit(1)
    last = [""]

    def show(msg):
        if msg.split(":")[0] != last[0].split(":")[0] or msg.endswith(("installed", "0%")) or "%" not in msg:
            print(msg)
        last[0] = msg

    download(progress=show)
    print(f"Done: {models_size_mb():.0f} MB in {MODELS_DIR}")
