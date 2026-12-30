from __future__ import annotations

import importlib.util
from pathlib import Path

MODULE_PATH = Path('scripts/master_monday/publish_master_monday_outputs.py')
spec = importlib.util.spec_from_file_location('publish_master_monday_outputs', MODULE_PATH)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(module)


def packet(*, generated='2026-09-15T08:00:00Z', ids=None, contradictions=None):
    return {
        'contract': 'MASTER_MONDAY_LEARNING_PACKET_v1',
        'generated_at_utc': generated,
        'live_consumption_allowed': False,
        'new_learning': [{'semantic_identity': item} for item in (ids or [])],
        'negative_findings': [],
        'range_context': [],
        'contradictions': contradictions or [],
        'method_improvement_candidates': [],
        'strengthened': [],
        'weakened': [],
    }


def receipt(at='2026-09-15T09:00:00Z'):
    return {'created_unix': int(module.parse_time(at).timestamp())}


def test_no_incremental_input_is_evaluable_false():
    context = {'experiment_learning': {'active_candidates': [{'semantic_identity': 'A'}]}}
    impact = module.build_learning_decision_impact(context, packet(ids=['A']), receipt(), 2026, 38, 'success')
    assert impact['assessment_status'] == 'EVALUABLE_NO_INCREMENTAL_INPUT'
    assert impact['learning_input_present'] is True
    assert impact['changed_calibration_decision'] is False
    assert impact['exact_input_responsible'] == []
    assert impact['potential_incremental_inputs'] == []


def test_novel_input_is_not_falsely_scored_as_zero_value():
    context = {'experiment_learning': {'active_candidates': [{'semantic_identity': 'A'}]}}
    impact = module.build_learning_decision_impact(context, packet(ids=['A', 'B']), receipt(), 2026, 38, 'success')
    assert impact['assessment_status'] == 'NOT_EVALUABLE_NOVEL_INPUT_NOT_CONSUMED'
    assert impact['changed_calibration_decision'] is None
    assert impact['potential_incremental_inputs'] == ['B']
    assert impact['automatic_deletion'] is False


def test_structured_delta_without_semantic_identity_remains_not_evaluable():
    context = {'experiment_learning': {}}
    impact = module.build_learning_decision_impact(context, packet(contradictions=[{'claim': 'x'}]), receipt(), 2026, 38, 'success')
    assert impact['assessment_status'] == 'NOT_EVALUABLE_NOVEL_INPUT_NOT_CONSUMED'
    assert impact['changed_calibration_decision'] is None
    assert impact['potential_incremental_inputs'] == ['NONEMPTY:contradictions']


def test_late_packet_is_excluded_prospectively():
    context = {'experiment_learning': {}}
    impact = module.build_learning_decision_impact(
        context,
        packet(generated='2026-09-15T10:00:00Z', ids=['B']),
        receipt('2026-09-15T09:00:00Z'),
        2026,
        38,
        'success',
    )
    assert impact['assessment_status'] == 'NOT_EVALUABLE_LATE_PACKET'
    assert impact['changed_calibration_decision'] is None


def test_missing_packet_is_not_counted_as_zero_value():
    impact = module.build_learning_decision_impact({}, None, receipt(), 2026, 38, 'success')
    assert impact['assessment_status'] == 'NO_VALID_LEARNING_INPUT'
    assert impact['learning_input_present'] is False
    assert impact['changed_calibration_decision'] is None


def test_owner_model_budget_hold_and_unknown_eligibility_are_not_zero_learning():
    context = {'experiment_learning': {'active_candidates': [{'semantic_identity': 'A'}]}}
    for status, expected in (
        ('owner_model_budget_hold', 'NOT_EVALUABLE_OWNER_MODEL_BUDGET_HOLD'),
        ('eligibility_unknown', 'NOT_EVALUABLE_ELIGIBILITY_UNKNOWN'),
    ):
        impact = module.build_learning_decision_impact(context, packet(ids=['A']), {}, 2026, 52, status)
        assert impact['assessment_status'] == expected
        assert impact['changed_calibration_decision'] is None
        assert impact['learning_input_present'] is True


