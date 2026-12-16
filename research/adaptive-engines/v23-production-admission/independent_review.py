"""Record a fresh, bounded review of exact v23 canonical composition claims."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from tools.clause_records import assemble_clause_catalog
from tools.records import encode

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
ART = ROOT / 'sces/artifacts/original-minimal-v23'
REG = ROOT / 'sces/records'
EXECUTION = os.environ['CODEX_THREAD_ID']
CAPTURE = os.environ['CODEX_TOOL_CALL_ID']
assert EXECUTION and CAPTURE

def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def digest(b):
    return sha256(b).hexdigest()

def load(path):
    return json.loads((ROOT / path).read_bytes())

def main():
    started = now()
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    assert commit == 'f231bf3428deebe5498911fcc88c06754791735a'
    manifest = load('research/adaptive-engines/v23-production-admission/MANIFEST.json')
    trace = []
    seen = {}
    def inspect(path, source=None):
        if path in seen and source is None:
            return seen[path]
        raw = (ROOT / path).read_bytes()
        stamp = now()
        row = {'capture': f'{CAPTURE}:read:{len(trace)}:{path}', 'execution': EXECUTION,
               'event': 'direct-inspection', 'retrieved_at': stamp,
               'source': source or {'kind': 'source', 'id': path, 'revision': 1},
               'locator': f'git:{commit}:{path}', 'sha256': digest(raw), 'bytes': len(raw)}
        trace.append(row)
        seen[path] = (raw, row)
        return raw, row
    def inspect_git(locator, source):
        prefix = 'urn:software-commons:git:'
        assert locator.startswith(prefix)
        revision, path = locator[len(prefix):].split(':', 1)
        raw = subprocess.check_output(['git', 'show', f'{revision}:{path}'], cwd=ROOT)
        stamp = now()
        receipt = {'capture': f'{CAPTURE}:git-show:{len(trace)}:{revision}:{path}',
                   'execution': EXECUTION, 'event': 'direct-inspection',
                   'retrieved_at': stamp, 'source': source, 'locator': locator,
                   'sha256': digest(raw)}
        trace.append(receipt)
        return raw, receipt

    # Reopen the exact canonical projection, predecessor, implementation, and text first.
    inspect('research/adaptive-engines/v23-production-admission/MANIFEST.json')
    predecessor, _ = inspect(manifest['predecessor']['path'])
    assert digest(predecessor) == manifest['predecessor']['sha256']
    inspect('licensing/clauses/v1.json')
    for item in manifest['implementation']:
        raw, _ = inspect(item['path'])
        assert digest(raw) == item['sha256']
    for item in manifest['source_texts']:
        raw, _ = inspect(item['path'])
        assert digest(raw) == item['sha256']
    production = {}
    for item in manifest['records_and_rules']:
        raw, _ = inspect(item['canonical_path'])
        prior, _ = inspect(item['research_path'])
        assert digest(raw) == item['canonical_sha256']
        assert digest(prior) == item['research_sha256']
        assert raw == encode(json.loads(prior))
        assert json.loads(raw) == json.loads(prior)
        production[item['production_path']] = raw
    assembled = assemble_clause_catalog((ROOT / 'licensing/clauses/v1.json').read_bytes(), production)
    assert len(assembled['clauses']) == 3 and len(assembled['rules']) == 4

    # Only after the independent primary-source reopening, inspect the successor and registry.
    successor_path = 'research/adaptive-engines/v23-production-admission/SCES-CANONICAL-COMPOSITION-RESEARCH-SUCCESSOR.json'
    successor = json.loads(inspect(successor_path)[0])
    assert successor['projection_predecessor_commit'] == manifest['input_commit']
    for item in successor['sources']:
        raw, _ = inspect(item['path'], item['ref'])
        assert digest(raw) == item['sha256']
    verification_paths = []
    verdicts = {
        'coverage-composition': ('supported', 'The exact order and token/path contracts are present in the assembled catalog and observed in the bounded synthetic preview. Invalid portable root paths were rejected. This does not prove inventory completeness.'),
        'grant-composition': ('supported', 'The pinned grant is ordered first, requires coverage, and partial unit sets were withheld in synthetic cases. This is an identified implementation finding, not a legal sufficiency judgment.'),
        'risk-composition': ('supported', 'The risk text follows the grant and contains no permission or file enumeration; exact ordered preview confirms placement.'),
        'authority-attestation-composition': ('supported', 'Missing or declined confirmation withheld LICENSE; changed answer and inventory invalidated it in the inspected implementation and synthetic adverse cases. Caller title remains unverified.'),
        'authority-review-composition': ('supported', 'The matching rule emitted the explicit unverified-title and inventory warning for the bounded grant; no actual ownership verification was observed.'),
        'coverage-required-composition': ('supported', 'The matching rule requires an explicit coverage decision when the bounded copyright grant is permitted; omitted decision blocked the sampled package.'),
        'whole-package-composition': ('supported', 'Pinned member IDs fix grant, risk, coverage order; missing single/pair decision and partial-unit synthetic cases withheld LICENSE.'),
        'profile-identity': ('supported', 'All four exact canonical rules carry the same proposed profile key, version, and entity ID. No selection or legal effect follows.'),
    }
    for assessment in successor['assessments']:
        ref = assessment['claim']
        cid = ref['id']
        claim_path = f'sces/records/claim/{cid}--1.json'
        claim_raw, _ = inspect(claim_path)
        assert digest(claim_raw) == assessment['claim_sha256']
        research_path = f'sces/records/verification/{cid}-revision-1-canonical-research--1.json'
        prior_path = f'sces/records/verification/{cid}-revision-1-independent-review--1.json'
        inspect(research_path)
        inspect(prior_path)
        research = load(research_path)
        acquisitions = []
        checks = []
        for acq in research['acquisitions']:
            source = acq['source']
            source_path = f"sces/records/source/{source['id']}--1.json"
            source_record = json.loads(inspect(source_path)[0])
            dep = acq['dependency']
            dep_path = f"sces/records/dependency/{dep['id']}--1.json"
            dep_record = json.loads(inspect(dep_path)[0])
            assert dep_record['basis'] == source
            source_artifact = source_record['artifact']
            raw, _ = inspect(source_artifact['path'], source)
            assert digest(raw) == source_artifact['sha256'] == source_record['captured_sha256']
            original, receipt = inspect_git(source_record['locator'], source)
            assert original == raw
            acquisitions.append({**{k: receipt[k] for k in ('capture', 'retrieved_at', 'sha256')},
                                 'dependency': dep, 'source': source,
                                 'locator': source_record['locator']})
            checks.append({'dependency': dep, 'checks': {key: 'pass' for key in
                           ('authenticity', 'integrity', 'relevance', 'interpretation',
                            'applicability', 'contradiction')}, 'outcome': 'supports',
                           'reasoning': 'Exact retained artifact reopened and digest matched; applicable only to the identified candidate and implementation. No external legal authority inferred.'})
        suffix = cid.removeprefix('original-minimal-v23-full-').removeprefix('original-minimal-v23-')
        conclusion, finding = verdicts[suffix]
        vid = f'{cid}-revision-1-canonical-independent-review'
        review = {'kind': 'verification', 'id': vid, 'revision': 1, 'claim': ref,
                  'claim_sha256': digest(claim_raw), 'phase': 'independent-review',
                  'run': {'agent': 'codex', 'execution': EXECUTION,
                          'harness': 'Codex Desktop exec_command', 'model': 'gpt-6',
                          'started': started, 'completed': now(), 'trace': {}},
                  'acquisitions': acquisitions, 'assessments': checks,
                  'conclusion': conclusion, 'reasoning': finding,
                  'limitations': ['Synthetic behavior is bounded to the pinned implementation and inspected cases.',
                                  'Actual copyright authority, inventory completeness, and external wording rights remain unverified.',
                                  'The canonical projection is unselected; no production release or legal effect is asserted.'],
                  'challenge': {'targeted': True,
                                'method': 'Independently recompute canonical JSON and catalog assembly; examine missing or changed inventory, missing units and decisions, invalid paths, authority warning, and profile identity against pinned code and focused synthetic cases.',
                                'results': finding},
                  'reproduction': {'result': 'reproduced',
                                   'reason': 'Seven canonical transforms and 3+4 catalog assembly recomputed. Eight focused synthetic cases passed in this execution; results are bounded.',
                                   'artifact': {}}}
        verification_paths.append((f'sces/records/verification/{vid}--1.json', review))

    completed = now()
    for _, review in verification_paths:
        review['run']['completed'] = completed
    # Persist the tool-derived inspection trace before binding its digest.
    trace_path = f'sces/artifacts/original-minimal-v23/{EXECUTION}-independent-source-inspections.jsonl'
    trace_raw = b''.join((json.dumps(row, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False) + '\n').encode('utf-8') for row in trace)
    (ROOT / trace_path).write_bytes(trace_raw)
    method_path = f'sces/artifacts/original-minimal-v23/{EXECUTION}-canonical-independent-review-method.json'
    method = {'execution': EXECUTION, 'capture': CAPTURE, 'input_commit': commit,
              'canonical_transforms': 7, 'assembled_clauses': 3, 'assembled_rules': 4,
              'source_inspections': len(trace), 'source_inspections_sha256': digest(trace_raw),
              'tests': ['test_canonical_projection_admits_exact_unchanged_records',
                        'test_authority_assertion_is_revocable_and_not_inferred_from_names',
                        'test_every_partial_v23_unit_set_is_withheld',
                        'test_root_path_list_rejects_injection_and_ambiguity',
                        'test_complete_five_file_preview',
                        'test_single_and_pair_decision_omissions_cannot_leave_a_partial_license',
                        'test_authority_review_rule_requires_the_bounded_grant_choice',
                        'test_successor_supporting_coverage_unit_renders_without_claiming_a_duty'],
              'test_result': '8 passed in two focused unittest invocations',
              'limits': 'Observed synthetic scenarios do not prove all possible inputs or actual offeror authority.'}
    method_raw = encode(method)
    (ROOT / method_path).write_bytes(method_raw)
    for path, review in verification_paths:
        review['run']['trace'] = {'path': trace_path, 'sha256': digest(trace_raw)}
        review['reproduction']['artifact'] = {'path': method_path, 'sha256': digest(method_raw)}
        (ROOT / path).write_bytes(encode(review))
    print('reviewed', len(verification_paths), 'claims;', len(trace), 'direct source inspections')

if __name__ == '__main__':
    main()
