"""Reconstruct a restic repository from explicitly selected blob versions."""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree


def _time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('timestamp must include a timezone')
    return parsed.astimezone(timezone.utc)


def _fetch(url):
    with urlopen(Request(url, headers={'x-ms-version': '2021-12-02'}), timeout=60) as response:
        return response.read()


def reconstruct(base, sas, prefix, cutoff, destination, fetch=_fetch):
    cutoff_time = _time(cutoff)
    prefix = prefix.strip('/') + '/'
    selected = {}
    marker = ''
    while True:
        query = urlencode({'restype': 'container', 'comp': 'list', 'include': 'versions',
                           'prefix': prefix, 'marker': marker})
        root = ElementTree.fromstring(fetch(f'{base}?{sas}&{query}'))
        for blob in root.findall('./Blobs/Blob'):
            name = blob.findtext('Name', '')
            version = blob.findtext('VersionId', '')
            if not name.startswith(prefix) or not version:
                continue
            rel = PurePosixPath(name[len(prefix):])
            if not rel.parts or any(part in ('.', '..') for part in rel.parts) or rel.is_absolute():
                raise ValueError('invalid blob path')
            when = _time(version)
            if when <= cutoff_time and (name not in selected or when > selected[name][0]):
                selected[name] = (when, version, rel)
        next_marker = root.findtext('NextMarker', '') or ''
        if not next_marker:
            break
        if next_marker == marker:
            raise ValueError('repeated listing marker')
        marker = next_marker
    if not selected:
        raise ValueError('no versions found before cutoff')
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('repository destination must be empty')
    for name, (_, version, rel) in selected.items():
        target = destination.joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        url = f'{base}/{quote(name, safe="/")}?{sas}&{urlencode({"versionid": version})}'
        target.write_bytes(fetch(url))
    return len(selected)


def snapshot_tree(rows, snapshot):
    matches = [row for row in rows if row.get('id', '').startswith(snapshot)]
    if not snapshot or snapshot == 'latest' or len(matches) != 1:
        raise ValueError('snapshot missing or ambiguous')
    paths = matches[0].get('paths', [])
    if len(paths) != 1 or not paths[0].startswith('/'):
        raise ValueError('snapshot must contain one absolute source path')
    parts = PurePosixPath(paths[0]).parts
    if '..' in parts or len(parts) < 2:
        raise ValueError('invalid snapshot source path')
    return '/'.join(parts[1:])


def main():
    env = os.environ
    try:
        if len(sys.argv) == 4 and sys.argv[1] == '--snapshot-tree':
            with open(sys.argv[2], encoding='utf-8') as stream:
                print(snapshot_tree(json.load(stream), sys.argv[3]))
            return 0
        account = env['RRB_WORM_ACCOUNT']
        container = env['RRB_WORM_CONTAINER']
        if not account.isalnum() or not all(c.islower() or c.isdigit() or c == '-' for c in container):
            raise ValueError('invalid account or container')
        count = reconstruct(f'https://{account}.blob.core.windows.net/{container}',
                            env['RRB_READ_SAS'].lstrip('?'), env['RRB_WORM_PREFIX'],
                            env['RRB_RESTORE_CUTOFF'], env['RRB_LOCAL_REPO'])
        print(f'{count} versioned blobs downloaded')
    except Exception as exc:
        print(f'restore: {type(exc).__name__}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
