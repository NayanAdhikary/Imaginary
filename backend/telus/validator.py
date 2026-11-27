import os
import re
import sys
import zipfile
import tempfile
import subprocess

VALIDATOR_PATH = os.getenv("TELUS_VALIDATOR_PATH")
if not VALIDATOR_PATH or not os.path.exists(VALIDATOR_PATH):
    # Candidate locations
    candidates = [
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "validate_folders-final.py")),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "validate_folders-final.py")),
        "/opt/telus/validate_folders-final.py"
    ]
    for c in candidates:
        if os.path.exists(c):
            VALIDATOR_PATH = c
            break

def _parse_invalid(stdout_text: str) -> int:
    """Extracts the 'Invalid participants: N' count from validator stdout."""
    match = re.search(r"Invalid participants\s*:\s*(\d+)", stdout_text)
    if match:
        return int(match.group(1))
    return 0

def run_on_zip(zip_bytes: bytes) -> dict:
    """
    Unpacks batch zip into an isolated temporary directory and executes
    the official validate_folders-final.py script with --fix flag.
    """
    if not VALIDATOR_PATH or not os.path.exists(VALIDATOR_PATH):
        return {
            "rc": -1,
            "stdout": "",
            "stderr": f"Validator script not found at {VALIDATOR_PATH}",
            "invalid": 1
        }

    with tempfile.TemporaryDirectory() as td:
        zp = os.path.join(td, "batch.zip")
        with open(zp, "wb") as f:
            f.write(zip_bytes)

        target_extract = os.path.join(td, "extracted")
        os.makedirs(target_extract, exist_ok=True)
        with zipfile.ZipFile(zp) as zf:
            zf.extractall(target_extract)

        cmd = [sys.executable, VALIDATOR_PATH, target_extract, "--fix"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            invalid_count = _parse_invalid(r.stdout)
            return {
                "rc": r.returncode,
                "stdout": r.stdout,
                "stderr": r.stderr,
                "invalid": invalid_count
            }
        except subprocess.TimeoutExpired:
            return {
                "rc": 124,
                "stdout": "",
                "stderr": "Validator process timed out after 120s",
                "invalid": 1
            }
        except Exception as e:
            return {
                "rc": 1,
                "stdout": "",
                "stderr": str(e),
                "invalid": 1
            }

def preflight_checklist(zip_bytes: bytes) -> dict:
    """
    Computes the page-11 pre-submission checklist using validate_folders-final.py output.
    """
    res = run_on_zip(zip_bytes)
    invalid_count = res.get("invalid", 0)
    has_no_junk = (".DS_Store" not in res.get("stdout", "") and "Thumbs.db" not in res.get("stdout", ""))

    return {
        "checklist": [
            {"rule": "validator_run_with_fix", "ok": res.get("rc") == 0},
            {"rule": "invalid_participants_zero", "ok": (invalid_count == 0), "value": invalid_count},
            {"rule": "no_junk_files", "ok": has_no_junk},
            {"rule": "zip_ready", "ok": (res.get("rc") == 0 and invalid_count == 0)}
        ],
        "validator_output": res.get("stdout", "")
    }