def test_no_model_call_rejects_even_empty_residual_api_artifacts(tmp_path, monkeypatch):
    import json
    import sys
    import pytest
    monkeypatch.chdir(tmp_path)
    for name in ('freeze', 'preflight', 'context'):
        (tmp_path / (name + '.json')).write_text(json.dumps({}))
    for file_flag in ('--api-output', '--api-receipt'):
        stale = tmp_path / 'residual.json'
        stale.write_text('{}')
        for status in ('owner_model_budget_hold', 'eligibility_unknown'):
            monkeypatch.setattr(sys, 'argv', [str(MODULE_PATH), '--freeze', 'freeze.json',
                '--preflight', 'preflight.json', '--context', 'context.json',
                '--api-status', status, '--output-dir', 'out', file_flag, str(stale)])
            with pytest.raises(ValueError, match='NO_MODEL_CALL_WITH_API_ARTIFACT'):
                module.main()
            assert not (tmp_path / 'out').exists()


def test_hold_keeps_distinct_eligibility_and_disables_paid_steps():
    root = Path(__file__).resolve().parents[2]
    weekly = (root / '.github/workflows/weekly-api-calibration-shadow.yml').read_text()
    review = (root / '.github/workflows/weekly-sol-adversarial-review.yml').read_text()
    for prefix in ('      - name: Run Terra calibration\n        id: api\n', '      - name: Enforce weekly calibration lane and global budgets\n'):
        block = weekly.split(prefix, 1)[1].split('      - name:', 1)[0]
        assert 'if: ${{ false }}' in block
    assert "FORCE_REISSUE: ${{ false && (github.event_name == 'workflow_dispatch' && github.actor == github.repository_owner && inputs.force_reissue) }}" in weekly
    skipped = weekly.split('      - name: Write zero-cost no-eligible-input receipt\n', 1)[1].split('      - name:', 1)[0]
    assert "if: steps.eligibility.outputs.eligible == 'false'" in skipped
    assert 'true) echo owner_model_budget_hold' in weekly
    assert 'false) echo skipped' in weekly
    assert '*) echo eligibility_unknown' in weekly
    assert "print('run_review=false')" in review
    assert "OWNER_MODEL_BUDGET_HOLD" in review


def test_strict_eligibility_actual_workflow_program(tmp_path):
    import json
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[2]
    text = (root / '.github/workflows/weekly-api-calibration-shadow.yml').read_text()
    block = text.split('      - name: Determine calibration eligibility\n',1)[1].split('      - name:',1)[0]
    program = block.split("python - <<'PY' | tee runtime/weekly-calibration/eligibility.txt\n",1)[1].split('          PY\n',1)[0]
    program = '\n'.join(line.removeprefix('          ') for line in program.splitlines())+'\n'
    path = tmp_path / 'runtime/weekly-calibration/context.json'
    path.parent.mkdir(parents=True)
    missing = object()
    cases = [(missing, 'unknown'), ('{broken', 'unknown'), ('[]', 'unknown'), ('{}', 'unknown')]
    cases += [(json.dumps({'daily_director_count': x}), 'unknown') for x in
              [None,True,False,'0','3',-1,0.0,1.0,[],{}]]
    cases += [(json.dumps({'daily_director_count': x}), result) for x,result in [(0,'false'),(1,'true'),(23,'true')]]
    for raw, expected in cases:
        if raw is missing:
            path.unlink(missing_ok=True)
        else:
            path.write_text(raw)
        proc=subprocess.run([sys.executable,'-c',program],cwd=tmp_path,text=True,capture_output=True,check=True)
        assert f'eligible={expected}' in proc.stdout.splitlines(), (raw, proc.stdout)
        if expected=='unknown':
            assert 'daily_director_count=UNKNOWN' in proc.stdout.splitlines()
        assert not (path.parent / 'output').exists()


def test_no_eligible_input_cannot_count_as_model_learning():
    impact=module.build_learning_decision_impact({},packet(),receipt(),2026,52,'skipped')
    assert impact['assessment_status']=='NOT_EVALUABLE_NO_ELIGIBLE_INPUT'
    assert impact['changed_calibration_decision'] is None


