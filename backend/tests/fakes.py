"""Stand-ins shared by the tests."""
import hashlib
import math
import re


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Hashed bag of words: shared words mean higher similarity. Like the real model, it ignores long tails."""
    vectors = []
    for text in texts:
        v = [0.0] * 256
        for word in re.findall(r"[a-z0-9+#]+", text.lower())[:100]:
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % 256] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        vectors.append([x / norm for x in v])
    return vectors
