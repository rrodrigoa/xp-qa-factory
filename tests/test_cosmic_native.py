import json

import pytest

from xp_qa_factory.providers.mutation import cosmic_records


def test_native_paired_work_and_result():
    work = {
        "job_id": "native-job",
        "mutations": [
            {"operator_name": "core/example", "module_path": "sample.py", "start_pos": [3, 1]}
        ],
    }
    result = {"worker_outcome": "normal", "test_outcome": "survived"}
    findings, metrics = cosmic_records(json.dumps([work, result]), "dump.jsonl")
    assert metrics == {"total": 1, "killed": 0, "survived": 1, "unresolved": 0, "mutation_score": 0}
    assert findings[0].native == {"record": [work, result]}
    assert findings[0].native_rule == "core/example"
    assert findings[0].line == 3


def test_native_unexecuted_job_is_unresolved():
    work = {"job_id": "pending", "mutations": []}
    _, metrics = cosmic_records(json.dumps([work, None]), "dump.jsonl")
    assert metrics["unresolved"] == 1
    assert metrics["mutation_score"] is None


def test_native_duplicate_job_rejected():
    record = [{"job_id": "duplicate", "mutations": []}, None]
    with pytest.raises(ValueError, match="duplicate"):
        cosmic_records("\n".join([json.dumps(record)] * 2), "dump.jsonl")


def test_native_timeout_killed_marker_is_not_counted_as_killed():
    record = [
        {"job_id": "timeout", "mutations": []},
        {"worker_outcome": "normal", "test_outcome": "killed", "output": "timeout"},
    ]
    findings, metrics = cosmic_records(json.dumps(record), "dump.jsonl")
    assert metrics["killed"] == 0
    assert metrics["unresolved"] == 1
    assert metrics["mutation_score"] is None
    assert findings[0].native["record"] == record
