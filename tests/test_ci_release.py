"""Offline checks for version stamping and the final GitHub publication boundary."""
import json

import pytest

import ci_release as ci


def event(monkeypatch):
    for name, value in {
        'GITHUB_REPOSITORY': 'ZhiBai6/VideoVoice', 'GITHUB_REPOSITORY_ID': '1511996555',
        'GITHUB_EVENT_NAME': 'push', 'GITHUB_REF_TYPE': 'tag',
        'GITHUB_REF': 'refs/tags/v1.10.1', 'GITHUB_REF_NAME': 'v1.10.1', 'GITHUB_SHA': 'test-commit',
    }.items():
        monkeypatch.setenv(name, value)


@pytest.mark.parametrize('tag', ['v01.0.0', 'v1.0', 'v1.2.3-beta', '1.2.3', 'v1.0.0\n',
                                 'v1.a.0', 'v1.0.0/other', 'v1.0.100000'])
def test_invalid_tag(tag):
    with pytest.raises(ValueError):
        ci.parse_tag(tag)


def test_stamp_only_the_runner_copy(tmp_path, monkeypatch):
    event(monkeypatch)
    target = tmp_path/'app_version.py'
    target.write_text("VERSION='1.0.0'\nDEFAULT_REPO='ZhiBai6/VideoVoice'\n", 'utf8')
    ci.stamp(target, ci.release_version())
    assert target.read_text('utf8') == "VERSION='1.10.1'\nDEFAULT_REPO='ZhiBai6/VideoVoice'\n"
    ci.upgrade('1.10.1', '1.9.3')
    for previous in ('1.10.1', '1.11.0', '2.0.0'):
        with pytest.raises(ValueError):
            ci.upgrade('1.10.1', previous)


@pytest.mark.parametrize('name,value', [
    ('GITHUB_EVENT_NAME', 'pull_request'), ('GITHUB_EVENT_NAME', 'workflow_dispatch'),
    ('GITHUB_REF_TYPE', 'branch'), ('GITHUB_REF', 'refs/heads/v1.10.1'),
    ('GITHUB_REPOSITORY_ID', '12'), ('GITHUB_REPOSITORY', 'fork/VideoVoice'),
])
def test_no_publish_from_other_events(monkeypatch, name, value):
    event(monkeypatch)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        ci.release_version()


@pytest.mark.parametrize('fault', ['none', 'digest', 'moved-tag', 'newer-release'])
def test_draft_publish_gate(tmp_path, monkeypatch, fault):
    event(monkeypatch)
    monkeypatch.setattr(ci, 'ROOT', tmp_path)
    folder = tmp_path/'signed'
    folder.mkdir()
    files = [folder/n for n in ('full.zip', 'patch.zip', ci.FEED)]
    for f in files:
        f.write_bytes(f.name.encode('ascii'))
    sums = folder/ci.SUMS
    sums.write_text(''.join(ci.sha(f)+'  '+f.name+'\n' for f in files), 'ascii')
    assets = [dict(name=f.name, size=f.stat().st_size, digest='sha256:'+ci.sha(f),
                   state='uploaded') for f in files+[sums]]
    if fault == 'digest':
        assets[0]['digest'] = 'sha256:'+'0'*64
    manifest = {'version': '1.10.1', 'full': dict(name=files[0].name, sha256=ci.sha(files[0])),
                'patch': {'name': files[1].name, 'sha256': ci.sha(files[1]), 'from': '1.9.9'}}
    monkeypatch.setattr(ci, 'verified', lambda _: manifest)
    calls = []

    def api(route, *args):
        if route.startswith('commits/'):
            return {'sha': 'another-commit' if fault == 'moved-tag' else 'test-commit'}
        if route == 'releases/latest':
            newer = 'draft' in calls and fault == 'newer-release'
            return {'tag_name': 'v1.11.0' if newer else 'v1.9.9', 'draft': False, 'prerelease': False}
        assert route == 'releases/42'
        if args:
            assert 'PATCH' in args and 'draft=false' in args and 'make_latest=true' in args
            calls.append('publish')
            return {'draft': False, 'prerelease': False, 'tag_name': 'v1.10.1', 'html_url': 'test'}
        return {'draft': True, 'tag_name': 'v1.10.1', 'assets': assets}

    def gh(*args):
        assert args[:1] == ('release',)
        if args[1] == 'create':
            assert '--draft' in args and '--verify-tag' in args
            calls.append('draft')
            return ''
        assert args[1] == 'view'
        return json.dumps(dict(databaseId=42, isDraft=True, isPrerelease=False, tagName='v1.10.1'))

    monkeypatch.setattr(ci, 'api', api)
    monkeypatch.setattr(ci, 'gh', gh)
    if fault == 'none':
        ci.publish()
        assert calls == ['draft', 'publish']
    else:
        with pytest.raises(ValueError):
            ci.publish()
        assert 'publish' not in calls
        if fault == 'moved-tag':
            assert not calls
