import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import yaml
from feedback import write_feedback, render, repair_plan
from sarif_export import export_sarif, tracked_paths


SHA = re.compile(r'[0-9a-f]{40}')
IMAGE = re.compile(r'[a-zA-Z0-9./:_-]+@sha256:[0-9a-f]{64}')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(repo, *args):
    return subprocess.check_output(['git','-C',str(repo),*args])


def snapshot(repo, commit, output):
    if not SHA.fullmatch(commit) or git(repo,'rev-parse',commit+'^{commit}').decode().strip() != commit:
        raise ValueError('Exact commit required')
    entries = git(repo,'ls-tree','-rz',commit).split(b'\0')
    if any(e.startswith((b'120000 ',b'160000 ')) for e in entries):
        raise ValueError('Symlinks and submodules require separate qualification')
    output.mkdir(parents=True, exist_ok=False)
    archive = output/'source.tar'
    with archive.open('wb') as stream:
        subprocess.run(['git','-C',str(repo),'-c','core.autocrlf=false','-c','core.eol=lf',
                        'archive','--format=tar',commit],stdout=stream,check=True)
    target = output/'source'
    target.mkdir()
    with tarfile.open(archive) as tar:
        if any(not (m.isfile() or m.isdir()) for m in tar.getmembers()):
            raise ValueError('Unexpected archive member')
        tar.extractall(target,filter='data')
    expected = {}
    for entry in filter(None, entries):
        header, name = entry.split(b'\t', 1)
        mode, kind, blob = header.split()
        if kind != b'blob':
            raise ValueError('Unsupported Git tree entry')
        expected[name.decode('utf-8')] = blob.decode()
    actual = {}
    for path in target.rglob('*'):
        if path.is_file():
            data = path.read_bytes()
            actual[path.relative_to(target).as_posix()] = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
    if actual != expected:
        raise ValueError('Archive differs from exact Git blobs (export-ignore/subst or missing source)')
    return target, digest(archive)


def manifest(root):
    files = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Symlink in evidence')
        if path.is_file():
            if path.stat().st_nlink != 1:
                raise ValueError('Hard link in evidence')
            files[path.relative_to(root).as_posix()] = digest(path)
        elif not path.is_dir():
            raise ValueError('Special file in evidence')
    return files


def static_policy(full):
    policy = dict(full)
    excluded = {'coverage','cosmic-ray','mutmut','acceptance','crosshair'}
    allowed = {'inventory','architecture','ruff','radon','radon-mi','pyright','bandit','grimp'}
    if set(full['providers']) - allowed - excluded or full.get('external') or full.get('trusted_inputs'):
        raise ValueError('Unqualified provider or external input')
    policy['providers'] = [x for x in full['providers'] if x in allowed]
    policy['required'] = [x for x in full['required'] if x in allowed]
    policy['thresholds'] = {}
    policy['metric_gates'] = [x for x in full.get('metric_gates',[]) if x['provider'] in allowed]
    policy['tests'] = []
    if not policy['required']:
        raise ValueError('No required static providers')
    return policy


def execute(image, source, policy, evidence, runtime, seconds, project="."):
    evidence.mkdir()
    uid = os.getuid() if hasattr(os, "getuid") else 0
    user = f"{uid}:{os.getgid()}" if uid else "65532:65532"
    if not uid:
        evidence.chmod(0o777)
    name = 'xpqa-'+hashlib.sha256(str(evidence).encode()).hexdigest()[:20]
    args = ['docker','run','--rm','--name',name,'--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user=65532:65532','--log-driver=none','--memory=4g','--cpus=2','--pids-limit=256','--tmpfs=/tmp:rw,nosuid,nodev,size=1g','--workdir=/tmp','--env=HOME=/tmp','--env=PYTHONDONTWRITEBYTECODE=1','--env=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1','--mount',f'type=bind,src={source},dst=/candidate,readonly','--mount',f'type=bind,src={policy},dst=/policy.yaml,readonly','--mount',f'type=bind,src={evidence},dst=/evidence','--entrypoint=xp-qa',image,'/candidate','--policy','/policy.yaml','--output','/evidence/bundle']
    args[args.index('--user=65532:65532')] = f'--user={user}'
    if runtime:
        args.append('--run-tests')
    args[args.index('/candidate')] = (Path('/candidate') / project).as_posix()
    try:
        result = subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=seconds,check=False)
        return result.returncode
    except subprocess.TimeoutExpired:
        subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,check=False)
        return 124


def safe_copy(raw, target, maximum=250*1024*1024):
    target.mkdir()
    total = 0
    for index,p in enumerate(sorted(raw.rglob('*'))):
        if index >= 20000:
            raise ValueError('Too many evidence entries')
        rel = p.relative_to(raw)
        if p.is_symlink() or (not p.is_file() and not p.is_dir()):
            raise ValueError('Unsafe evidence entry')
        if p.is_dir():
            continue
        stat = p.stat()
        total += stat.st_size
        if stat.st_nlink != 1 or total > maximum:
            raise ValueError('Evidence size or hard-link violation')
        dest = target/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,dest)


