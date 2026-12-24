"""config.py: the project's .env beats ambient environment variables, and a missing .env is fine.

Each test runs a copy of config.py in a temporary project, so the real .env is never read.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from backend import config


def gemini_key_seen(project: Path, ambient: str) -> str:
    """GEMINI_API_KEY as config.py, copied into `project`, sees it with `ambient` already set."""
    package = project / "backend"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    shutil.copy(Path(config.__file__), package / "config.py")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["GEMINI_API_KEY"] = ambient
    run = subprocess.run(
        [sys.executable, "-c", "from backend import config; print(config.GEMINI_API_KEY)"],
        cwd=project, env=env, capture_output=True, text=True, check=True,
    )
    return run.stdout.strip()


def test_defaults_when_nothing_is_set(tmp_path):
    package = tmp_path / "backend"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    shutil.copy(Path(config.__file__), package / "config.py")
    names = ("ANALYZE_DEADLINE_SECONDS", "GEMINI_MODEL", "GEMINI_MODEL_FAST", "GEMINI_THINKING_FAST",
             "GROQ_REASONING_EFFORT", "REWRITES_PER_DAY", "TRUSTED_PROXY_HOPS", "CLIENT_IP_HEADER")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH" and k not in names}
    run = subprocess.run(
        [sys.executable, "-c", f"from backend import config; print([getattr(config, n) for n in {names!r}])"],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=True,
    )
    # Forwarded headers are ignored unless a host is configured, and the cap stays under Groq's
    # 100 requests a day at up to 2 per rewrite.
    assert run.stdout.strip() == str([30.0, "gemini-3.8-flash", "gemini-3.5-flash-lite", "minimal",
                                      "medium", 40, 0, ""])


def test_env_file_beats_an_ambient_variable(tmp_path):
    (tmp_path / ".env").write_text("GEMINI_API_KEY=from-env-file\n", encoding="utf-8")
    assert gemini_key_seen(tmp_path, ambient="from-environment") == "from-env-file"


@pytest.mark.parametrize("env_file", [None, "LLM_PROVIDER=mock\n"], ids=["no .env", ".env without the key"])
def test_ambient_variables_are_used_when_the_env_file_does_not_set_them(tmp_path, env_file):
    if env_file is not None:
        (tmp_path / ".env").write_text(env_file, encoding="utf-8")
    assert gemini_key_seen(tmp_path, ambient="from-environment") == "from-environment"


def test_the_docker_image_never_gets_a_key_file_and_has_no_torch():
    dockerfile = (config.ROOT / "Dockerfile").read_text(encoding="utf-8")
    ignored = (config.ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert ".env" in ignored and ".env.*" in ignored
    copies = [line for line in dockerfile.splitlines() if line.startswith(("COPY", "ADD"))]
    assert copies and not any(".env" in line or line.split()[1] == "." for line in copies)
    assert "test ! -e .env" in dockerfile  # the build fails if one got in anyway
    assert "--skills-from" in dockerfile and "USER app" in dockerfile
    # torch (CPU-only) exists only in the stage that exports the ONNX model; the image gets the
    # model files from it, never its packages.
    stages = dockerfile.split("\nFROM ")
    export, final = stages[1], stages[-1]
    assert "AS export" in export and "download.pytorch.org/whl/cpu" in export and "export_onnx.py" in export
    assert "torch" not in final.replace("no torch", "") and "COPY --from=export" in final
    assert "COPY --from=deps /opt/venv" in final and "requirements-export" not in final



def test_the_render_blueprint_is_docker_on_the_free_plan_with_no_secret_values():
    import re

    import yaml

    blueprint = yaml.safe_load((config.ROOT / "render.yaml").read_text(encoding="utf-8"))
    (web,) = blueprint["services"]
    assert (web["type"], web["runtime"], web["plan"]) == ("web", "docker", "free")
    assert web["dockerfilePath"] == "./Dockerfile" and web["healthCheckPath"] == "/api/health"
    env = {e["key"]: e for e in web["envVars"]}
    # Every key is one the app reads (a typo would be silently ignored), or Render's PORT.
    read = set(re.findall(r'(?:getenv|_number)\("([A-Z_]+)"', (config.ROOT / "backend" / "config.py").read_text(encoding="utf-8")))
    assert set(env) - read == {"PORT"}
    # Keys are entered in the Dashboard, never written here.
    for key, entry in env.items():
        if key.endswith("_API_KEY"):
            assert entry.get("sync") is False and "value" not in entry, key
    assert env["PORT"]["value"] == "10000" and "${PORT:-8000}" in (config.ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert env["EMBEDDING_THREADS"]["value"] == "1" and float(env["ANALYZE_DEADLINE_SECONDS"]["value"]) >= 60
    assert env["TRUSTED_PROXY_HOPS"]["value"] == "1" and env["CLIENT_IP_CHECK"]["value"] == "0"
