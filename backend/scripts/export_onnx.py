"""Export the embedding model to ONNX, once, so the app runs without torch (backend/embedder.py).

    pip install -r requirements-export.txt     # torch (CPU) and transformers: for this script only
    python backend/scripts/export_onnx.py      # writes models/all-MiniLM-L6-v2-onnx/

It loads sentence-transformers/all-MiniLM-L6-v2 (the Hugging Face cache, or a download), exports
its transformer to model.onnx with dynamic batch and length, copies tokenizer.json, and writes
manifest.json with the settings embedder.py must use (256 tokens, mean pooling, normalised).
Then it embeds a few texts both ways and stops with an error if any pair differs by more than
--tolerance in cosine similarity. With sentence-transformers installed it compares against it;
otherwise against the same pooling done in torch.

The Dockerfile runs it in a build stage, so the image holds model.onnx but no torch.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

REPO = "sentence-transformers/all-MiniLM-L6-v2"
NAME = "all-MiniLM-L6-v2"
MAX_TOKENS = 256
CHECK_TEXTS = [
    "Python developer with FastAPI, Docker and PostgreSQL experience.",
    "Built an image classifier using PyTorch and tracked changes with Git.",
    "Junior data analyst: SQL, Tableau, A/B testing and weekly sales dashboards. " * 20,  # past 256 tokens
    "x",
]


def reference(texts, folder):
    """Embeddings the old way: sentence-transformers if installed, else the same steps in torch."""
    try:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(REPO, device="cpu")
        assert model.max_seq_length == MAX_TOKENS, model.max_seq_length
        return model.encode(texts, normalize_embeddings=True)
    except ImportError:
        import torch
        from transformers import AutoModel, AutoTokenizer
        tok, model = AutoTokenizer.from_pretrained(REPO), AutoModel.from_pretrained(REPO).eval()
        batch = tok(texts, padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt")
        with torch.no_grad():
            hidden = model(**batch).last_hidden_state
        mask = batch["attention_mask"].unsqueeze(-1).float()
        pooled = (hidden * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
        return torch.nn.functional.normalize(pooled, dim=1).numpy()


def export(out: Path) -> None:
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModel

    source = Path(snapshot_download(REPO, allow_patterns=["*.json", "*.txt", "model.safetensors", "1_Pooling/*"]))
    model = AutoModel.from_pretrained(source).eval()

    class Hidden(torch.nn.Module):  # the transformer only: pooling happens in embedder.py
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, input_ids, attention_mask, token_type_ids):
            return self.inner(input_ids=input_ids, attention_mask=attention_mask,
                              token_type_ids=token_type_ids).last_hidden_state

    out.mkdir(parents=True, exist_ok=True)
    sample = torch.ones((2, 16), dtype=torch.int64)
    axes = {0: "batch", 1: "tokens"}
    torch.onnx.export(
        Hidden(model), (sample, sample, torch.zeros_like(sample)), str(out / "model.onnx"),
        input_names=["input_ids", "attention_mask", "token_type_ids"], output_names=["last_hidden_state"],
        dynamic_axes={"input_ids": axes, "attention_mask": axes, "token_type_ids": axes, "last_hidden_state": axes},
        opset_version=17, do_constant_folding=True, dynamo=False,
    )
    shutil.copyfile(source / "tokenizer.json", out / "tokenizer.json")
    config = json.loads((source / "sentence_bert_config.json").read_text(encoding="utf-8"))
    pooling = json.loads((source / "1_Pooling" / "config.json").read_text(encoding="utf-8"))
    assert config["max_seq_length"] == MAX_TOKENS and pooling["pooling_mode_mean_tokens"], (config, pooling)
    digest = hashlib.sha256((out / "model.onnx").read_bytes()).hexdigest()
    (out / "manifest.json").write_text(json.dumps({
        "model": NAME, "source": REPO, "max_seq_length": MAX_TOKENS, "pooling": "mean", "normalize": True,
        "dimensions": pooling["word_embedding_dimension"], "onnx_sha256": digest,
    }, indent=2) + "\n", encoding="utf-8")


def check(out: Path, tolerance: float) -> float:
    import numpy as np

    from backend.embedder import OnnxEmbedder

    new = OnnxEmbedder(out, NAME).encode(CHECK_TEXTS)
    old = np.asarray(reference(CHECK_TEXTS, out))
    worst = float(np.min(np.sum(new * old, axis=1)))
    if worst < 1 - tolerance:
        raise SystemExit(f"ONNX embeddings differ: lowest cosine {worst:.7f} (tolerance {tolerance})")
    return worst


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(ROOT / "models" / f"{NAME}-onnx"))
    parser.add_argument("--tolerance", type=float, default=1e-5, help="largest allowed 1 - cosine")
    args = parser.parse_args()
    out = Path(args.out)
    export(out)
    worst = check(out, args.tolerance)
    size = (out / "model.onnx").stat().st_size / 2**20
    print(f"exported {NAME} to {out} ({size:.0f} MB); lowest cosine against the old embeddings {worst:.7f}")


if __name__ == "__main__":
    main()
