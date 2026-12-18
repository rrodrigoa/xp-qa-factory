import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from feedback import build, location, render, repair_plan, write_feedback
from github_feedback import changed_lines, escape, review, annotations
from preserve import preserve
from run import digest, manifest, snapshot, static_policy, safe_copy


SHA='a'*40


def summary():
    return {'schema':'xp-qa-factory/summary/v1','outcome':'rejected','policy_sha256':'b'*64,'gates':[{'name':'coverage.line','status':'fail'}], 'blockers':[{'gate':'coverage.line','status':'fail','reason':'under threshold','observed':50,'required':95,'explanation':'Missing coverage','next_action':'Test behavior'}], 'providers':[{'provider':'coverage','findings':[{'location':'src/a.py:3','group':'Unobserved executable statement','symbol':'x','native':{'missing_line':3},'explanation':'<script>bad</script>','evidence':{'artifact':'coverage.json','pointer':'/files/a'}}], 'metrics':[{'id':'coverage.line','meaning':'Executable source statements observed','value':50,'ratio':{'covered':1,'total':2,'percent':50},'status':'fail','explanation':'50 percent','definition_available':True}]}]}


@pytest.mark.parametrize('bad',['../x.py:1','/x.py:1','C:\\x.py:1','src/x.py:0','src/x.py::test','src/%0Ax.py:2','src/x.py:1\n::error'])
def test_unsafe_location(bad):
    assert location(bad) is None


def test_location():
    assert location('src\\a.py:3:2')=={'path':'src/a.py','line':3,'column':2}
    assert location('src/a.py')['line'] is None


def test_feedback(tmp_path):
    s=summary(); original=copy.deepcopy(s)
    f=build(s,SHA,'isolated_static_diagnostic')
    assert s==original
    assert f['findings'][0]['native']=={'missing_line':3}
    assert f['findings'][0]['related_gates']==['coverage.line']
    assert 'assert' in f['findings'][0]['action'].lower()
    assert f['findings'][0]['classification'].endswith('not_individual_policy_verdict')
    assert '<script>bad</script>' not in render(f)
    assert '&lt;script&gt;' in render(f)
    assert repair_plan(f)['groups'][0]['finding_ids']==[f['findings'][0]['id']]
    p=tmp_path/'summary.yaml';p.write_text(yaml.safe_dump(s));out=tmp_path/'out'
    write_feedback(p,out,SHA,'isolated_static_diagnostic')
    before=manifest(out);write_feedback(p,out,SHA,'isolated_static_diagnostic');assert manifest(out)==before


def test_historical_identity():
    s=summary()
    with pytest.raises(ValueError): build(s,None,'historical_unverified')
    s['historical_context']='Uncommitted historical snapshot'
    assert build(s,None,'historical_unverified')['candidate_commit'] is None


def test_changed_lines():
    assert changed_lines('@@ -1,3 +1,4 @@\n old\n-deleted\n+new\n+another\n context\n@@ -9 +10 @@\n-x\n+y')=={2,3,10}
    assert changed_lines('')==set()
    assert escape('x,%\n::error',True)=='x%2C%25%0A%3A%3Aerror'


class Fake:
    def __init__(self,sha=SHA, existing=False):
        self.sha=sha; self.posts=[]; self.existing=existing
    def request(self,path,payload=None):
        if payload is not None: self.posts.append(payload);return {}
        return {'head':{'sha':self.sha}}
    def pages(self,path):
        if path.endswith('/files'): return [{'filename':'src/a.py','patch':'@@ -2 +3 @@\n-old\n+new'}]
        if path.endswith('/reviews') and self.existing: return [{**p,'user':{'login':'qa-bot'}} for p in self.posts]
        return []


def test_review_and_dedup():
    f=build(summary(),SHA,'isolated_static_diagnostic'); api=Fake(existing=True)
    assert review(api,1,f,25,'https://github.com/x/y/actions/runs/1','qa-bot')==1
    assert api.posts[0]['comments'][0]['line']==3
    assert api.posts[0]['commit_id']==SHA
    assert '<script>' not in api.posts[0]['comments'][0]['body']
    assert review(api,1,f,25,'https://github.com/x/y/actions/runs/1','qa-bot')==0
    assert len(api.posts)==1


