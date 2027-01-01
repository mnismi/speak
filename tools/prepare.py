# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy", "onnxruntime==1.32.0", "misaki", "espeakng_loader"]
# ///
"""prepare.py DIR: download the Kitten TTS 2 Pico English model (10 MB, and a 3 MB dictionary) and put
everything speak needs in DIR, as plain files that it can read piece by piece."""
import json, shutil, sys, tempfile, urllib.request
from importlib.util import find_spec
from pathlib import Path
import espeakng_loader, numpy as np, onnxruntime as ort

URL = "https://huggingface.co/KittenML/kitten-tts-2-pico/resolve/main/"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as tmp:
    def get(name):
        path = Path(tmp) / Path(name).name
        urllib.request.urlretrieve(URL + name, path)
        return path

    # the model, already optimized: that saves time and memory at every start
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    options.optimized_model_filepath = str(out / "pico.onnx")
    ort.InferenceSession(str(get("kitten_tts_2_pico_en.onnx")), options, providers=["CPUExecutionProvider"])

    for name, pack in np.load(get("voices_en.npz")).items():
        assert pack.shape == (510, 256), pack.shape
        (out / f"{name}.voice").write_bytes(pack.astype("<f4").tobytes())
    vocab = json.loads(get("vocab.json").read_text(encoding="utf-8"))
    (out / "vocab.tsv").write_text("".join(f"{c}\t{i}\n" for c, i in vocab.items()), encoding="utf-8", newline="\n")

    # pronunciations: CMUdict, misaki's dictionary over it, and the weak forms of small words
    words = {w: ipa for w, ipa in json.loads(get("g2p/cmu_misaki_us.json").read_text(encoding="utf-8")).items() if ipa}
    gold = Path(find_spec("misaki").submodule_search_locations[0]) / "data/us_gold.json"
    for w, ipa in json.loads(gold.read_text(encoding="utf-8")).items():
        ipa = ipa.get("DEFAULT") if isinstance(ipa, dict) else ipa
        if ipa:
            words[w] = ipa
    words |= {"a": "ɐ", "an": "ɐn", "the": "ðə", "to": "tə", "I": "ˌI"}
    lines = sorted((w.encode(), ipa.encode()) for w, ipa in words.items() if "\t" not in w and "\n" not in w)
    (out / "words.tsv").write_bytes(b"".join(w + b"\t" + ipa + b"\n" for w, ipa in lines))

# espeak-ng, English only, for words that are not in the dictionary
src, dst = Path(espeakng_loader.get_data_path()), out / "espeak-ng-data"
shutil.rmtree(dst, ignore_errors=True)
(dst / "lang").mkdir(parents=True)
for f in ("phondata", "phonindex", "phontab", "intonations", "en_dict"):
    shutil.copy(src / f, dst / f)
shutil.copytree(src / "lang/gmw", dst / "lang/gmw")
ending = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
prefix = "" if sys.platform == "win32" else "lib"
shutil.copy(espeakng_loader.get_library_path(), out / f"{prefix}espeak-ng{ending}")
runtime = {".dll": "onnxruntime.dll", ".dylib": "libonnxruntime*.dylib", ".so": "libonnxruntime.so.*"}[ending]
shutil.copy(next((Path(ort.__file__).parent / "capi").glob(runtime)), out / f"{prefix}onnxruntime{ending}")
