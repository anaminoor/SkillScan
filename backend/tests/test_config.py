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


def test_env_file_beats_an_ambient_variable(tmp_path):
    (tmp_path / ".env").write_text("GEMINI_API_KEY=from-env-file\n", encoding="utf-8")
    assert gemini_key_seen(tmp_path, ambient="from-environment") == "from-env-file"


@pytest.mark.parametrize("env_file", [None, "LLM_PROVIDER=mock\n"], ids=["no .env", ".env without the key"])
def test_ambient_variables_are_used_when_the_env_file_does_not_set_them(tmp_path, env_file):
    if env_file is not None:
        (tmp_path / ".env").write_text(env_file, encoding="utf-8")
    assert gemini_key_seen(tmp_path, ambient="from-environment") == "from-environment"
