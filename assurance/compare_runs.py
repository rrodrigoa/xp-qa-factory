import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

import yaml

from run import IMAGE, manifest


def regression(before, after, baseline, candidate, policy, output):
    from xp_qa_factory.analytics import compare as compare_reports

    comparison = compare_reports(baseline, candidate)
    providers = {item["provider"]: item for item in comparison["providers"]}
    problems = []
    if not all(comparison[key] for key in ("policy_equal", "environment_equal", "factory_equal", "scope_equal")):
        problems.append("Evaluator, policy or scope differs")
    if any(data["outcome"] == "inconclusive" for data in (before, after)):
        problems.append("Inconclusive evaluation")
    if any(gate["status"] == "unknown" or gate["gate"] == "scope_integrity"
           for data in (before, after) for gate in data["blockers"]):
        problems.append("Required evidence or scope integrity could not be established")
    if any(not item["comparable"] for item in providers.values()):
        problems.append("Incomplete or incompatible provider evidence")

    def findings(data):
        return Counter(f["id"] for f in data["findings"] if f["kind"] not in {
            "complexity_observation", "maintainability_observation",
        })

    introduced = findings(after) - findings(before)
    directions = {
        ("coverage", key): ("ge", target)
        for key, target in policy.get("thresholds", {}).items()
    }
    directions.update({
        (rule["provider"], rule["metric"]): (rule["op"], rule["value"])
        for rule in policy.get("metric_gates", [])
    })
    degraded = []
    for (provider, metric), (op, target) in directions.items():
        row = next((m for m in providers[provider]["metrics"] if m["metric"] == metric), None)
        if row is None or row["delta"] is None:
            problems.append(f"Unavailable governed metric {provider}.{metric}")
            continue
        old, new = row["before"], row["after"]
        worsened = {"ge": new < old, "le": new > old,
                    "eq": abs(new - target) > abs(old - target)}[op]
        if worsened:
            degraded.append({"metric": f"{provider}.{metric}", "before": old, "after": new})
    old_failed, new_failed = (
        {gate["gate"] for gate in data["blockers"] if gate["status"] == "fail"}
        for data in (before, after)
    )
    failed_gates = sorted(new_failed - old_failed)
    result = {
        "status": ("inconclusive" if problems else
                   "regression" if introduced or degraded or failed_gates else "clear"),
        "certification": "not_established",
        "new_findings": dict(introduced),
        "degraded_metrics": degraded,
        "new_failed_gates": failed_gates,
        "problems": problems,
        "comparison": comparison,
    }
    output.write_text(yaml.safe_dump(result, sort_keys=False), encoding="utf-8")
    return result


def compare(before, after, output, image):
    if not IMAGE.fullmatch(image):
        raise ValueError('Immutable image required')
    output.mkdir(parents=True, exist_ok=False)
    old, new = (json.loads((d/'execution.json').read_text()) for d in (before,after))
    for d, meta in ((before,old),(after,new)):
        hashes = manifest(d)
        hashes.pop('execution.json')
        if hashes != meta['files'] or meta['image'] != image:
            raise ValueError('Run manifest or image mismatch')
    results = {}
    for mode in ('static','runtime'):
        if not all(m['modes'].get(mode,{}).get('bundle_hashes_valid') is True for m in (old,new)):
            results[mode] = {'status':'unavailable'}
            continue
        if old['modes'][mode]['policy_sha256'] != new['modes'][mode]['policy_sha256']:
            results[mode] = {'status':'incompatible_policy'}
            continue
        dest = output/mode
        dest.mkdir()
        dest.chmod(0o777)
        args = ['docker','run','--rm','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user=65532:65532','--memory=2g','--pids-limit=64','--tmpfs=/tmp:rw,nosuid,nodev,size=256m','--mount',f'type=bind,src={before/mode/"bundle"},dst=/before,readonly','--mount',f'type=bind,src={after/mode/"bundle"},dst=/after,readonly','--mount',f'type=bind,src={dest},dst=/comparison','--entrypoint=python',image,'-m','xp_qa_factory.observability','compare','/before','/after','--output','/comparison']
        result = subprocess.run(args,timeout=120,capture_output=True,check=False)
        results[mode] = {'exit_code':result.returncode,'status':'comparable_diagnostic' if result.returncode==0 else 'incompatible_or_unavailable','authentication':'not_established'}
    (output/'comparison-status.json').write_text(json.dumps(results,indent=2)+'\n')
    return 0 if all(v['status']=='comparable_diagnostic' for v in results.values()) else 1


def main():
    p=argparse.ArgumentParser()
    p.add_argument('before',type=Path)
    p.add_argument('after',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--image',required=True)
    a=p.parse_args()
    return compare(a.before.resolve(),a.after.resolve(),a.output.resolve(),a.image)


if __name__=='__main__':
    raise SystemExit(main())
