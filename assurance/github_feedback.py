import json
import re
import urllib.request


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
        message = f"{f['id']} {f['explanation']} Next: {f['action']} Verify: {f['validation']}"
        print(f"::{level} file={escape(loc['path'],True)},line={loc['line']}{col},title={escape(f['provider'],True)}::{escape(message[:1800])}")


class GitHub:
    def __init__(self, repo, token):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo):
            raise ValueError('Invalid repository')
        self.repo = repo
        self.base = 'https://api.github.com/repos/'+repo
        self.token = token

    def request(self, path, payload=None, method=None):
        return self._request(self.base + path, payload, method)

    def _request(self, url, payload, method):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url,data=data,method=method,headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github+json','Content-Type':'application/json','X-GitHub-Api-Version':'2022-11-28'})
        with urllib.request.urlopen(req,timeout=30) as response:
            return json.load(response)

    def pages(self,path):
        for page in range(1,32):
            items = self.request(path+f'?per_page=100&page={page}')
            yield from items
            if len(items)<100:
                return
        raise ValueError('Pagination limit exceeded')

    def graphql(self, query, **variables):
        result = self._request("https://api.github.com/graphql",
                               {"query": query, "variables": variables}, "POST")
        if result.get("errors"):
            error = result["errors"][0]
            message = " ".join(str(error.get("message", "")).split())[:300]
            raise ValueError(f"GitHub rejected the review thread operation: {message}")
        return result["data"]

    def threads(self, pr):
        owner, name = self.repo.split("/")
        cursor = None
        for _ in range(32):
            data = self.graphql("""
                query($owner: String!, $name: String!, $pr: Int!, $cursor: String) {
                  repository(owner: $owner, name: $name) {
                    pullRequest(number: $pr) {
                      reviewThreads(first: 100, after: $cursor) {
                        pageInfo { hasNextPage endCursor }
                        nodes { id isResolved comments(first: 1) { nodes { id fullDatabaseId } } }
                      }
                    }
                  }
                }
                """, owner=owner, name=name, pr=pr, cursor=cursor)
            page = data["repository"]["pullRequest"]["reviewThreads"]
            for thread in page["nodes"]:
                for comment in thread["comments"]["nodes"]:
                    yield comment["id"], thread
                    if comment["fullDatabaseId"] is not None:
                        yield int(comment["fullDatabaseId"]), thread
            if not page["pageInfo"]["hasNextPage"]:
                return
            cursor = page["pageInfo"]["endCursor"]
        raise ValueError("Review thread pagination limit exceeded")

    def set_thread(self, thread, resolved):
        operation = "resolveReviewThread" if resolved else "unresolveReviewThread"
        self.graphql("mutation($id: ID!) { " + operation
                     + "(input: {threadId: $id}) { thread { id } } }", id=thread)


def plain(value):
    return str(value).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('@','＠').replace('`','′').replace('[','〔').replace(']','〕').replace('!','！')[:2000]
