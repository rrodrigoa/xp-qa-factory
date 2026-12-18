import argparse
import json
import subprocess
from pathlib import Path

from run import IMAGE, manifest, safe_copy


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
