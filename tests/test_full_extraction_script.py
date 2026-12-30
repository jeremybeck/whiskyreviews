import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_full_whiskey_extraction.sh"


@pytest.fixture
def sandbox(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(SCRIPT, scripts / SCRIPT.name)
    fake = tmp_path / "fake-python"
    fake.write_text(f'''#!{sys.executable}
import json, os, sys
from pathlib import Path
if sys.argv[1] == "-":
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
args = sys.argv[1:]
if args[0] == "-u":
    args = args[1:]
command = args[1]
if command == "run":
    assert "--all" in args and "--force-extract" in args and "--limit" not in args
    print("Batch 1 complete: 4 posts this session; estimated run cost $0.0100")
elif command == "report":
    run_id = args[args.index("--run-id") + 1]
    output = Path(args[args.index("--output") + 1])
    output.mkdir(parents=True, exist_ok=True)
    statuses = {{"pending": 2}} if os.getenv("FAKE_INCOMPLETE") else {{"complete": 4, "no_reviews": 1}}
    (output / (run_id + ".json")).write_text(json.dumps({{"post_status": statuses, "incurred_by_this_run_usd": 0.01}}))
elif command == "profiles":
    print("Rebuilt profiles")
else:
    raise RuntimeError(args)
''')
    fake.chmod(0o755)
    env = os.environ.copy()
    env.update(PYTHON=str(fake), whiskey_key="test", whiskeydb_admin="test", whiskeydb_pwd="test", whiskeydb_url="test")
    return scripts / SCRIPT.name, env


def test_full_run_prints_batch_cost_and_builds_profiles(sandbox):
    script, env = sandbox
    result = subprocess.run(["bash", str(script), "--run-id", "test-run", "--workers", "2", "--max-cost-usd", "5"], env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert "Batch 1 complete" in result.stdout
    assert "estimated run cost $0.0100" in result.stdout
    assert "Rebuilt profiles" in result.stdout
    assert "--run-id test-run" in result.stdout


def test_incomplete_run_does_not_build_profiles(sandbox):
    script, env = sandbox
    env["FAKE_INCOMPLETE"] = "1"
    result = subprocess.run(["bash", str(script)], env=env, text=True, capture_output=True)
    assert result.returncode == 1
    assert "Run needs attention" in result.stderr
    assert "Rebuilt profiles" not in result.stdout


def test_script_rejects_invalid_workers_without_running(sandbox):
    script, env = sandbox
    result = subprocess.run(["bash", str(script), "--workers", "0"], env=env, text=True, capture_output=True)
    assert result.returncode == 2
    assert "positive integer" in result.stderr