def test_unknown_translation_is_explicit():
    result=module.analytical_translation({}, {}, {}, {}, 'eligibility_unknown')
    assert result['reason']=='ELIGIBILITY_UNKNOWN'
    assert module.effective_delivery_status('eligibility_unknown', {}, {}, {}, {}, True)=='DEGRADED'


def test_missing_or_malformed_context_cannot_publish(tmp_path, monkeypatch):
    import sys
    import pytest
    monkeypatch.chdir(tmp_path)
    for name in ('freeze','preflight'):
        (tmp_path / (name+'.json')).write_text('{}')
    monkeypatch.setattr(sys,'argv',[str(MODULE_PATH),'--freeze','freeze.json','--preflight','preflight.json','--context','context.json',
        '--api-status','eligibility_unknown','--output-dir','out'])
    for raw in (None,'{bad','[]','null'):
        path=tmp_path/'context.json'
        if raw is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(raw)
        with pytest.raises(ValueError,match='MASTER_MONDAY_CONTEXT_UNAVAILABLE'):
            module.main()
        assert not (tmp_path/'out').exists()


def test_no_eligible_receipt_rechecks_strict_zero_before_materializing(tmp_path):
    import json
    import subprocess
    import sys
    root=Path(__file__).resolve().parents[2]
    text=(root / '.github/workflows/weekly-api-calibration-shadow.yml').read_text()
    block=text.split('      - name: Write zero-cost no-eligible-input receipt\n',1)[1].split('      - name:',1)[0]
    program=block.split("python - <<'PY'\n",1)[1].split('          PY\n',1)[0]
    program='\n'.join(line.removeprefix('          ') for line in program.splitlines())+'\n'
    path=tmp_path/'runtime/weekly-calibration/context.json'
    path.parent.mkdir(parents=True)
    out=path.parent/'output';out.mkdir()
    for value in (None,False,True,'0',-1,1):
        path.write_text(json.dumps({'daily_director_count':value}))
        proc=subprocess.run([sys.executable,'-c',program],cwd=tmp_path,text=True,capture_output=True)
        assert proc.returncode!=0 and 'NO_ELIGIBLE_INPUT_NOT_VERIFIED' in proc.stderr, (value,proc.stdout)
        assert not (out/'receipt.json').exists()
    path.write_text(json.dumps({'daily_director_count':0}))
    subprocess.run([sys.executable,'-c',program],cwd=tmp_path,text=True,capture_output=True,check=True)
    data=json.loads((out/'receipt.json').read_text())
    assert data['status']=='SKIPPED_NO_ELIGIBLE_INPUT' and data['response_id'] is None and data['estimated_cost_usd']==0.0


def test_generic_unavailable_api_is_not_zero_learning():
    for status in ('failure','cancelled','',None):
        impact=module.build_learning_decision_impact({},packet(),{},2026,52,status)
        assert impact['assessment_status']=='NOT_EVALUABLE_API_FAILURE'
        assert impact['changed_calibration_decision'] is None
    impact=module.build_learning_decision_impact({},packet(),{},2026,52)
    assert impact['assessment_status']=='NOT_EVALUABLE_API_FAILURE'
    assert impact['changed_calibration_decision'] is None
    impact=module.build_learning_decision_impact({},packet(),receipt(),2026,52,'success')
    assert impact['assessment_status']=='EVALUABLE_NO_INCREMENTAL_INPUT'
    assert impact['changed_calibration_decision'] is False


