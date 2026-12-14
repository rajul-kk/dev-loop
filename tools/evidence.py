"""Acceptance evidence: verify a task attempt's pinned manifest or build report (states: README.md)."""
import json
import subprocess
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from buildreport import digest


def inside(root, name):
    """The existing file root/name, refusing paths that leave root or are not spelled canonically."""
    root = Path(root).resolve()
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or path.relative_to(root).as_posix() != name:
        raise ValueError('noncanonical evidence path')
    return path


def snapshot(root, names):
    """{name: sha256} for declared inputs."""
    return {name: digest(inside(root, name).read_bytes()) for name in names}


def number(token):
    """A JSON decimal as an exact Fraction, refusing exponents no measured quantity needs."""
    d = Decimal(token)
    if abs(d.adjusted()) > 400:
        raise ValueError('number out of range')
    return Fraction(d)


def identity(m):
    """Digest of what the run was: task, attempt, command, toolchain, required tests and input bytes."""
    keys = ('task', 'attempt', 'command', 'toolchain', 'required')
    subject = {k: m[k] for k in keys}
    subject['inputs'] = {k: m['files'][k] for k in m['inputs']}
    return digest(json.dumps(subject, sort_keys=True).encode())


def reviewed(m):
    """The claim fields a review signs off."""
    return {k: m[k] for k in ('case', 'field', 'unit', 'claim', 'tolerance')}


def verify(root, manifest, pin, expected=None):
    """Check an external manifest digest, exact declared bytes and one direct numeric claim."""
    try:
        raw = manifest.read_bytes()
        if digest(raw) != pin:
            return 'stale'
        m = json.loads(raw, parse_float=number)
        if expected is not None and (m['task'], m['attempt']) != expected:
            return 'stale'
        files = m['files']
        if not all(isinstance(m[k], str) and m[k].strip() for k in
                   ('task', 'attempt', 'command', 'case', 'field', 'unit', 'toolchain')):
            return 'unknown'
        inputs = m['inputs']
        if not isinstance(inputs, list) or not inputs or not isinstance(files, dict):
            return 'unknown'
        if any(k in inputs for k in ('result.json', 'tests.json', 'review.json')):
            return 'unknown'
        if set(files) != {*inputs, 'result.json', 'tests.json', 'review.json'}:
            return 'unknown'
        if snapshot(root, inputs) != {k: files[k] for k in inputs}:
            return 'stale'
        records = {}
        for role in ('result', 'tests', 'review'):
            name = role + '.json'
            if (root / name).is_symlink():
                return 'unknown'
            data = (root / name).read_bytes()
            if digest(data) != files[name]:
                return 'stale'
            record = records[role] = json.loads(data, parse_float=number)
            if any(record[k] != m[k] for k in ('task', 'attempt')):
                return 'stale'
            if record.get('run_id') != m.get('run_id'):
                return 'stale'
            if record['subject'] != identity(m):
                return 'stale'
            if record['status'] != 'passed':
                return 'failed'
        if records['review']['artifacts'] != {k: files[k] for k in ('tests.json', 'result.json')}:
            return 'stale'
        required = m['required']
        if not isinstance(required, list) or not required or not all(isinstance(i, str) and i for i in required):
            return 'unknown'
        if any(records['tests']['outcomes'][i] != 'passed' for i in required):
            return 'failed'
        result = records['result']
        if any(result[k] != m[k] for k in ('case', 'unit', 'field')):
            return 'unsupported'
        value, claim, tolerance = result['value'], m['claim'], m['tolerance']
        if not all(type(x) in (Fraction, int) for x in (value, claim, tolerance)) or tolerance < 0:
            return 'unknown'
        if abs(value - claim) > tolerance:
            return 'unsupported'
        return 'valid' if records['review']['claim'] == reviewed(m) else 'stale'
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return 'unknown'


def check_review(root, policy, report, agent):
    """A frozen build report needs a passed review receipt by someone other than the author or claimant."""
    from buildreport import passed
    if report['checker'] != policy['checker'] or report['ref'] != policy['ref']:
        return 'stale'
    if report['outcome'] != 'clean' or not passed(report['contracts'], report['required_contracts']):
        return 'failed'
    review = inside(root, policy['review']).read_bytes()
    if digest(review) != policy['review_pin']:
        return 'stale'
    receipt = json.loads(review)
    if receipt['report'] != policy['pin'] or receipt['status'] != 'passed':
        return 'stale'
    def principal(name):
        return name.partition(':')[0].strip().casefold()
    writers = {principal(policy['author']), principal(agent)}
    reviewer = principal(receipt['reviewer'])
    return 'valid' if reviewer and '' not in writers and reviewer not in writers else 'failed'


def check_build(root, policy, tid, attempt, agent):
    """A pinned quality.py report for this attempt: clean, same environment and files, no new edges, tests passed."""
    import boundaries
    import buildreport

    raw = inside(root, policy['report']).read_bytes()
    if digest(raw) != policy['pin']:
        return 'stale'
    report = json.loads(raw)
    if report['task'] != tid or report['attempt'] != attempt:
        return 'stale'
    frozen = {'checker', 'contracts', 'required_contracts'} & report.keys()
    if frozen or {'checker', 'review', 'ref', 'review_pin', 'author'} & policy.keys():
        state = check_review(root, policy, report, agent)
        if state != 'valid':
            return state
    config = buildreport.profile(report['profile'])
    candidate, base = report['candidate'], report['base']
    if buildreport.assess(base, candidate) != 'clean' or report['outcome'] != 'clean':
        return 'failed'
    if any(set(run['outputs']) != set(config['outputs']) for side in (base, candidate) for run in side['runs']):
        return 'failed'
    current = buildreport.fingerprint()
    if frozen:
        current['worker'] = candidate['environment']['worker']
    if candidate['environment'] != current:
        return 'stale'
    files = buildreport.snapshot(root, None, config['paths'])
    if {k: digest(v) for k, v in files.items()} != candidate['files']:
        return 'stale'
    rules = boundaries.compare(base['scan'], candidate['scan'], config['policy'])
    if rules['new'] or rules['new_cycles'] or rules['expired']:
        return 'failed'
    results = candidate['runs'][0]['tests']
    for selector in config['tests']:
        name = Path(selector.split('::')[0]).as_posix() + selector[len(selector.split('::')[0]):]
        matches = [value for k, value in results.items() if name == '.' or k == name or
                   k.startswith((name + '::', name + '[', name + '/'))]
        if not matches or any(value != 'passed' for value in matches):
            return 'failed'
    return 'valid'


def validate(graph, tid, task):
    """The evidence state of a claimed task's `acceptance` policy; any unreadable or malformed link is unknown."""
    try:
        graph = Path(graph).resolve()
        policy = task['acceptance']
        attempt = task['claim']['attempt']
        if not attempt:
            return 'unknown'
        if 'report' in policy and 'manifest' not in policy:
            return check_build(graph.parent, policy, tid, attempt, task['claim'].get('agent'))
        if 'report' in policy:
            return 'unknown'
        manifest = inside(graph.parent, policy['manifest'])
        return verify(manifest.parent, manifest, policy['pin'], (tid, attempt))
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError, AttributeError, IndexError):
        return 'unknown'
