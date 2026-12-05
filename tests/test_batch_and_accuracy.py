"""Large-batch behaviour and accuracy floors.

Accuracy here is measured on SYNTHETIC and HAND-WRITTEN data only. The floors
are regression guards, not claims about production accuracy.
"""
import json
import time
from pathlib import Path

from voiceguard.batch import run_batch
from voiceguard.evaluate import score
from voiceguard.synth import generate

ROOT = Path(__file__).resolve().parents[1]


def test_large_batch_20k(tmp_path):
    inp, out = tmp_path / "big.jsonl", tmp_path / "big_out.jsonl"
    generate(20_000, seed=2024, out_path=inp, malformed_rate=0.01)
    t0 = time.perf_counter()
    s = run_batch(inp, out, workers=2)
    elapsed = time.perf_counter() - t0
    assert s["records_in"] == 20_000 == sum(1 for _ in out.open())
    assert s["processing_errors"] > 0 and s["audited_ok"] + s["processing_errors"] == 20_000
    # 100k calls/day needs ~1.2 calls/s on average; demand far more as a guard
    assert s["throughput_per_second"] > 200, s
    assert elapsed < 120


def test_synthetic_out_of_sample_seed(tmp_path):
    # seed never used during development
    inp, lab, out = tmp_path / "i.jsonl", tmp_path / "l.jsonl", tmp_path / "o.jsonl"
    generate(3000, seed=31337, out_path=inp, labels_path=lab)
    run_batch(inp, out, workers=2)
    ev = score(out, lab)
    assert ev["call_level"]["precision"] >= 0.99 and ev["call_level"]["recall"] >= 0.99


def test_handwritten_set_no_false_positives_and_recall_floor(tmp_path):
    out = tmp_path / "hw.jsonl"
    run_batch(ROOT / "data/handwritten_eval.jsonl", out, workers=1)
    ev = score(out, ROOT / "data/handwritten_labels.jsonl")
    assert ev["conversations_unscored"] == 0
    assert ev["call_level"]["fp"] == 0            # hard negatives must stay clean
    assert ev["call_level"]["recall"] >= 0.6      # known paraphrase misses are documented
    fps = [m for m in ev["mistakes"] if m["type"] == "false_positive"]
    assert fps == [], json.dumps(fps)