def test_machine_status_compatible_with_original_budget_reader_without_fake_receipt():
    import ast
    import sys
    from types import SimpleNamespace
    import pytest
    root=Path(__file__).resolve().parents[2]
    sys.path.insert(0,str(root))
    try:
        from scripts.lib.evidence_io import budget_receipt
    finally:
        sys.path.pop(0)
    # Execute the real production machine assembly expression, not a copied
    # package constructor. The remaining producer/receipt/pointer chain is
    # left unmodified and must still prove its normal native contract.
    tree=ast.parse((root/MODULE_PATH).read_text())
    main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
    node=next(n for n in main.body if isinstance(n,ast.Assign) and
              any(isinstance(t,ast.Name) and t.id=='machine' for t in n.targets))
    code=compile(ast.Module(body=[node],type_ignores=[]),'machine_assembly','exec')
    for status,reason in [('owner_model_budget_hold','OWNER_MODEL_BUDGET_HOLD'),
                          ('eligibility_unknown','ELIGIBILITY_UNKNOWN'),
                          ('failure','API_FAILED')]:
        translation=module.analytical_translation({}, {}, {}, {},status)
        learning=module.build_learning_decision_impact({},packet(),{},2026,52,status)
        ns={**module.__dict__,'a':SimpleNamespace(api_status=status),'receipt':{},
            'freeze':{'iso_year':2026,'iso_week':52,'freeze_sha256':'test-only'},
            'preflight':{'package_sha256':'test-only'},'context':{'context_hash':'test-only'},
            'analysis':{'status':'UNAVAILABLE_'+reason},'translation':translation,
            'no_model_analysis':{'owner_model_budget_hold':'UNAVAILABLE_OWNER_MODEL_BUDGET_HOLD','eligibility_unknown':'UNAVAILABLE_ELIGIBILITY_UNKNOWN'},
            'scorecard':{},'shadow_reporting':{},'learning_impact':learning}
        exec(code,ns)
        machine=ns['machine']
        assert machine['api_status']=='failure'
        assert machine['operational_translation']['reason']==reason
        assert machine['analysis']['status']=='UNAVAILABLE_'+reason
        assert machine['api_receipt']=={}
        assert module.effective_delivery_status(status,{}, {}, {}, {},True)=='DEGRADED'
        readback=budget_receipt(machine)
        assert readback is machine and 'estimated_cost_usd' not in readback
        assert 'task' not in readback and 'RECEIPT' not in readback['contract']
        assert machine['learning_decision_impact']['changed_calibration_decision'] is None
    original={'contract':'API_AGENT_RECEIPT_v3','task':'WEEKLY_CALIBRATION_SHADOW',
              'response_id':'test-positive-control','estimated_cost_usd':1.0}
    ns['a']=SimpleNamespace(api_status='success');ns['receipt']=original
    exec(code,ns)
    assert ns['machine']['api_status']=='success'
    assert budget_receipt(ns['machine']) is original
    # No HOLD proof can be passed as a paid success receipt.
    with pytest.raises(ValueError,match='INVALID_MASTER_MONDAY_COST_RECEIPT'):
        budget_receipt({'contract':'MASTER_MONDAY_MACHINE_PACKAGE_v1','api_status':'success','api_receipt':{}})


