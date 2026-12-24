"""Sentence embeddings with ONNX Runtime: all-MiniLM-L6-v2 without torch or sentence-transformers.

It does what sentence-transformers does for this model, step for step:
- the model's own tokenizer (tokenizer.json: BERT WordPiece, lower case), [CLS] ... [SEP],
  cut to 256 tokens (sentence_bert_config.json's max_seq_length);
- the transformer, exported to ONNX by backend/scripts/export_onnx.py from the same weights;
- mean pooling over the real tokens (the attention mask), then L2 normalisation.

The model folder (config.EMBEDDING_MODEL_DIR) holds model.onnx, tokenizer.json and
manifest.json, written by export_onnx.py. Texts are never logged.
"""
import json
from pathlib import Path

import numpy as np

MAX_TOKENS = 256  # as sentence-transformers' max_seq_length for all-MiniLM-L6-v2
# Texts per model run. Small on purpose: ONNX Runtime keeps a memory arena as large as its largest
# batch, which grows with batch x tokens (32 texts of 256 tokens peaked near 1 GB; 8 stays under
# 340 MB). Turning the arena off saves little more and made long scans 8x slower. Batching never
# changes a text's embedding.
BATCH = 8


class ModelMissing(RuntimeError):
    pass


class OnnxEmbedder:
    def __init__(self, folder: str | Path, name: str, threads: int = 0):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = Path(folder)
        manifest_path = folder / "manifest.json"
        if not manifest_path.is_file():
            raise ModelMissing(f"No ONNX embedding model in {folder}. Build it once with "
                               "python backend/scripts/export_onnx.py (see the README).")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("model") != name:
            raise ModelMissing(f"{folder} holds {manifest.get('model')!r}, not EMBEDDING_MODEL {name!r}. "
                               "Export the configured model with backend/scripts/export_onnx.py.")
        self.name = name
        self.max_tokens = int(manifest.get("max_seq_length", MAX_TOKENS))

        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        # tokenizer.json ships cut and padded to 128; sentence-transformers uses 256 and pads each
        # batch to its longest text.
        self.tokenizer.enable_truncation(max_length=self.max_tokens)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")

        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.log_severity_level = 3  # warnings and up only; ORT logs no inputs either way
        if threads:
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}

    def encode(self, texts: list[str]) -> np.ndarray:
        """Unit vectors, one row per text, in the order given."""
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        # Like sentence-transformers, batch texts of similar length together (less padding).
        order = sorted(range(len(texts)), key=lambda i: -len(texts[i]))
        out = [None] * len(texts)
        for start in range(0, len(order), BATCH):
            chunk = order[start:start + BATCH]
            for i, row in zip(chunk, self._batch([texts[i] for i in chunk])):
                out[i] = row
        return np.stack(out)

    def _batch(self, texts: list[str]) -> np.ndarray:
        encoded = self.tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.array([e.type_ids for e in encoded], dtype=np.int64)
        hidden = self.session.run(["last_hidden_state"], feed)[0]  # (batch, tokens, 384)
        weights = mask[..., None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return pooled / np.clip(norms, 1e-12, None)
