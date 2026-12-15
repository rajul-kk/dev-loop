"""Acceptance evidence: seeded faults against a pinned manifest, fenced completion and build-report policies."""
import json
import re
import subprocess
from datetime import timedelta

import pytest

import buildreport
import evidence as c
import taskgraph as tg


def write(path, obj):
    """Write obj as JSON, a string '#token#' as that raw number, and return its digest."""
    data = re.sub(r'"#(.*?)#"', r'\1', json.dumps(obj, sort_keys=True)).encode()
    path.write_bytes(data)
    return c.digest(data)


def evidence(root, attempt='1', claim=301, tolerance=0.01, value=301, run_id='r1'):
    """Build a valid manifest under root, then verify it against each seeded fault; {fault: state}."""
    inputs = ['run.py', 'helper.py', 'profile.json']
    for name in inputs:
        (root / name).write_text('{}' if name.endswith('json') else 'x = 1')
    run = {'task': 'demo', 'attempt': attempt, **({'run_id': run_id} if run_id else {})}
    m = dict(**run, command='python run.py', toolchain='v1', required=['check'], inputs=inputs,
             files=c.snapshot(root, inputs), case='a', field='peak', unit='K', claim=claim, tolerance=tolerance)
    record = dict(**run, status='passed', subject=c.identity(m))
    records = {'result': dict(record, case='a', field='peak', unit='K', value=value),
               'tests': dict(record, outcomes={'check': 'passed'}), 'review': record}
    for role, row in records.items():
        if role == 'review':
            row['claim'] = c.reviewed(m)
            row['artifacts'] = {k: m['files'][k] for k in ('tests.json', 'result.json')}
        m['files'][role + '.json'] = write(root / (role + '.json'), row)
    manifest = root / 'manifest.json'
    pin = write(manifest, m)
    results = {'intact': c.verify(root, manifest, pin)}
    write(root / 'unrelated', 1)
    results['unrelated'] = c.verify(root, manifest, pin)
    for name in [*m['files'], manifest.name]:
        path = root / name
        raw = path.read_bytes()
        path.write_bytes(raw + b' ')
        results['changed:' + name] = c.verify(root, manifest, pin)
        path.unlink()
        results['deleted:' + name] = c.verify(root, manifest, pin)
        path.write_bytes(raw)
    for key, value in {'case': 'b', 'field': 'mean', 'unit': 'C', 'claim': 302, 'command': 'other',
                           'toolchain': 'v2', 'attempt': '2', 'run_id': 'r0', 'tolerance': -1, 'claim-within-tolerance': 301.005}.items():
        field = 'claim' if key == 'claim-within-tolerance' else key
        results[key] = c.verify(root, manifest, write(manifest, {**m, field: value}))
    results['run_id-dropped'] = c.verify(root, manifest, write(manifest, {k: v for k, v in m.items() if k != 'run_id'}))
    edited = write(root / 'result.json', dict(records['result'], value=302))
    altered = dict(m, claim=302, files={**m['files'], 'result.json': edited})
    results['paired-edit'] = c.verify(root, manifest, write(manifest, altered))
    write(root / 'result.json', records['result'])
    for role, changes in [('tests', {'outcomes': {'check': 'skipped'}}), ('review', {'status': 'failed'}),
                          ('result', {'value': float('nan')})]:
        name = role + '.json'
        changed = write(root / name, {**records[role], **changes})
        altered = dict(m, files={**m['files'], name: changed})
        if role == 'result':
            results['old-review'] = c.verify(root, manifest, write(manifest, altered))
        if role != 'review':
            artifacts = {**record['artifacts'], name: changed}
            altered['files']['review.json'] = write(root / 'review.json', dict(record, artifacts=artifacts))
        results[role] = c.verify(root, manifest, write(manifest, altered))
        write(root / 'review.json', record)
        write(root / name, records[role])
    write(manifest, m)
    return results


def test_every_seeded_fault_is_refused_and_untouched_controls_pass(tmp_path):
    states = evidence(tmp_path)
    assert {k for k, v in states.items() if v == 'valid'} == {'intact', 'unrelated'}
    for name in ('run.py', 'helper.py', 'profile.json', 'result.json', 'tests.json', 'review.json', 'manifest.json'):
        assert (states['changed:' + name], states['deleted:' + name]) == ('stale', 'unknown'), name
    claims = ('case', 'field', 'unit', 'claim')
    assert {k: states[k] for k in claims} == dict.fromkeys(claims, 'unsupported')
    stale = ('command', 'toolchain', 'attempt', 'run_id', 'run_id-dropped', 'claim-within-tolerance', 'paired-edit', 'old-review')
    assert {k: states[k] for k in stale} == dict.fromkeys(stale, 'stale')
    assert [states[k] for k in ('tests', 'review', 'result', 'tolerance')] == ['failed', 'failed', 'unknown', 'unknown']


