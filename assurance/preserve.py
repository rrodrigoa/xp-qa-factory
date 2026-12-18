import argparse
import json
import shutil
from pathlib import Path

from run import manifest, digest


def preserve(source, destination, label):
    if label not in ('unchanged-main','integrated'):
        raise ValueError('Unknown baseline label')
    source = source.resolve()
    destination = destination.resolve()
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Baseline paths overlap')
    original = manifest(source)
    if not original:
        raise ValueError('Empty baseline')
    destination.mkdir(parents=True,exist_ok=False)
    shutil.copytree(source,destination/'original',dirs_exist_ok=False)
    if manifest(destination/'original') != original:
        raise ValueError('Copy mismatch')
    index = destination/'preservation.json'
    index.write_text(json.dumps({'label':label,'files':original,'authentication':'not_established_by_copy'},sort_keys=True,indent=2)+'\n')
    return digest(index)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('destination',type=Path)
    p.add_argument('--label',required=True)
    a=p.parse_args()
    print(preserve(a.source,a.destination,a.label))


if __name__=='__main__':
    main()
