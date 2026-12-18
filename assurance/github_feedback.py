import argparse
import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

from feedback import load_yaml


HUNK = re.compile(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@')


def changed_lines(patch):
    lines, current = set(), None
    for text in patch.splitlines():
        match = HUNK.match(text)
        if match:
            current = int(match.group(1))
        elif current is not None and text.startswith('+'):
            lines.add(current)
            current += 1
        elif current is not None and text.startswith(' '):
            current += 1
    return lines


def escape(value, property=False):
    text = str(value).replace('%','%25').replace('\r','%0D').replace('\n','%0A')
    return text.replace(':','%3A').replace(',','%2C') if property else text


def eligible(feedback):
    for f in feedback['findings']:
        loc = f.get('location')
        if not loc or not loc.get('line'):
            continue
        if f['kind'] in ('complexity_observation','maintainability_observation'):
            blocked = {b['gate']:b for b in feedback['blockers'] if b['status']=='fail'}
            native = f.get('native') or {}
            metric = 'radon.maximum_complexity' if f['kind']=='complexity_observation' else 'radon-mi.minimum_mi'
            gate = blocked.get(metric, {})
            threshold = gate.get('required')
            value = native.get('complexity' if f['kind']=='complexity_observation' else 'mi')
            if type(threshold) not in (int,float) or type(value) not in (int,float):
                continue
            if not (value > threshold if f['kind']=='complexity_observation' else value < threshold):
                continue
        yield f


def annotations(feedback, limit):
    seen = set()
    for f in eligible(feedback):
        loc = f['location']
        key = (loc['path'],loc['line'],f['kind'],f['native_rule'])
        if key in seen:
            continue
        seen.add(key)
        if len(seen)>limit:
            break
        native = str(f.get('native_severity') or '').lower()
        level = native if native in {'warning', 'error'} else 'notice'
        column = loc.get('column')
        col = f',col={column}' if type(column) is int and column > 0 else ''
        print(f"::{level} file={escape(loc['path'],True)},line={loc['line']}{col},title={escape(f['provider'],True)}::{escape((f['explanation']+' Next: '+f['action']+' Verify: '+f['validation'])[:1800])}")


class GitHub:
    def __init__(self, repo, token):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo):
            raise ValueError('Invalid repository')
        self.base = 'https://api.github.com/repos/'+repo
        self.token = token

    def request(self, path, payload=None, method=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base+path,data=data,method=method,headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github+json','Content-Type':'application/json','X-GitHub-Api-Version':'2022-11-28'})
        with urllib.request.urlopen(req,timeout=30) as response:
            return json.load(response)

    def pages(self,path):
        for page in range(1,32):
            items = self.request(path+f'?per_page=100&page={page}')
            yield from items
            if len(items)<100:
                return
        raise ValueError('Pagination limit exceeded')


def plain(value):
    return str(value).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('@','＠').replace('`','′').replace('[','〔').replace(']','〕').replace('!','！')[:2000]


def review(api, pr, feedback, limit, run_url, actor):
    sha = feedback['candidate_commit']
    prefix = f'/pulls/{pr}'
    if api.request(prefix)['head']['sha'] != sha:
        raise ValueError('PR head changed; refusing stale comments')
    patches = {f['filename']:changed_lines(f.get('patch') or '') for f in api.pages(prefix+'/files')}
    existing = {m for c in api.pages(prefix+'/comments') if (c.get('user') or {}).get('login') == actor for m in re.findall(r'<!-- xpqa:[0-9a-f]+ -->',c.get('body',''))}
    comments, seen = [], set()
    for f in eligible(feedback):
        loc = f['location']
        if loc['line'] not in patches.get(loc['path'],set()):
            continue
        key = (loc['path'],loc['line'],f['provider'],f['kind'],f['native_rule'])
        if key in seen:
            continue
        seen.add(key)
        marker = '<!-- xpqa:'+hashlib.sha256((sha+str(key)).encode()).hexdigest()+' -->'
        if marker in existing:
            continue
        body = '\n\n'.join([marker,'**XP QA diagnostic — not certification**','**Analyzer / rule:** '+plain(f['provider'])+' / '+plain(f['native_rule'] or f['kind']),plain(f['explanation']),'**Related policy gates:** '+plain(', '.join(f.get('related_gates', [])) or 'none associated'),'**Next:** '+plain(f['action']),'**Verify:** '+plain(f['validation']),'Evidence: '+plain(f['evidence'])])
        comments.append({'path':loc['path'],'line':loc['line'],'side':'RIGHT','body':body})
        if len(comments)>=limit:
            break
    marker = '<!-- xpqa-review:'+hashlib.sha256((sha+str(feedback.get('policy_sha256'))).encode()).hexdigest()+' -->'
    if any((r.get('user') or {}).get('login') == actor and marker in (r.get('body') or '') for r in api.pages(prefix+'/reviews')):
        return 0
    body = f'{marker}\n\nXP QA diagnostic feedback (not certification). {len(feedback["blockers"])} policy blockers; {len(feedback["findings"])} native findings; {len(comments)} changed-line comments. Unanchored and unchanged-line findings remain in the full evidence: {run_url}'
    if api.request(prefix)['head']['sha'] != sha:
        raise ValueError('PR head changed before review')
    api.request(prefix+'/reviews',{'commit_id':sha,'event':'COMMENT','body':body,'comments':comments})
    return len(comments)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('feedback',type=Path)
    p.add_argument('--limit',type=int,default=25)
    p.add_argument('--repo')
    p.add_argument('--pr',type=int)
    p.add_argument('--run-url',default='')
    p.add_argument('--actor')
    p.add_argument('--expected-commit')
    a = p.parse_args()
    if not 1<=a.limit<=50:
        p.error('Limit must be 1..50')
    f = load_yaml(a.feedback)
    if a.expected_commit and f.get('candidate_commit') != a.expected_commit:
        p.error('Candidate commit mismatch')
    if f.get('schema')!='xp-qa-factory/agent-feedback/v1' or f.get('historical_context'):
        p.error('Fresh diagnostic feedback required')
    if a.pr:
        if not a.actor or not a.repo or not a.run_url:
            p.error('Review actor, repository and run URL required')
        if f['evidence_status']!='isolated_static_diagnostic':
            p.error('Only static diagnostics may be published as inline reviews')
        print('Created review comments:',review(GitHub(a.repo,os.environ['XPQA_REVIEW_TOKEN']),a.pr,f,a.limit,a.run_url,a.actor))
    else:
        annotations(f,a.limit)


if __name__=='__main__':
    main()