def test_evidence_without_any_run_id_still_verifies(tmp_path):
    assert evidence(tmp_path, run_id=None)['intact'] == 'valid'


@pytest.mark.parametrize('value, claim, tolerance, expected', [
    (301, 301.1, 0.1, 'valid'), (301, 301.10001, 0.1, 'unsupported'), (-1e-28, 1, 1, 'unsupported'),
    ('#301.10000000000001#', 301, 0.1, 'unsupported'), ('#1e-999#', 0, 1, 'unknown')])
def test_tolerance_is_compared_exactly(tmp_path, value, claim, tolerance, expected):
    assert evidence(tmp_path, claim=claim, tolerance=tolerance, value=value)['intact'] == expected


def test_policy_paths_stay_under_the_graph_directory(tmp_path):
    evidence(tmp_path)
    (tmp_path / 'sub').mkdir()
    pin = c.digest((tmp_path / 'manifest.json').read_bytes())
    task = {'claim': {'attempt': '1'}, 'acceptance': {'manifest': 'manifest.json', 'pin': pin}}
    assert c.validate(tmp_path / 'tasks.json', 'demo', task) == 'valid'
    for graph, name in [(tmp_path / 'sub' / 'tasks.json', '../manifest.json'),
                        (tmp_path / 'tasks.json', 'sub/../manifest.json'),
                        (tmp_path / 'tasks.json', str(tmp_path / 'manifest.json'))]:
        task['acceptance']['manifest'] = name
        assert c.validate(graph, 'demo', task) == 'unknown', name


def test_protected_completion_needs_the_live_attempt_and_valid_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(tg.eventlog, 'emit', lambda *_a, **_k: None)
    graph = tmp_path / 'tasks.json'
    tg.save(graph, {'demo': {'status': 'todo', 'acceptance': {}}, 'plain': {'status': 'todo'}})
    start = tg.now()
    old = tg.claim(graph, 'demo', 'a', hours=1, at=start)['attempt']
    with pytest.raises(SystemExit, match='already claimed'):
        tg.claim(graph, 'demo', 'a', at=start)
    later = start + timedelta(hours=1)
    with pytest.raises(SystemExit, match='expired'):
        tg.claim(graph, 'demo', 'a', renew=True, at=later, attempt=old)
    attempt = tg.claim(graph, 'demo', 'a', at=later)['attempt']
    assert attempt != old
    evidence(tmp_path, attempt)
    manifest = tmp_path / 'manifest.json'
    tasks = tg.load(graph)
    tasks['demo']['acceptance'] = {'manifest': manifest.name, 'pin': c.digest(manifest.read_bytes())}
    tg.save(graph, tasks)
    for token in (None, old):
        with pytest.raises(SystemExit, match='attempt'):
            tg.finish(graph, 'demo', 'done', 'a', at=later, attempt=token)
    with pytest.raises(SystemExit, match='acceptance'):
        tg.set_status(graph, 'demo', 'done')
    helper = tmp_path / 'helper.py'
    raw = helper.read_bytes()
    helper.write_text('changed')
    with pytest.raises(SystemExit, match='stale'):
        tg.finish(graph, 'demo', 'done', 'a', at=later, attempt=attempt)
    helper.write_bytes(raw)

    def drop_policy(path, tid, task):
        tasks = tg.load(path)
        tasks[tid].pop('acceptance')
        tg.save(path, tasks)
        return 'valid'
    with monkeypatch.context() as patch:
        patch.setattr(c, 'validate', drop_policy)
        with pytest.raises(SystemExit, match='changed during verification'):
            tg.finish(graph, 'demo', 'done', 'a', at=later, attempt=attempt)
    tg.save(graph, tasks)
    tg.finish(graph, 'demo', 'done', 'a', at=later, attempt=attempt)
    assert tg.load(graph)['demo']['accepted'] == {'attempt': attempt, 'digest': tasks['demo']['acceptance']['pin']}
    plain = tg.claim(graph, 'plain', 'a', hours=1, at=start)['attempt']        # unprotected tasks keep the old rules
    assert tg.claim(graph, 'plain', 'a', renew=True, at=later)['attempt'] == plain
    tg.finish(graph, 'plain', 'done', 'a', at=later)