def test_review_stale_and_unanchored():
    f=build(summary(),SHA,'isolated_static_diagnostic')
    with pytest.raises(ValueError): review(Fake('b'*40),1,f,25,'','qa-bot')
    f['findings'][0]['location']['line']=5;api=Fake()
    assert review(api,1,f,25,'https://github.com/x/y/actions/runs/1','qa-bot')==0
    assert api.posts[0]['comments']==[]


def test_annotation_escaping(capsys):
    f=build(summary(),SHA,'isolated_static_diagnostic');f['findings'][0]['action']='\n::error::fake'
    annotations(f,1);output=capsys.readouterr().out
    assert output.count('\n')==1 and '%0A' in output


def test_static_policy():
    full=yaml.safe_load((Path(__file__).parents[1]/'design-policy.yaml').read_text()); original=copy.deepcopy(full)
    s=static_policy(full);assert full==original
    assert 'coverage' not in s['providers'] and not s['thresholds'] and not s['tests']
    assert len(s['metric_gates'])==len(full['metric_gates'])-1
    with pytest.raises(ValueError):static_policy({**full,'external':[{}]})


def test_preserve_no_overwrite(tmp_path):
    src=tmp_path/'source';src.mkdir();(src/'report.yaml').write_text('original')
    dest=tmp_path/'saved';h=preserve(src,dest,'integrated')
    assert digest(dest/'preservation.json')==h
    assert manifest(src)==manifest(dest/'original')
    with pytest.raises(FileExistsError): preserve(src,dest,'integrated')
    assert (dest/'original/report.yaml').read_text()=='original'


def test_reject_symlink_evidence(tmp_path):
    src=tmp_path/'raw';src.mkdir();(src/'link').symlink_to('/etc/passwd')
    with pytest.raises(ValueError):safe_copy(src,tmp_path/'dest')
    with pytest.raises(ValueError):manifest(src)


def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()


def test_snapshot_exact_and_export_ignore(tmp_path):
    repo=tmp_path/'repo';repo.mkdir();git(repo,'init');git(repo,'config','user.name','Test');git(repo,'config','user.email','test@example.invalid')
    (repo/'x.py').write_text('x=1\n');git(repo,'add','.');git(repo,'commit','-m','fixture');sha=git(repo,'rev-parse','HEAD')
    src,h=snapshot(repo,sha,tmp_path/'snap');assert (src/'x.py').read_text()=='x=1\n';assert h==digest(tmp_path/'snap/source.tar')
    (repo/'.gitattributes').write_text('x.py export-ignore\n');git(repo,'add','.');git(repo,'commit','-m','omit');sha=git(repo,'rev-parse','HEAD')
    with pytest.raises(ValueError,match='Archive differs'):snapshot(repo,sha,tmp_path/'bad')


def test_recursive_yaml_rejected(tmp_path):
    from feedback import load_yaml
    p=tmp_path/'bad.yaml';p.write_text('x: &a [*a]\n')
    with pytest.raises(ValueError,match='Recursive'):load_yaml(p)


def test_policy_digest_fails_before_execution(tmp_path):
    from argparse import Namespace
    from run import run
    p=Path(__file__).parents[1]/'design-policy.yaml'
    with pytest.raises(ValueError,match='Policy not approved'):
        run(Namespace(image='test@sha256:'+'a'*64,policy=p,policy_sha='0'*64))


def test_execution_missing_evidence_is_inconclusive(tmp_path,monkeypatch):
    import run as runner
    from argparse import Namespace
    repo=tmp_path/'repo';repo.mkdir();git(repo,'init');git(repo,'config','user.name','Test');git(repo,'config','user.email','test@example.invalid')
    (repo/'x.py').write_text('x=1\n');git(repo,'add','.');git(repo,'commit','-m','fixture');sha=git(repo,'rev-parse','HEAD')
    p=Path(__file__).parents[1]/'design-policy.yaml'
    def missing(image,source,policy,evidence,runtime,seconds):
        evidence.mkdir();return 124
    monkeypatch.setattr(runner,'execute',missing)
    out=tmp_path/'run'
    args=Namespace(image='test@sha256:'+'a'*64,policy=p,policy_sha=digest(p),repo=repo,commit=sha,output=out,timeout=1)
    assert runner.run(args)==1
    meta=json.loads((out/'execution.json').read_text());assert meta['certification']=='not_established'
    for mode in ('static','runtime'):
        assert meta['modes'][mode]['exit_code']==124
        assert yaml.safe_load((out/(mode+'-feedback')/'agent-feedback.yaml').read_text())['outcome']=='inconclusive'
    assert (out/'source.tar').is_file()