def test_publication_matches_actual_calibration_generation(tmp_path, monkeypatch):
    """Run the actual publisher and consumer on a synthetic closed W53."""
    import shutil
    import subprocess
    import sys
    import pytest
    from types import SimpleNamespace

    project = Path(__file__).resolve().parents[2]
    monkeypatch.chdir(tmp_path)
    for name in ('scripts/master_monday/c5_context_readback.py',
                 'scripts/orchestration/build_framework_handoff_manifest.py',
                 'scripts/orchestration/consumer_receipt.py', str(MODULE_PATH)):
        target = Path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project / name, target)

    root = Path('research/master_monday_preflight')
    folder = root / 'frozen/2026/W53'
    folder.mkdir(parents=True)
    artifact = Path('runtime/weekly-calibration')
    artifact.mkdir(parents=True)
    a = SimpleNamespace(context=artifact / 'context.json', freeze=folder / 'WEEKLY_EVIDENCE_FREEZE.json',
                        preflight=folder / 'MASTER_MONDAY_GAP_FILL_PACKAGE.json',
                        output_dir=Path('research/api_agent/outputs/weekly/2026/W53'),
                        api_status='owner_model_budget_hold')
    week = {'iso_year': 2026, 'iso_week': 53}
    clock = {**week, 'window_start_utc': '2026-12-27T23:00:00Z', 'window_end_utc': '2027-01-03T23:00:00Z',
             'evidence_timezone': 'Europe/Copenhagen'}
    settled = {**week, 'window_end_utc': '2027-01-04T00:00:00Z'}
    pre = {'root_contract': 'MASTER_MONDAY_GAP_FILL_PACKAGE_v3', 'packet': {'status': 'FULL_MASTER_MONDAY_INPUT'},
           'generated_at_utc': '2027-01-04T01:40:00Z', 'meta': {}, 'settled_week': settled, 'weekly_calibration': week}
    pre['package_sha256'] = module.sha(pre)
    freeze = {**clock, 'contract': 'WEEKLY_ORCHESTRATION_FREEZE_v5', 'status': 'READY',
              'created_at_utc': '2027-01-04T01:40:01Z', 'freeze_sha256': None,
              'exchange_week_close_end_utc': settled['window_end_utc'],
              'master_monday_preflight': {'sha256': module.sha(pre), 'package_sha256': pre['package_sha256'],
                                          'status': pre['packet']['status']},
              'weekly_capture_bridge': {'sha256': module.sha(week)}, 'final_week_close': {'package_sha256': module.sha(settled)}}
    freeze['freeze_sha256'] = module.sha(freeze)
    ptr = {**clock, 'contract': 'MASTER_MONDAY_FREEZE_POINTER_v2', 'week_dir': str(folder),
           'preflight_status': pre['packet']['status'], 'freeze_sha256': freeze['freeze_sha256']}
    pointer_path = root / 'LATEST_MASTER_MONDAY_FREEZE_POINTER.json'
    pointer_path.write_bytes(module.canon(ptr))
    (root / 'LATEST_MASTER_MONDAY_GAP_FILL_PACKAGE.json').write_bytes(module.canon(pre))
    for path, obj in ((a.freeze, freeze), (a.preflight, pre)):
        path.write_bytes(module.canon(obj))
        (artifact / path.name).write_bytes(path.read_bytes())
    context = {**clock, 'contract': 'WEEKLY_API_CALIBRATION_CONTEXT_v6', 'authority': 'SHADOW_ONLY',
               'daily_director_count': 7, 'freeze_sha256': freeze['freeze_sha256'], 'weekly_capture_pointer': week,
               'master_monday_preflight': {**pre, 'final_168h_market_close_available': True}}
    context['context_hash'] = module.sha(context)
    a.context.write_bytes(module.canon(context))
    a.context_sha256 = module.sha(context)
    cmd = [sys.executable, str(MODULE_PATH), '--freeze', str(a.freeze), '--preflight', str(a.preflight),
           '--context', str(a.context), '--api-status', a.api_status, '--output-dir', str(a.output_dir)]
    def refuse(extra):
        proc = subprocess.run(cmd + extra, capture_output=True, text=True)
        assert proc.returncode != 0 and 'MASTER_MONDAY_FROZEN_INPUT_MISMATCH' in proc.stderr, proc.stderr
        assert not a.output_dir.exists()

    seal = ['--context-sha256', a.context_sha256]
    refuse([])
    refuse(['--context-sha256', 'a' * 64])
    for path in (artifact / a.freeze.name, artifact / a.preflight.name, pointer_path):
        old = path.read_bytes()
        path.write_bytes(b'{}')
        refuse(seal)
        path.write_bytes(old)
    for edit in ({'freeze_sha256': 'c' * 64}, {'window_end_utc': settled['window_end_utc']},
                 {'daily_director_count': 0}, {'master_monday_preflight': {**context['master_monday_preflight'],
                                                                          'package_sha256': 'b' * 64}}):
        other = {**context, **edit}
        del other['context_hash']
        other['context_hash'] = module.sha(other)
        a.context.write_bytes(module.canon(other))
        refuse(['--context-sha256', module.sha(other)])
    a.context.write_bytes(module.canon(context))
    subprocess.run(cmd + seal, check=True)
    machine = module.load(a.output_dir / 'MASTER_MONDAY_MACHINE_PACKAGE.json')
    assert machine['consumer_receipt']['consumption_state'] == 'VERIFIED'
    assert machine['operational_translation']['reason'] == 'OWNER_MODEL_BUDGET_HOLD'
    assert not machine['api_receipt']
    expected = module.verify_frozen_publication(a, freeze, pre, context, {}, {})
    machine['consumer_receipt']['verified_evidence']['MASTER_MONDAY_PREFLIGHT_PACKAGE']['path'] = 'another'
    del machine['package_sha256']
    machine['package_sha256'] = module.sha(machine)
    with pytest.raises(ValueError, match='MASTER_MONDAY_FROZEN_CONSUMER_MISMATCH'):
        module.verify_frozen_consumer(machine, expected, freeze, pre, context)