def test_build_report_policy_checks_review_independence_and_nonleaf_tests(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(buildreport, 'fingerprint', lambda: {'worker': 'local'})
    monkeypatch.setattr(buildreport, 'snapshot',
                        lambda root, *_: {'x.py': (root / 'x.py').read_bytes()} if root.is_absolute() else {})
    (tmp_path / 'x.py').write_bytes(b'x')
    config = {'paths': ['.'], 'roots': ['.'], 'outputs': [], 'external': [], 'policy': {},
              'tests': ['tests', 'tests/test_x.py::test_param']}
    run = {'tests': {'tests/test_x.py::test_param[1]': 'passed'}, 'outputs': {}, 'rc': 0}
    side = {'scan': {'files': [], 'edges': [], 'errors': [], 'unresolved': []}, 'environment': {'worker': 'local'},
            'files': {'x.py': c.digest(b'x')}, 'runs': [run, run]}
    report = {'task': 'x', 'attempt': 'abc', 'profile': config, 'candidate': side, 'base': side, 'outcome': 'clean'}
    policy = {'report': 'build.json', 'pin': write(tmp_path / 'build.json', report)}
    task = {'claim': {'attempt': 'abc', 'agent': 'worker:123'}, 'acceptance': policy}
    assert c.validate('tasks.json', 'x', task) == 'valid'
    for changes in ({'outcome': 'regression'}, {'profile': dict(config, outputs=['out.bin'])}):
        policy['pin'] = write(tmp_path / 'build.json', report | changes)
        assert c.validate('tasks.json', 'x', task) == 'failed', changes
    policy['pin'] = write(tmp_path / 'build.json', report)
    side['environment']['worker'] = 'frozen'
    report.update(checker='bundle', ref='baseline', outcome='clean', contracts=[run, run],
                  required_contracts=list(run['tests']))
    policy.update(checker='bundle', ref='baseline', author='writer', review='review.json',
                  pin=write(tmp_path / 'build.json', report))
    receipt = {'status': 'passed', 'reviewer': 'independent', 'report': policy['pin']}
    for changes, expected in [({'report': 'previous'}, 'stale'), ({'reviewer': 'writer'}, 'failed'),
                              ({'reviewer': ' WRITER:abc '}, 'failed'), ({'reviewer': 'worker:99'}, 'failed'),
                              ({'status': 'pending'}, 'stale'), ({}, 'valid')]:
        policy['review_pin'] = write(tmp_path / 'review.json', receipt | changes)
        assert c.validate('tasks.json', 'x', task) == expected
    for field in ('checker', 'ref'):
        with monkeypatch.context() as patch:
            patch.setitem(policy, field, 'wrong')
            assert c.validate('tasks.json', 'x', task) == 'stale'
    run['tests']['tests/test_x.py::test_param[2]'] = 'skipped'
    policy['pin'] = write(tmp_path / 'build.json', report)
    assert c.validate('tasks.json', 'x', task) == 'failed'
    del run['tests']['tests/test_x.py::test_param[2]']
    policy['pin'] = write(tmp_path / 'build.json', report)

    def failed(*_args):
        raise subprocess.CalledProcessError(1, 'git')
    monkeypatch.setattr(buildreport, 'snapshot', failed)
    assert c.validate('tasks.json', 'x', task) == 'unknown'


def test_lock_waits_out_a_windows_delete_pending_lock(tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace
    calls, original = [], tg.try_lock

    def race(path):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError('delete pending')
        return original(path)
    monkeypatch.setattr(tg, 'try_lock', race)
    monkeypatch.setattr(tg, 'os', SimpleNamespace(**dict(vars(os), name='nt')))
    with tg.locked(tmp_path / 'ledger'):
        assert len(calls) == 2


def test_a_protected_done_suspended_past_its_lease_is_undone(tmp_path, monkeypatch):
    monkeypatch.setattr(tg.eventlog, 'emit', lambda *_a, **_k: None)
    monkeypatch.setattr(c, 'validate', lambda *_a: 'valid')
    graph = tmp_path / 'tasks.json'
    tg.save(graph, {'demo': {'status': 'todo', 'acceptance': {'manifest': 'm.json', 'pin': 'p'}}})
    start = tg.now().replace(microsecond=0)
    attempt = tg.claim(graph, 'demo', 'a', hours=1, at=start)['attempt']
    for lands, undone in ((3600, True), (3599, False)):     # checked live, then the write lands at or before expiry
        clock = iter([start, start, start, start + timedelta(seconds=lands)])   # live up to the write itself
        monkeypatch.setattr(tg, 'now', lambda: next(clock))
        if undone:
            with pytest.raises(SystemExit, match='lease expired before'):
                tg.finish(graph, 'demo', 'done', 'a', attempt=attempt)
            assert tg.load(graph)['demo']['status'] == 'running' and tg.load(graph)['demo']['claim']['attempt'] == attempt
        else:
            tg.finish(graph, 'demo', 'done', 'a', attempt=attempt)
            assert tg.load(graph)['demo']['status'] == 'done'
    tg.save(graph, {'demo': {'status': 'todo', 'acceptance': {'manifest': 'm.json', 'pin': 'p'}}})
    attempt = tg.claim(graph, 'demo', 'a', hours=1, at=start)['attempt']
    clock = iter([start, start, start + timedelta(seconds=3600)])   # expired before the write: never published
    monkeypatch.setattr(tg, 'now', lambda: next(clock))
    saves = []
    monkeypatch.setattr(tg, 'save', lambda *a: saves.append(a))
    with pytest.raises(SystemExit, match='lease expired; claim again'):
        tg.finish(graph, 'demo', 'done', 'a', attempt=attempt)
    assert saves == []

