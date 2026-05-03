from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


def test_foundry_specs_are_json_and_reference_expected_actions() -> None:
    action_specs = json.loads(Path("foundry/ontology/action_types.json").read_text(encoding="utf-8"))
    actions = {action["apiName"] for action in action_specs["actionTypes"]}
    assert {
        "GenerateRehearsalScenario",
        "IngestFieldEvidence",
        "ApproveScenarioInject",
        "ProposeCOA",
        "ExtractLessonsLearned",
        "CaptureDecisionOutcome",
        "CaptureTeamCalibration",
    }.issubset(actions)
    for path in Path("foundry").rglob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))


def test_synthetic_data_has_no_real_pii_or_classified_strings() -> None:
    text = "\n".join(path.read_text(encoding="utf-8") for path in Path("data/synthetic").glob("*.*"))
    forbidden = [r"\bSECRET\b", r"\bTOP SECRET\b", r"\bSSN\b", r"\b\d{3}-\d{2}-\d{4}\b"]
    for pattern in forbidden:
        assert not re.search(pattern, text)


@pytest.mark.promptfoo
def test_promptfoo_config_is_available_or_skipped() -> None:
    if shutil.which("promptfoo") is None:
        pytest.skip("promptfoo CLI is not installed")
    result = subprocess.run(["promptfoo", "eval", "--config", "promptfooconfig.yaml"], check=False, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