def test_native_publish_rechecks_history_on_every_push(tmp_path):
    """Run the actual Bash publisher on detached HEAD against a local bare remote."""
    import os
    import subprocess
    import textwrap

    root = Path(__file__).resolve().parents[2]
    workflow = (root / '.github/workflows/weekly-api-calibration-shadow.yml').read_text()
    jobs = workflow.split('  calibration:\n', 1)[1]
    assert jobs.count('ref: ${{ needs.freeze.outputs.freeze_commit }}') == 2
    assert 'CONTEXT_SHA256: ${{ needs.calibration.outputs.context_sha256 }}' in jobs
    assert '--context-sha256 "$CONTEXT_SHA256"' in jobs
    script = textwrap.dedent(jobs.split('      - name: Commit publication\n', 1)[1]
                             .split('run: |\n', 1)[1].split('      - name:', 1)[0])
    assert script.index('git rebase "$tip"') < script.index('git rev-list') < script.index('git push origin HEAD:main')
    week = 'research/master_monday_preflight/frozen/2026/W53'
    pre = week + '/MASTER_MONDAY_GAP_FILL_PACKAGE.json'
    pointer = 'research/master_monday_preflight/LATEST_MASTER_MONDAY_FREEZE_POINTER.json'
    raw = '03_DAILY_CAPTURE_LOGS/weekly/2026/W53/WEEKLY_SEQUENCE_FACTS.json'
    out = 'research/api_agent/outputs/weekly/2026/W53'
    latest = 'research/api_agent/outputs/weekly/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json'
    def git(cwd, *args):
        return subprocess.run(['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@localhost', *args],
                              cwd=cwd, text=True, capture_output=True, check=True).stdout.strip()

    def write(path, contents):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)

    for i, (path, restore, race) in enumerate([('unrelated', False, False), (pre, False, False),
                                               (pointer, True, False), (raw, False, False),
                                               ('unrelated', False, True), (pre, True, True)]):
        trial = tmp_path / str(i)
        trial.mkdir()
        repo, peer, bare = trial / 'repo', trial / 'peer', trial / 'remote.git'
        git(trial, 'init', '--bare', '-b', 'main', str(bare))
        git(trial, 'clone', str(bare), str(peer))
        git(peer, 'symbolic-ref', 'HEAD', 'refs/heads/main')
        for filename in (pointer, pre, raw):
            write(peer / filename, 'original')
        git(peer, 'add', '.')
        git(peer, 'commit', '-m', 'freeze')
        git(peer, 'push', 'origin', 'main')
        git(trial, 'clone', str(bare), str(repo))
        git(repo, 'checkout', '--detach')
        source = git(repo, 'rev-parse', 'HEAD')
        write(repo / out / 'MASTER_MONDAY_DELIVERY_POINTER.json', 'issue')
        write(repo / latest, 'issue')
        write(repo / 'runtime/publish_output_dir.txt', out)
        for value in (['changed', 'original'] if restore else ['changed']):
            write(peer / path, value)
            git(peer, 'add', '.')
            git(peer, 'commit', '-m', value)
        program = script
        if race:
            # One real competing append after the first validation. Skip only retry delay.
            program = program.replace('if git push origin HEAD:main;', '''
  if [ "$attempt" = 1 ]; then git -C "$PEER" push origin main; fi
  if git push origin HEAD:main;''').replace('sleep $((attempt*5))', ':')
        else:
            git(peer, 'push', 'origin', 'main')
        proc = subprocess.run(['bash', '-c', program], cwd=repo, capture_output=True, text=True,
                              env={**os.environ, 'FREEZE_COMMIT': source, 'GITHUB_RUN_ID': '123',
                                   'PEER': str(peer), 'WEEK_DIR': week})
        admitted = path == 'unrelated'
        assert (proc.returncode == 0) == admitted, proc.stderr
        assert bool(git(bare, 'ls-tree', 'main', '--', latest)) == admitted
        if not admitted:
            assert 'MASTER_MONDAY_GENERATION_CHANGED' in proc.stderr
            assert git(bare, 'rev-parse', 'main') == git(peer, 'rev-parse', 'HEAD')