def verify(image, bundle):
    result = subprocess.run(['docker','run','--rm','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user=65532:65532','--memory=1g','--pids-limit=64','--tmpfs=/tmp:rw,nosuid,nodev,size=128m','--mount',f'type=bind,src={bundle},dst=/bundle,readonly','--entrypoint=xp-qa',image,'verify-bundle','/bundle'],capture_output=True,timeout=120,check=False)
    return result.returncode == 0


def run(args):
    if not IMAGE.fullmatch(args.image):
        raise ValueError('Digest-pinned evaluator image required')
    policy = args.policy.resolve()
    if not re.fullmatch('[0-9a-f]{64}',args.policy_sha) or digest(policy) != args.policy_sha:
        raise ValueError('Policy not approved by configured digest')
    full = yaml.safe_load(policy.read_text())
    static = static_policy(full)
    out = args.output.resolve()
    repo = args.repo.resolve()
    if out.is_relative_to(repo) or repo.is_relative_to(out):
        raise ValueError('Evidence must be outside candidate repository')
    out.mkdir(parents=True,exist_ok=False)
    meta = {'schema':'xp-qa-factory/execution/v1','commit':args.commit,'image':args.image,'policy_sha256':args.policy_sha,'certification':'not_established','modes':{}}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            work.chmod(0o755)
            source, meta['archive_sha256'] = snapshot(args.repo,args.commit,work/'snapshot')
            shutil.copyfile(work/'snapshot/source.tar',out/'source.tar')
            shutil.copyfile(policy,out/'approved-policy.yaml')
            paths = tracked_paths(repo, args.commit)
            for mode in ('static','runtime'):
                pol = work/(mode+'.yaml')
                pol.write_text(yaml.safe_dump(static) if mode=='static' else policy.read_text())
                pol.chmod(0o644)
                raw = work/(mode+'-raw')
                status = 'isolated_static_diagnostic' if mode=='static' else 'candidate_influenced_runtime_diagnostic'
                item = {'evidence_status':status,'policy_sha256':digest(pol)}
                meta['modes'][mode] = item
                try:
                    item['exit_code'] = execute(args.image,source,pol,raw,mode=='runtime',args.timeout)
                    safe_copy(raw,out/mode)
                    bundle = out/mode/'bundle'
                    if (bundle/'summary.yaml').is_file():
                        item['bundle_hashes_valid'] = verify(args.image,bundle)
                        if not item['bundle_hashes_valid']:
                            raise ValueError('Evidence bundle verification failed')
                        if (bundle/'summary.yaml').stat().st_size > 25*1024*1024:
                            raise ValueError('Summary too large')
                        data = write_feedback(bundle/'summary.yaml',out/(mode+'-feedback'),args.commit,status,
                                              source,prompt=mode=='static')
                        item['reported_outcome'] = data['outcome']
                        sarif = export_sarif(data, paths, 5000)
                        (out / (mode + '-feedback') / 'results.sarif').write_text(
                            json.dumps(sarif, indent=2), encoding='utf-8'
                        )
                    else:
                        item['error'] = 'Missing summary; no decision established'
                except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError,subprocess.SubprocessError,yaml.YAMLError) as exc:
                    item['error'] = type(exc).__name__
                if item.get('error'):
                    failure = {'schema':'xp-qa-factory/agent-feedback/v1','candidate_commit':args.commit,'evidence_status':'operational_failure','outcome':'inconclusive','historical_context':None,'instructions':'Resolve the evaluator failure before changing production code. Do not interpret missing evidence as a pass.', 'policy_sha256':item['policy_sha256'],'source_manifest_sha256':None,'metrics':[],'findings':[],'blockers':[{'gate':'evaluation_execution','status':'unknown','reason':item['error'],'explanation':f'{mode} evaluation did not establish a valid evidence bundle. Exit: {item.get("exit_code","not run")}; error: {item["error"]}.','next_action':'Inspect execution.json and retained native logs. Repair evaluator configuration or investigate evidence integrity; rerun the identical policy.','validation':'A complete bundle validates and exposes a policy decision.','affected_locations':[]}]}
                    dest = out/(mode+'-feedback')
                    dest.mkdir(exist_ok=True)
                    (dest/'agent-feedback.yaml').write_text(yaml.safe_dump(failure,sort_keys=False))
                    (dest/'repair-plan.yaml').write_text(yaml.safe_dump(repair_plan(failure),sort_keys=False))
                    (dest/'repair-queue.html').write_text(render(failure))
    finally:
        meta['files'] = manifest(out)
        (out/'execution.json').write_text(json.dumps(meta,indent=2,sort_keys=True)+'\n')
    return 0 if all(x.get('bundle_hashes_valid') is True and x.get('exit_code')==0 and x.get('reported_outcome')=='accepted_by_policy' and not x.get('error') for x in meta['modes'].values()) and len(meta['modes'])==2 else 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--commit',required=True)
    p.add_argument('--image',required=True)
    p.add_argument('--policy',type=Path,required=True)
    p.add_argument('--policy-sha',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--timeout',type=int,default=1200)
    a = p.parse_args()
    if not 1 <= a.timeout <= 7200:
        p.error('timeout must be within 1..7200 seconds')
    return run(a)


if __name__=='__main__':
    raise SystemExit(main())
