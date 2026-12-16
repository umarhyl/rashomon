from pathlib import Path
import pytest


def test_selects_each_blob_version_before_cutoff_and_downloads(tmp_path):
    from restore.blobs import reconstruct

    listing = b'''<EnumerationResults><Blobs>
      <Blob><Name>prod-01/config</Name><VersionId>2026-01-01T00:00:00.0000000Z</VersionId></Blob>
      <Blob><Name>prod-01/config</Name><VersionId>2026-01-03T00:00:00.0000000Z</VersionId></Blob>
      <Blob><Name>prod-01/snapshots/abc</Name><VersionId>2026-01-02T00:00:00.0000000Z</VersionId></Blob>
    </Blobs><NextMarker /></EnumerationResults>'''
    calls = []
    def fetch(url):
        calls.append(url)
        return listing if 'comp=list' in url else b'content'
    count = reconstruct('https://account.blob.core.windows.net/container', 'sp=rl',
                        'prod-01', '2026-01-02T12:00:00Z', tmp_path, fetch)
    assert count == 2
    assert (tmp_path / 'config').read_bytes() == b'content'
    assert (tmp_path / 'snapshots/abc').read_bytes() == b'content'
    assert '2026-01-03' not in '\n'.join(calls[1:])
    assert all('versionid=' in url for url in calls[1:])


def test_rejects_blob_path_escape(tmp_path):
    from restore.blobs import reconstruct
    listing = b'<EnumerationResults><Blobs><Blob><Name>prod-01/../escape</Name><VersionId>2026-01-01T00:00:00Z</VersionId></Blob></Blobs></EnumerationResults>'
    with pytest.raises(ValueError):
        reconstruct('https://account.blob.core.windows.net/container', 'sp=rl',
                    'prod-01', '2026-01-02T00:00:00Z', tmp_path, lambda _: listing)


def test_fetches_all_pages_and_ignores_newer_versions(tmp_path):
    from restore.blobs import reconstruct
    page1 = b'<EnumerationResults><Blobs><Blob><Name>prod-01/config</Name><VersionId>2026-01-01T00:00:00Z</VersionId></Blob></Blobs><NextMarker>next</NextMarker></EnumerationResults>'
    page2 = b'<EnumerationResults><Blobs><Blob><Name>prod-01/late</Name><VersionId>2026-01-03T00:00:00Z</VersionId></Blob></Blobs><NextMarker /></EnumerationResults>'
    def fetch(url):
        if 'comp=list' not in url:
            return b'content'
        return page2 if 'marker=next' in url else page1
    assert reconstruct('https://a.blob.core.windows.net/c', 'sp=rl', 'prod-01',
                       '2026-01-02T00:00:00Z', tmp_path, fetch) == 1
    assert not (tmp_path / 'late').exists()


def test_rejects_nonempty_repository_directory(tmp_path):
    from restore.blobs import reconstruct
    (tmp_path / 'existing').write_text('preserve')
    listing = b'<EnumerationResults><Blobs><Blob><Name>prod-01/config</Name><VersionId>2026-01-01T00:00:00Z</VersionId></Blob></Blobs></EnumerationResults>'
    with pytest.raises(ValueError):
        reconstruct('https://a.blob.core.windows.net/c', 'sp=rl', 'prod-01',
                    '2026-01-02T00:00:00Z', tmp_path, lambda _: listing)
    assert (tmp_path / 'existing').read_text() == 'preserve'


def test_restored_tree_uses_snapshot_source_path():
    from restore.blobs import snapshot_tree
    rows = [{'id': 'abcd1234', 'paths': ['/mnt/pull/app-01']}]
    assert snapshot_tree(rows, 'abcd1234') == 'mnt/pull/app-01'
    with pytest.raises(ValueError):
        snapshot_tree([{'id': 'abcd1234', 'paths': ['/mnt/../outside']}], 'abcd1234')
    with pytest.raises(ValueError):
        snapshot_tree([{'id': 'abcd1234', 'paths': ['/one', '/two']}], 'abcd1234')
