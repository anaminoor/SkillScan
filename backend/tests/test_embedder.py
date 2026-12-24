"""The ONNX embedder: pooling, normalisation, batching and order, with a fake model and tokenizer
(the real model is never loaded in tests). And: nothing the app runs imports torch."""
import ast
import re
import json
from types import SimpleNamespace

import numpy as np
import pytest

from backend import config, embedder

RUNTIME = [p for p in (config.ROOT / "backend").rglob("*.py")
           if "tests" not in p.parts and p.name != "export_onnx.py"]
HEAVY = {"torch", "transformers", "sentence_transformers"}


class FakeTokenizer:
    """One token per word, padded to the batch's longest text, like the real one."""

    def encode_batch(self, texts):
        ids = [[len(w) for w in t.split()] or [1] for t in texts]
        width = max(map(len, ids))
        return [SimpleNamespace(ids=i + [0] * (width - len(i)), attention_mask=[1] * len(i) + [0] * (width - len(i)),
                                type_ids=[0] * width) for i in ids]


class FakeSession:
    """Token vectors are [id, 1, 0, ...]; padding tokens get a huge vector that pooling must ignore."""

    def __init__(self):
        self.batches = []

    def run(self, outputs, feed):
        assert outputs == ["last_hidden_state"] and set(feed) == {"input_ids", "attention_mask", "token_type_ids"}
        ids, mask = feed["input_ids"], feed["attention_mask"]
        self.batches.append(len(ids))
        hidden = np.zeros(ids.shape + (4,), dtype=np.float32)
        hidden[..., 0], hidden[..., 1] = ids, 1
        hidden[mask == 0] = 1e6
        return [hidden]


def fake_embedder():
    e = object.__new__(embedder.OnnxEmbedder)
    e.tokenizer, e.session = FakeTokenizer(), FakeSession()
    e.inputs = {"input_ids", "attention_mask", "token_type_ids"}
    return e


def expected(text):
    lengths = [len(w) for w in text.split()]
    v = np.array([np.mean(lengths), 1, 0, 0])
    return v / np.linalg.norm(v)


def test_mean_pooling_skips_padding_and_vectors_are_unit_length():
    texts = ["a bb ccc dddd", "zz", "one two"]
    out = fake_embedder().encode(texts)
    assert out.shape == (3, 4)
    np.testing.assert_allclose(np.linalg.norm(out, axis=1), 1, rtol=1e-6)
    for row, text in zip(out, texts):
        np.testing.assert_allclose(row, expected(text), rtol=1e-6)


def test_batches_keep_the_input_order_and_do_not_change_results(monkeypatch):
    texts = [" ".join("w" * (i % 7 + 1) for _ in range(i % 5 + 1)) for i in range(21)]
    whole = fake_embedder().encode(texts)
    monkeypatch.setattr(embedder, "BATCH", 4)
    e = fake_embedder()
    split = e.encode(texts)
    assert e.session.batches == [4, 4, 4, 4, 4, 1]
    np.testing.assert_allclose(split, whole, rtol=1e-6)
    for row, text in zip(split, texts):
        np.testing.assert_allclose(row, expected(text), rtol=1e-6)


def test_no_texts_gives_no_rows():
    e = fake_embedder()
    assert fake_embedder().encode([]).shape == (0, 384) and e.session.batches == []


def test_a_missing_or_different_model_is_a_clear_error(tmp_path):
    with pytest.raises(embedder.ModelMissing, match="export_onnx.py"):
        embedder.OnnxEmbedder(tmp_path, "all-MiniLM-L6-v2")
    (tmp_path / "manifest.json").write_text(json.dumps({"model": "other-model"}), encoding="utf-8")
    with pytest.raises(embedder.ModelMissing, match="other-model"):
        embedder.OnnxEmbedder(tmp_path, "all-MiniLM-L6-v2")


@pytest.mark.parametrize("path", RUNTIME, ids=lambda p: p.relative_to(config.ROOT).as_posix())
def test_the_app_never_imports_torch(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        assert not {n.split(".")[0] for n in names} & HEAVY, f"{path.name} imports {names}"


def test_runtime_requirements_have_no_torch_and_export_ones_do():
    def names(file):
        lines = (config.ROOT / file).read_text(encoding="utf-8").splitlines()
        return {line.split(">")[0].split("=")[0].split("[")[0].strip().lower()
                for line in lines if line.strip() and not line.startswith("#")}

    runtime = names("requirements.txt")
    assert {"onnxruntime", "tokenizers", "numpy"} <= runtime
    assert not runtime & {"torch", "transformers", "sentence-transformers"}
    assert {"torch", "transformers", "onnx"} <= names("requirements-export.txt")


def test_every_requirement_is_pinned_and_test_tools_stay_out_of_the_app():
    def lines(file):
        return [line.strip() for line in (config.ROOT / file).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")]

    for file in ("requirements.txt", "requirements-dev.txt", "requirements-export.txt"):
        for line in lines(file):
            assert line == "-r requirements.txt" or re.fullmatch(r"[A-Za-z0-9_.-]+(\[[a-z,]+\])?==[0-9][0-9A-Za-z.+-]*", line), \
                f"{file}: {line}"
    runtime = {line.split("==")[0].split("[")[0].lower() for line in lines("requirements.txt")}
    dev = lines("requirements-dev.txt")
    assert "-r requirements.txt" in dev and {"pytest", "pyyaml"} <= {d.split("==")[0].lower() for d in dev}
    assert not runtime & {"pytest", "pyyaml"}
    # The export's shared packages match the app's, so the ONNX model is checked with the same runtime.
    export = dict(line.split("==") for line in lines("requirements-export.txt"))
    pinned = {line.split("==")[0].split("[")[0]: line.split("==")[1] for line in lines("requirements.txt")}
    assert all(export[name] == pinned[name] for name in ("onnxruntime", "tokenizers", "numpy"))
