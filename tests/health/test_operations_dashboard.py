from __future__ import annotations

import hashlib,importlib.util,json,subprocess,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
MODULE_PATH=Path(__file__).parents[2]/'scripts'/'health'/'build_operations_dashboard.py';spec=importlib.util.spec_from_file_location('operations_dashboard',MODULE_PATH);module=importlib.util.module_from_spec(spec);assert spec and spec.loader;spec.loader.exec_module(module);UTC=timezone.utc
HANDOFF_PATH=Path(__file__).parents[2]/'scripts'/'architecture'/'build_latest_handoff.py';handoff_spec=importlib.util.spec_from_file_location('latest_handoff',HANDOFF_PATH);handoff_module=importlib.util.module_from_spec(handoff_spec);assert handoff_spec and handoff_spec.loader;handoff_spec.loader.exec_module(handoff_module)

class OperationsDashboardTests(unittest.TestCase):
    def write_json(self,root,rel,data):
        path=root/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data,sort_keys=True)+'\n',encoding='utf-8');return path
    def base_repo(self,root,*,canonical_weekly=True):
        capture=self.write_json(root,'captures/capture.json',{'captured_at_utc':'2026-08-04T12:00:00Z','status':'PASS'})
        director=self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/121000/DAILY_DIRECTOR_OUTPUT.json',{'status':'READY','summary':'ok','evidence_for':[],'evidence_against':[],'uncertainties':[],'hypotheses':[],'forecast_candidates':[]})
        self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/121000/DAILY_DIRECTOR_RECEIPT.json',{'contract':'API_AGENT_RECEIPT_v3','created_unix':1785845400,'status':'PASS','model':'gpt-5.6-luna','task':'DAILY_DIRECTOR_SHADOW','response_id':'resp-1','input_tokens':100,'output_tokens':20,'estimated_cost_usd':0.001,'output_hash':module.sha256_path(director)})
        # Direct Dashboard fixture now has the actual producer path/typed identity.
        # Selector-only tests opt out to retain their intentionally untrusted neighbour.
        folder='research/api_agent/outputs/weekly/2026/W32' if canonical_weekly else 'weekly'
        identity={'iso_year':2026,'iso_week':32,'freeze_sha256':'f'*64} if canonical_weekly else {}
        weekly_package=self.write_json(root,folder+'/MASTER_MONDAY_MACHINE_PACKAGE.json',{'contract':'MASTER_MONDAY_MACHINE_PACKAGE_v1','created_at_utc':'2026-08-03T08:00:00Z','status':'READY',**identity})
        weekly=self.write_json(root,folder+'/MASTER_MONDAY_DELIVERY_POINTER.json',{'contract':'MASTER_MONDAY_DELIVERY_POINTER_v1','machine_package_path':str(weekly_package.relative_to(root)),'machine_package_sha256':module.sha256_path(weekly_package),'status':'READY',**identity})
        self.write_json(root,'LATEST_HANDOFF.json',{'contract':'LATEST_HANDOFF_v2','generated_at_utc':'2026-08-04T12:15:00Z','open_incidents':[],'pending_forecast_candidates':[],'pointers':{'latest_capture':{'path':str(capture.relative_to(root)),'sha256':module.sha256_path(capture)},'latest_director_output':{'path':str(director.relative_to(root)),'sha256':module.sha256_path(director)},'latest_weekly_output':{'path':str(weekly.relative_to(root)),'sha256':module.sha256_path(weekly)}}})
        self.write_json(root,'research/architecture_health/LATEST_AUTOMATION_HEALTH.json',{'status':'GREEN','generated_at_utc':'2026-08-04T12:20:00Z','red_count':0,'amber_count':0,'blockers':[]})
        self.write_json(root,'research/architecture_health/LATEST_ARCHITECTURE_HEALTH.json',{'status':'GREEN','generated_at_utc':'2026-08-04T12:20:00Z','blockers':[]})
        self.write_json(root,'research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json',{'contract':'EXPERIMENT_LIFECYCLE_REGISTRY_v1','generated_at_utc':'2026-08-04T12:25:00Z','candidate_count':2,'state_counts':{'FROZEN':1,'WAITING_FOR_MAPPING':1}})
        self.write_json(root,'research/experiment_lifecycle/LATEST_EXPERIMENT_RECEIPT_SYNC.json',{'contract':'EXPERIMENT_RECEIPT_SYNC_v1','generated_at_utc':'2026-08-04T12:25:00Z','status':'PASS','imported':0,'hash_mismatches':0})
        self.write_json(root,'research/experiment_lifecycle/LATEST_EXPERIMENT_DISPATCH_MANIFEST.json',{'contract':'EXPERIMENT_DISPATCH_MANIFEST_v1','generated_at_utc':'2026-08-04T12:25:00Z','request_count':1})
        self.write_json(root,'research/remediation/LATEST_REMEDIATION_QUEUE.json',{'contract':'REMEDIATION_MATURATION_ENGINE_v1','generated_at_utc':'2026-08-04T12:25:00Z','summary':{'codex_ready':0,'needs_more_evidence':0},'automatic_code_write':False,'automatic_merge':False})
    def test_green_happy_path_and_real_receipt_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC));self.assertEqual(dashboard['contract'],'OPERATIONS_DASHBOARD_v1_2');self.assertEqual(dashboard['overall_status'],'GREEN');self.assertEqual(dashboard['agent_activity']['openai_api']['receipt_count'],1);self.assertEqual(dashboard['agent_activity']['experiments']['candidate_count'],2);self.assertTrue(dashboard['systems']['openai_daily_director']['receipt_path'].endswith('DAILY_DIRECTOR_RECEIPT.json'));self.assertEqual(dashboard['systems']['weekly_output']['target_hash_status'],'MATCH')
    def test_spend_by_task_uses_existing_deduped_receipts_without_inventing_roi(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            second={
                'contract':'API_AGENT_RECEIPT_v3','created_unix':1785845401,
                'status':'PASS','model':'gpt-6.1-sol','task':'TEMP_SOL_PR_REVIEW',
                'response_id':'resp-2','attempt_count':2,
                'input_tokens':1500,'output_tokens':1000,
                'estimated_cost_usd':0.125
            }
            self.write_json(root,'research/api_agent/outputs/temporary_bridge/pr-1/receipt.json',second)
            # Same response logged in a mirrored receipts folder must not double bill.
            self.write_json(root,'research/api_agent/receipts/duplicate.json',second)
            doc=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))
            usage=doc['agent_activity']['openai_api']
            self.assertEqual(usage['receipt_count'],2)
            self.assertAlmostEqual(usage['cost_usd'],0.126)
            self.assertEqual(sum(row['receipt_count'] for row in usage['spend_by_task']),2)
            self.assertAlmostEqual(sum(row['cost_usd'] for row in usage['spend_by_task']),usage['cost_usd'])
            self.assertEqual(usage['spend_by_task'][0]['task'],'TEMP_SOL_PR_REVIEW')
            self.assertEqual(usage['spend_by_task'][0]['gateway_pass_count'],1)
            self.assertEqual(usage['spend_by_task'][0]['retry_receipt_count'],1)
            self.assertEqual(usage['spend_by_task'][0]['input_tokens'],1500)
            self.assertEqual(usage['spend_by_task'][0]['output_tokens'],1000)
            self.assertIn('NOT_PROVIDER_BILLING_OR_CAUSAL_VALUE',usage['spend_breakdown_semantics'])
            md=module.render_markdown(doc)
            self.assertIn('API spend by task',md)
            self.assertIn('TEMP_SOL_PR_REVIEW',md)
            self.assertIn('not measured downstream value',md)

    def test_spend_attribution_keeps_unclassified_and_prior_month_outside_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            self.write_json(root,'research/api_agent/outputs/orphans/a/receipt.json',{
                'contract':'API_AGENT_RECEIPT_v3','created_unix':1785845402,
                'response_id':'orphan-new','estimated_cost_usd':0.05,
                'input_tokens':900,'output_tokens':50,'status':'DEGRADED'
            })
            self.write_json(root,'research/api_agent/outputs/orphans/b/receipt.json',{
                'contract':'API_AGENT_RECEIPT_v3','created_unix':1783167002,
                'response_id':'orphan-old','estimated_cost_usd':99.0,
                'input_tokens':900,'output_tokens':50,'status':'PASS'
            })
            usage=module.collect_api_usage(root,datetime(2026,8,4,13,0,tzinfo=UTC))
            self.assertEqual(usage['receipt_count'],2)
            by={r['task']:r for r in usage['spend_by_task']}
            self.assertEqual(by['UNCLASSIFIED']['gateway_pass_count'],0)
            self.assertEqual(by['UNCLASSIFIED']['receipt_count'],1)
            self.assertAlmostEqual(usage['cost_usd'],0.051)

    def test_unknown_api_costs_remain_explicit_not_silent_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            variants=[
                ('MISSING_COST', {}),
                ('INVALID_COST', {'estimated_cost_usd':'not-a-number'}),
                ('NAN_COST', {'estimated_cost_usd':float('nan')}),
                ('NEGATIVE_COST', {'estimated_cost_usd':-0.1}),
                ('UNKNOWN_USAGE', {'estimated_cost_usd':0.3, 'usage_reconciliation_required':True}),
                ('KNOWN_FREE', {'estimated_cost_usd':0.0}),
            ]
            for index,(name,fields) in enumerate(variants):
                row={'contract':'API_AGENT_RECEIPT_v3','created_unix':1785845410+index,
                     'response_id':'unknown-'+str(index),'status':'PASS',
                     'task':name,'input_tokens':500,'output_tokens':200,**fields}
                self.write_json(root,'research/api_agent/outputs/extra/'+name+'/receipt.json',row)
            doc=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))
            usage=doc['agent_activity']['openai_api']
            self.assertEqual(usage['receipt_count'],7)
            self.assertEqual(usage['unknown_cost_receipt_count'],5)
            self.assertEqual(usage['cost_estimate_status'],'PARTIAL_UNKNOWN')
            self.assertAlmostEqual(usage['cost_usd'],0.001)
            groups={x['task']:x for x in usage['spend_by_task']}
            self.assertEqual(groups['KNOWN_FREE']['unknown_cost_receipt_count'],0)
            self.assertEqual(groups['KNOWN_FREE']['cost_usd'],0.0)
            self.assertEqual(groups['MISSING_COST']['unknown_cost_receipt_count'],1)
            self.assertEqual(groups['UNKNOWN_USAGE']['unknown_cost_receipt_count'],1)
            self.assertEqual(groups['UNKNOWN_USAGE']['cost_usd'],0.0)
            self.assertEqual(sum(x['unknown_cost_receipt_count'] for x in usage['spend_by_task']),5)
            doc['required_actions']=[{'priority':'P0','system':'real_incident',
                                      'reason':'must act'}]
            report=module.render_markdown(doc)
            self.assertIn('5 unknown-cost receipts',report)
            self.assertIn('| Unknown-cost receipts |',report)
            self.assertLess(report.index('### API spend by task'),report.index('## Required actions'))
            self.assertLess(report.index('## Required actions'),report.index('**P0** `real_incident`'))

    def test_unknown_cost_without_task_is_not_masked_by_unclassified_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            self.write_json(root,'research/api_agent/outputs/partial/receipt.json',
                {'contract':'API_AGENT_RECEIPT_v3','created_unix':1785845490,
                 'response_id':'partial-unknown','status':'API_OUTPUT_INVALID',
                 'attempt_count':1,'usage_reconciliation_required':True,
                 'input_tokens':10,'output_tokens':3})
            usage=module.collect_api_usage(root,datetime(2026,8,4,13,0,tzinfo=UTC))
            self.assertEqual(usage['unknown_cost_receipt_count'],1)
            self.assertEqual(usage['cost_estimate_status'],'PARTIAL_UNKNOWN')
            groups={g['task']:g for g in usage['spend_by_task']}
            self.assertEqual(groups['UNCLASSIFIED']['unknown_cost_receipt_count'],1)

    def test_weekly_pointer_uses_verified_machine_package_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);row=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['weekly_output'];self.assertEqual(row['status'],'GREEN');self.assertEqual(row['timestamp_utc'],'2026-08-03T08:00:00Z');self.assertEqual(row['target_hash_status'],'MATCH');self.assertTrue(row['target_path'].endswith('MASTER_MONDAY_MACHINE_PACKAGE.json'))
    def test_weekly_pointer_target_hash_mismatch_is_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);pointer=root/'research/api_agent/outputs/weekly/2026/W32/MASTER_MONDAY_DELIVERY_POINTER.json';value=json.loads(pointer.read_text());value['machine_package_sha256']='0'*64;pointer.write_text(json.dumps(value)+'\n');handoff=json.loads((root/'LATEST_HANDOFF.json').read_text());handoff['pointers']['latest_weekly_output']['sha256']=module.sha256_path(pointer);(root/'LATEST_HANDOFF.json').write_text(json.dumps(handoff)+'\n');row=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['weekly_output'];self.assertEqual(row['status'],'RED');self.assertEqual(row['reason'],'TARGET_HASH_MISMATCH')
    def test_skipped_no_delta_receipt_overrides_blocked_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);out=root/'research/api_agent/outputs/daily/2026/08/04/121000/DAILY_DIRECTOR_OUTPUT.json';out.write_text(json.dumps({'status':'BLOCKED'})+'\n');receipt=out.with_name('DAILY_DIRECTOR_RECEIPT.json');value=json.loads(receipt.read_text());value.update({'status':'SKIPPED_NO_DELTA','input_tokens':0,'output_tokens':0,'estimated_cost_usd':0.0});receipt.write_text(json.dumps(value)+'\n');handoff=json.loads((root/'LATEST_HANDOFF.json').read_text());handoff['pointers']['latest_director_output']['sha256']=module.sha256_path(out);(root/'LATEST_HANDOFF.json').write_text(json.dumps(handoff)+'\n');row=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['openai_daily_director'];self.assertEqual(row['status'],'GREEN');self.assertEqual(row['reason'],'EXPECTED_SKIP_NO_COMPARABLE_DELTA')

    def test_degraded_output_is_not_hidden_by_pass_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            out=root/'research/api_agent/outputs/daily/2026/08/04/121000/DAILY_DIRECTOR_OUTPUT.json'
            value=json.loads(out.read_text());value['status']='DEGRADED';out.write_text(json.dumps(value,sort_keys=True)+'\n')
            receipt=out.with_name('DAILY_DIRECTOR_RECEIPT.json');receipt_value=json.loads(receipt.read_text());receipt_value['status']='PASS';receipt_value['output_hash']=module.sha256_path(out);receipt.write_text(json.dumps(receipt_value,sort_keys=True)+'\n')
            handoff=json.loads((root/'LATEST_HANDOFF.json').read_text());handoff['pointers']['latest_director_output']['sha256']=module.sha256_path(out);(root/'LATEST_HANDOFF.json').write_text(json.dumps(handoff)+'\n')
            row=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['openai_daily_director']
            self.assertEqual(row['status'],'AMBER')
            self.assertEqual(row['semantic_status'],'DEGRADED')
            self.assertEqual(row['execution_status'],'PASS')
            self.assertEqual(row['reason'],'SEMANTIC_STATUS_DEGRADED')

    def test_owner_already_analyzed_skip_remains_expected_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            out=root/'research/api_agent/outputs/daily/2026/08/04/121000/DAILY_DIRECTOR_OUTPUT.json'
            value=json.loads(out.read_text());value['status']='BLOCKED';value['uncertainties']=['SKIPPED_OWNER_RUN_ALREADY_ANALYZED'];out.write_text(json.dumps(value,sort_keys=True)+'\n')
            receipt=out.with_name('DAILY_DIRECTOR_RECEIPT.json');receipt_value=json.loads(receipt.read_text());receipt_value['status']='SKIPPED_OWNER_RUN_ALREADY_ANALYZED';receipt_value['output_hash']=module.sha256_path(out);receipt.write_text(json.dumps(receipt_value,sort_keys=True)+'\n')
            handoff=json.loads((root/'LATEST_HANDOFF.json').read_text());handoff['pointers']['latest_director_output']['sha256']=module.sha256_path(out);(root/'LATEST_HANDOFF.json').write_text(json.dumps(handoff)+'\n')
            row=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['openai_daily_director']
            self.assertEqual(row['status'],'GREEN')
            self.assertEqual(row['execution_status'],'SKIPPED_OWNER_RUN_ALREADY_ANALYZED')
            self.assertEqual(row['reason'],'EXPECTED_SKIP_OWNER_RUN_ALREADY_ANALYZED')
    def test_hash_mismatch_is_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);handoff=json.loads((root/'LATEST_HANDOFF.json').read_text());handoff['pointers']['latest_capture']['sha256']='0'*64;(root/'LATEST_HANDOFF.json').write_text(json.dumps(handoff)+'\n');self.assertEqual(module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['daily_capture']['status'],'RED')
    def test_stale_capture_is_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);self.assertEqual(module.build_dashboard(root,datetime(2026,8,5,13,0,tzinfo=UTC))['systems']['daily_capture']['status'],'RED')
    def test_automation_red_propagates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);self.write_json(root,'research/architecture_health/LATEST_AUTOMATION_HEALTH.json',{'status':'RED','generated_at_utc':'2026-08-04T12:20:00Z','red_count':2,'amber_count':0,'blockers':['workflow-x:LATEST_RUN_FAILED']});self.assertEqual(module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['overall_status'],'RED')
    def test_stale_green_automation_health_becomes_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);self.write_json(root,'research/architecture_health/LATEST_AUTOMATION_HEALTH.json',{'status':'GREEN','generated_at_utc':'2026-08-03T05:00:00Z','red_count':0,'amber_count':0,'blockers':[]});dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC));row=dashboard['systems']['automation_health'];self.assertEqual(row['status'],'RED');self.assertEqual(row['reason'],'STALE');self.assertEqual(row['freshness_status'],'RED');self.assertGreater(row['age_hours'],30);self.assertEqual(dashboard['overall_status'],'RED')
    def test_delayed_green_architecture_health_becomes_amber(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);self.write_json(root,'research/architecture_health/LATEST_ARCHITECTURE_HEALTH.json',{'status':'GREEN','generated_at_utc':'2026-08-03T17:00:00Z','blockers':[]});dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC));row=dashboard['systems']['architecture_health'];self.assertEqual(row['status'],'AMBER');self.assertEqual(row['reason'],'DELAYED');self.assertEqual(row['freshness_status'],'AMBER');self.assertEqual(row['age_hours'],20.0);self.assertEqual(dashboard['overall_status'],'AMBER')
    def test_missing_upstream_health_is_unknown_and_p1(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);(root/'research/architecture_health/LATEST_AUTOMATION_HEALTH.json').unlink();dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC));row=dashboard['systems']['automation_health'];self.assertEqual(row['status'],'UNKNOWN');self.assertEqual(row['reason'],'MISSING');self.assertEqual(row['freshness_status'],'UNKNOWN');action=next(item for item in dashboard['required_actions'] if item['system']=='automation_health');self.assertEqual(action['priority'],'P1');self.assertNotEqual(dashboard['overall_status'],'GREEN')
    def test_invalid_upstream_health_is_red_and_p0(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root);path=root/'research/architecture_health/LATEST_AUTOMATION_HEALTH.json';path.write_text('{broken-json\n',encoding='utf-8');dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC));row=dashboard['systems']['automation_health'];self.assertEqual(row['status'],'RED');self.assertEqual(row['reason'],'INVALID_JSON');self.assertEqual(row['input_error'],'INVALID_JSON');action=next(item for item in dashboard['required_actions'] if item['system']=='automation_health');self.assertEqual(action['priority'],'P0');self.assertEqual(dashboard['overall_status'],'RED')
    def test_semantic_amber_health_does_not_claim_input_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            self.write_json(root,'research/architecture_health/LATEST_AUTOMATION_HEALTH.json',{'status':'AMBER','generated_at_utc':'2026-08-04T12:20:00Z','red_count':0,'amber_count':2,'blockers':[]})
            dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))
            action=next(item for item in dashboard['required_actions'] if item['system']=='automation_health')
            self.assertEqual(action['priority'],'P1')
            self.assertEqual(action['reason'],'SEMANTIC_STATUS_AMBER')

    def test_missing_inputs_never_false_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            dashboard=module.build_dashboard(Path(tmp),datetime(2026,8,4,13,0,tzinfo=UTC));self.assertNotEqual(dashboard['overall_status'],'GREEN');self.assertTrue(dashboard['required_actions'])

    def refresh_handoff(self, root):
        script=Path(__file__).parents[2]/'scripts'/'architecture'/'build_latest_handoff.py'
        subprocess.run([sys.executable,str(script),'--repo-root','.'],cwd=root,check=True,capture_output=True,text=True)

    def test_refresh_handoff_promotes_newer_valid_producer_before_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            newer=self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_OUTPUT.json',{'completed_at_utc':'2026-08-04T12:45:00Z','status':'READY','summary':'new','evidence_for':[],'evidence_against':[],'uncertainties':[],'hypotheses':[],'forecast_candidates':[]})
            self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_RECEIPT.json',{'contract':'API_AGENT_RECEIPT_v3','task':'DAILY_DIRECTOR_SHADOW','created_unix':1785847500,'status':'PASS','output_hash':module.sha256_path(newer)})
            self.refresh_handoff(root)
            handoff=json.loads((root/'LATEST_HANDOFF.json').read_text())
            pointer=handoff['pointers']['latest_director_output']
            self.assertEqual(pointer['path'],str(newer.relative_to(root)))
            self.assertEqual(pointer['sha256'],module.sha256_path(newer))
            row=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))['systems']['openai_daily_director']
            self.assertEqual(row['status'],'GREEN')
            self.assertEqual(row['pointer']['hash_status'],'MATCH')

    def test_refresh_handoff_rejects_newer_malformed_producer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            malformed=root/'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_OUTPUT.json'
            malformed.parent.mkdir(parents=True,exist_ok=True);malformed.write_text('{not-json\n')
            original=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_director_output']
            self.refresh_handoff(root)
            refreshed=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_director_output']
            self.assertEqual(refreshed,original)

    def test_refresh_handoff_rejects_parseable_schema_invalid_producer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            invalid=self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_OUTPUT.json',{'completed_at_utc':'2026-08-04T12:45:00Z','status':'READY'})
            self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_RECEIPT.json',{'contract':'API_AGENT_RECEIPT_v3','task':'DAILY_DIRECTOR_SHADOW','created_unix':1785847500,'status':'PASS','output_hash':module.sha256_path(invalid)})
            original=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_director_output']
            self.refresh_handoff(root)
            refreshed=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_director_output']
            self.assertEqual(refreshed,original)

    def test_refresh_handoff_rejects_receipt_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            newer=self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_OUTPUT.json',{'completed_at_utc':'2026-08-04T12:45:00Z','status':'READY','summary':'new','evidence_for':[],'evidence_against':[],'uncertainties':[],'hypotheses':[],'forecast_candidates':[]})
            self.write_json(root,'research/api_agent/outputs/daily/2026/08/04/124500/DAILY_DIRECTOR_RECEIPT.json',{'contract':'API_AGENT_RECEIPT_v3','task':'DAILY_DIRECTOR_SHADOW','created_unix':1785847500,'status':'PASS','output_hash':'0'*64})
            original=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_director_output']
            self.refresh_handoff(root)
            refreshed=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_director_output']
            self.assertEqual(refreshed,original)

    IDENTITY=('iso_year','iso_week','freeze_sha256')

    def write_week(self, root, week, pointer=None, package=None):
        """One Master Monday delivery under research/api_agent/outputs/weekly/2026/<week>/. The package names that week,
        and the pointer copies week, year and freeze from the package, as the producer does.

        With no overrides the pointer binds the package by its byte hash, like an older delivery."""
        folder=f'research/api_agent/outputs/weekly/2026/{week}'
        if package is None:
            package=self.identified_package(int(week[1:]),sealed=False)
        package_path=self.write_json(root,f'{folder}/MASTER_MONDAY_MACHINE_PACKAGE.json',package)
        value={'contract':'MASTER_MONDAY_DELIVERY_POINTER_v1','machine_package_path':str(package_path.relative_to(root)),'machine_package_sha256':module.sha256_path(package_path),'status':'READY',
               **{k:package[k] for k in self.IDENTITY if k in package}}
        if pointer is not None:
            value=pointer(value)
        return self.write_json(root,f'{folder}/MASTER_MONDAY_DELIVERY_POINTER.json',value)

    def refreshed_weekly_path(self, root):
        self.refresh_handoff(root)
        entry=json.loads((root/'LATEST_HANDOFF.json').read_text())['pointers']['latest_weekly_output']
        return None if entry is None else entry['path']

    def test_refresh_handoff_promotes_newer_valid_weekly_pointer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            self.write_week(root,'W33');newer=self.write_week(root,'W34')
            self.assertEqual(self.refreshed_weekly_path(root),str(newer.relative_to(root)))
            row=module.build_dashboard(root,datetime(2026,8,17,13,0,tzinfo=UTC))['systems']['weekly_output']
            self.assertEqual(row['target_hash_status'],'MATCH')

    def test_refresh_handoff_accepts_semantic_package_binding(self):
        # Production shape: the pointer binds the package's embedded package_sha256, not its bytes.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            self.write_week(root,'W33')
            newer=self.semantic_week(root,'W34',self.sealed_package('W34'))
            self.assertEqual(self.refreshed_weekly_path(root),str(newer.relative_to(root)))

    def test_refresh_handoff_rejects_contract_invalid_newer_weekly_pointer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            valid=self.write_week(root,'W33')
            self.write_week(root,'W34',pointer=lambda v:{**v,'contract':'NOT_A_DELIVERY_POINTER'})
            self.assertEqual(self.refreshed_weekly_path(root),str(valid.relative_to(root)))

    def test_refresh_handoff_rejects_newer_weekly_pointer_with_unverified_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            valid=self.write_week(root,'W33')
            self.write_week(root,'W34',pointer=lambda v:{**v,'machine_package_sha256':'0'*64})
            self.assertEqual(self.refreshed_weekly_path(root),str(valid.relative_to(root)))

    def test_refresh_handoff_rejects_newer_weekly_pointer_without_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            valid=self.write_week(root,'W33')
            self.write_week(root,'W34',pointer=lambda v:{'contract':'MASTER_MONDAY_DELIVERY_POINTER_v1','status':'READY'})
            self.assertEqual(self.refreshed_weekly_path(root),str(valid.relative_to(root)))

    def test_refresh_handoff_rejects_weekly_package_outside_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'repo';self.base_repo(root,canonical_weekly=False)
            valid=self.write_week(root,'W33')
            outside=self.write_json(Path(tmp),'outside/MASTER_MONDAY_MACHINE_PACKAGE.json',self.identified_package(34,sealed=False))
            self.write_week(root,'W34',pointer=lambda v:{**v,'machine_package_path':'../outside/MASTER_MONDAY_MACHINE_PACKAGE.json','machine_package_sha256':module.sha256_path(outside)})
            self.assertEqual(self.refreshed_weekly_path(root),str(valid.relative_to(root)))

    def test_refresh_handoff_without_trusted_weekly_pointer_is_never_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            self.write_week(root,'W34',pointer=lambda v:{**v,'contract':'NOT_A_DELIVERY_POINTER'})
            self.assertIsNone(self.refreshed_weekly_path(root))
            row=module.build_dashboard(root,datetime(2026,8,17,13,0,tzinfo=UTC))['systems']['weekly_output']
            self.assertNotEqual(row['status'],'GREEN')

    def sealed_package(self, week, **extra):
        """A package sealed like consumer_receipt.stamp_target: sha256 of the canonical body without
        package_sha256. The final consumer_receipt stays inside the hashed payload."""
        body={'contract':'MASTER_MONDAY_MACHINE_PACKAGE_v1','created_at_utc':'2026-08-17T08:00:00Z','status':'READY','week':week,
              'iso_year':2026,'iso_week':int(week[1:]),'freeze_sha256':'f'*64,
              'consumer_receipt':{'contract':'CONSUMER_RECEIPT_v1','consumer':'MASTER_MONDAY','status':'PASS'},**extra}
        seal=hashlib.sha256((json.dumps(body,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
        return {**body,'package_sha256':seal}

    def semantic_week(self, root, week, package):
        return self.write_week(root,week,pointer=lambda v:{**v,'machine_package_sha256':package['package_sha256']},package=package)

    def test_refresh_handoff_falls_back_when_semantic_seal_does_not_recompute(self):
        # #2500 P1: a newer package whose body changed under an unchanged package_sha256 must not supersede.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            trusted=self.semantic_week(root,'W48',self.sealed_package('W48'))
            tampered={**self.sealed_package('W49'),'status':'TAMPERED_AFTER_SEAL'}
            newer=self.semantic_week(root,'W49',tampered)
            self.assertEqual(self.refreshed_weekly_path(root),str(trusted.relative_to(root)))
            self.assertFalse(handoff_module.trusted_weekly_pointer(root,newer,json.loads(newer.read_text())))

    def test_refresh_handoff_promotes_newest_intact_sealed_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            self.semantic_week(root,'W48',self.sealed_package('W48'))
            newer=self.semantic_week(root,'W49',self.sealed_package('W49'))
            self.assertEqual(self.refreshed_weekly_path(root),str(newer.relative_to(root)))
            self.assertEqual(module.verified_weekly_target(root,json.loads(newer.read_text()),str(newer.relative_to(root)))[2],'MATCH')

    def test_seal_covers_consumer_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            package=self.sealed_package('W49');package['consumer_receipt']={**package['consumer_receipt'],'status':'FAIL'}
            path=self.semantic_week(root,'W49',package)
            self.assertFalse(handoff_module.trusted_weekly_pointer(root,path,json.loads(path.read_text())))

    def test_selector_weekly_acceptance_table(self):
        # The direct Dashboard must independently make the same admission decision.
        cases={
            'byte_bound':(None,None,True),
            'semantic_intact':('semantic',self.sealed_package('W50'),True),
            'semantic_of_another_week':('semantic',self.sealed_package('W40'),False),
            'semantic_body_changed':('semantic',{**self.sealed_package('W50'),'status':'X'},False),
            'semantic_wrong_contract':('semantic',{**self.sealed_package('W50'),'contract':'OTHER'},False),
            'byte_bound_wrong_contract':(None,{**self.identified_package(50,sealed=False),'contract':'OTHER'},False),
            'declared_mismatch':(lambda v:{**v,'machine_package_sha256':'0'*64},None,False),
        }
        for name,(binding,package,expected) in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                if binding=='semantic':
                    path=self.semantic_week(root,'W50',package)
                else:
                    path=self.write_week(root,'W50',pointer=binding,package=package)
                pointer=json.loads(path.read_text())
                self.assertEqual(handoff_module.trusted_weekly_pointer(root,path,pointer),expected)
                self.assertEqual(module.verified_weekly_target(root,pointer,str(path.relative_to(root)))[2]=='MATCH',expected)
    def identified_package(self, week, year=2026, freeze='f'*64, sealed=True):
        """A package with the production identity fields (iso_year, iso_week, freeze_sha256)."""
        extra={'iso_year':year,'iso_week':week,'freeze_sha256':freeze}
        if sealed:
            return self.sealed_package(f'W{week}',**extra)
        return {'contract':'MASTER_MONDAY_MACHINE_PACKAGE_v1','created_at_utc':'2026-08-17T08:00:00Z','status':'READY',**extra}

    def test_weekly_pointer_identity_must_name_the_selected_package(self):
        # #2500, NEXUS #212/7647019727: correctly sealed W49 bytes must not be admitted under a pointer that names
        # another week, year or freeze, or names them with another type. Both bindings (byte and semantic).
        identity={'iso_year':2026,'iso_week':49,'freeze_sha256':'f'*64}
        divergent={
            'wrong_week':{**identity,'iso_week':50},
            'wrong_year':{**identity,'iso_year':2027},
            'wrong_freeze':{**identity,'freeze_sha256':'e'*64},
            'week_as_text':{**identity,'iso_week':'49'},
            'week_as_bool_year':{**identity,'iso_year':True},
            'identity_missing':{},
            'freeze_missing':{k:v for k,v in identity.items() if k!='freeze_sha256'},
        }
        for binding in ('byte','semantic'):
            package=self.identified_package(49,sealed=binding=='semantic')
            for name,fields in [('exact',identity),*divergent.items()]:
                with self.subTest(binding=binding,case=name), tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                    def pointer(v,fields=fields,package=package):
                        out={**{k:x for k,x in v.items() if k not in identity},**fields}
                        if binding=='semantic':
                            out['machine_package_sha256']=package['package_sha256']
                        return out
                    path=self.write_week(root,'W49',pointer=pointer,package=package)
                    self.assertEqual(handoff_module.trusted_weekly_pointer(root,path,json.loads(path.read_text())),name=='exact')

    def test_weekly_package_identity_must_be_typed(self):
        # The package side is held to the same types: equal but untyped identities on both sides never match.
        # (pointer fields, package fields): True equals 1 in Python, so a bool week must not stand in for week 1.
        typed={'iso_year':2026,'iso_week':1,'freeze_sha256':'f'*64}
        cases={'week_as_text':({**typed,'iso_week':'1'},{**typed,'iso_week':'1'}),
               'freeze_not_a_digest':({**typed,'freeze_sha256':'x'*64},{**typed,'freeze_sha256':'x'*64}),
               'week_as_bool':({**typed,'iso_week':True},typed)}
        for name,(named,fields) in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                package={**self.identified_package(1,sealed=False),**fields}
                path=self.write_week(root,'W01',pointer=lambda v,named=named:{**v,**named},package=package)
                self.assertFalse(handoff_module.trusted_weekly_pointer(root,path,json.loads(path.read_text())))

    def test_refresh_handoff_keeps_w49_when_a_w50_pointer_names_w49_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            package=self.identified_package(49)
            trusted=self.write_week(root,'W49',package=package,
                                    pointer=lambda v:{**v,'machine_package_sha256':package['package_sha256'],'iso_year':2026,'iso_week':49,'freeze_sha256':'f'*64})
            rel=json.loads(trusted.read_text())['machine_package_path']
            folder='research/api_agent/outputs/weekly/2026/W50'
            self.write_json(root,f'{folder}/MASTER_MONDAY_DELIVERY_POINTER.json',{'contract':'MASTER_MONDAY_DELIVERY_POINTER_v1','machine_package_path':rel,
                            'machine_package_sha256':package['package_sha256'],'status':'READY','iso_year':2026,'iso_week':50,'freeze_sha256':'f'*64})
            self.assertEqual(self.refreshed_weekly_path(root),str(trusted.relative_to(root)))

    def nameless(self, root, folder, missing, sides=('pointer','package'), binding='semantic', body='W52'):
        """A delivery whose pointer and/or package leaves `missing` out, with every seal and hash in order."""
        package={k:x for k,x in self.sealed_package(body).items() if k!='package_sha256' and not ('package' in sides and k in missing)}
        package['package_sha256']=hashlib.sha256((json.dumps(package,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
        named={k:x for k,x in zip(self.IDENTITY,(2026,int(folder[1:]),'f'*64)) if not ('pointer' in sides and k in missing)}
        def pointer(v):
            out={**{k:x for k,x in v.items() if k not in self.IDENTITY},**named}
            return {**out,'machine_package_sha256':package['package_sha256']} if binding=='semantic' else out
        return self.write_week(root,folder,pointer=pointer,package=package)

    def test_a_package_that_names_no_week_is_never_latest(self):
        # #2500/8007877705: an intact sealed package of W33 beside a W52 pointer, no identity on either side, superseded W51.
        for binding in ('byte','semantic'):
            for body in ('W33','W52'):
                with self.subTest(binding=binding,body=body), tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp);self.base_repo(root,canonical_weekly=False);valid=self.delivery(root,'2026/W51',week=51)
                    path=self.nameless(root,'W52',self.IDENTITY,binding=binding,body=body)
                    self.assertFalse(handoff_module.trusted_weekly_pointer(root,path,json.loads(path.read_text())))
                    self.assertEqual(self.refreshed_weekly_path(root),str(valid.relative_to(root)))

    def test_every_identity_field_is_required_on_both_sides(self):
        for sides in (('pointer',),('package',),('pointer','package')):
            for missing in (*((k,) for k in self.IDENTITY),self.IDENTITY,()):
                with self.subTest(sides=sides,missing=missing), tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp);self.base_repo(root,canonical_weekly=False);path=self.nameless(root,'W52',missing,sides=sides)
                    self.assertEqual(handoff_module.trusted_weekly_pointer(root,path,json.loads(path.read_text())),missing==())

    def test_the_twenty_real_deliveries_are_trusted(self):
        # 2026-W32 to W51, the unmodified files in this repository. The newest of them is the one that is selected.
        repo=Path(__file__).resolve().parents[2]
        for week in range(32,52):
            with self.subTest(week=week):
                path=repo/self.WEEKLY/f'2026/W{week}/MASTER_MONDAY_DELIVERY_POINTER.json'
                pointer=json.loads(path.read_text())
                self.assertTrue(handoff_module.trusted_weekly_pointer(repo,path,pointer))
                self.assertEqual(module.verified_weekly_target(repo,pointer,str(path.relative_to(repo)))[2],'MATCH')

    WEEKLY='research/api_agent/outputs/weekly'

    def delivery(self, root, folder, year=2026, week=49, package_path=None, **pointer):
        """One delivery in the producer's own shape: sealed package, pointer beside it, both naming the same week."""
        package=self.identified_package(week,year=year)
        where=self.write_json(root,f'{self.WEEKLY}/{folder}/MASTER_MONDAY_MACHINE_PACKAGE.json',package)
        return self.write_json(root,f'{self.WEEKLY}/{folder}/MASTER_MONDAY_DELIVERY_POINTER.json',{
            'contract':'MASTER_MONDAY_DELIVERY_POINTER_v1','status':'READY','iso_year':year,'iso_week':week,'freeze_sha256':'f'*64,
            'machine_package_path':package_path or str(where.relative_to(root)),'machine_package_sha256':package['package_sha256'],**pointer})

    # Each case below stands alone in the repository: a neighbour that sorts later would hide a delivery that was let in.
    def test_the_producers_own_shape_is_latest(self):
        for folder,year,week in (('2026/W49',2026,49),('2026/W53',2026,53),('2027/W01',2027,1),('2000/W01',2000,1)):
            with self.subTest(folder), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False);only=self.delivery(root,folder,year,week)
                self.assertEqual(self.refreshed_weekly_path(root),str(only.relative_to(root)))

    def test_a_week_that_does_not_exist_is_never_latest(self):
        # #2500/8007877705: pointer, package and folder agree with each other, but the calendar has no such week.
        for folder,year,week in (('2026/W00',2026,0),('2026/W54',2026,54),('2027/W53',2027,53),('2026/W-1',2026,-1),('0/W01',0,1),('0000/W01',0,1),
                                 ('1999/W01',1999,1),('10000/W01',10000,1),('2026/W01',10**400,1)):
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False);self.delivery(root,folder,year,week)
                self.assertIsNone(self.refreshed_weekly_path(root))

    def test_a_delivery_in_another_weeks_folder_is_never_latest(self):
        # The folder decides which week is newest, so it has to be the week the delivery names.
        for folder in ('2026/W50','2027/W49','2026/W049','2026/w49','2026/W49/copy','W49','copy/2026/W49','02026/W49','\u0662\u0660\u0662\u0666/W\u0664\u0669',
                       '2026/W49/MASTER_MONDAY_DELIVERY_POINTER.json',f'2026/W48/{self.WEEKLY}/2026/W49'):
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False);self.delivery(root,folder)
                self.assertIsNone(self.refreshed_weekly_path(root))
        for folder in ('2026/W7','2026/W 7'):
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False);self.delivery(root,folder,week=7)
                self.assertIsNone(self.refreshed_weekly_path(root))

    def test_the_package_is_the_one_beside_the_pointer(self):
        beside=f'{self.WEEKLY}/2026/W49/MASTER_MONDAY_MACHINE_PACKAGE.json'
        for name,path in (('other_file',f'{self.WEEKLY}/2026/W49/COPY.json'),('other_folder','research/COPY.json'),('dots',beside.replace('W49/','W49/../W49/')),
                          ('dot_start','./'+beside),('double_slash',beside.replace('/W49','//W49')),('absolute',None)):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                for copy in (f'{self.WEEKLY}/2026/W49/COPY.json','research/COPY.json'):
                    self.write_json(root,copy,self.identified_package(49))
                self.delivery(root,'2026/W49',package_path=path or str(root/beside))
                self.assertIsNone(self.refreshed_weekly_path(root))

    def test_a_link_is_not_a_delivery(self):
        for linked in ('MASTER_MONDAY_DELIVERY_POINTER.json','MASTER_MONDAY_MACHINE_PACKAGE.json',''):
            with self.subTest(linked or 'folder'), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False);self.delivery(root,'2026/W49')
                thing=root/self.WEEKLY/'2026/W49'/linked;away=root/'research/elsewhere'     # inside the repository, so only the link is wrong
                thing.rename(away);thing.symlink_to(away)
                self.assertIsNone(self.refreshed_weekly_path(root))

    def test_a_package_that_links_to_itself_or_a_pointer_from_elsewhere_is_refused_without_stopping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'repo';self.base_repo(root,canonical_weekly=False)
            trusted=self.delivery(root,'2026/W48',week=48);pointer=self.delivery(root,'2026/W49');value=json.loads(pointer.read_text())
            package=pointer.with_name('MASTER_MONDAY_MACHINE_PACKAGE.json');package.unlink();package.symlink_to(package)
            self.assertEqual(self.refreshed_weekly_path(root),str(trusted.relative_to(root)))
            self.assertFalse(handoff_module.trusted_weekly_pointer(root,Path(tmp)/'elsewhere'/pointer.name,value))

    CLOCKS=('captured_at_utc','completed_at_utc','created_at_utc','generated_at_utc','freeze_utc','retrieved_at_utc','timestamp_utc')

    def test_a_clock_on_an_older_week_does_not_make_it_latest(self):
        # #2500/8007877705: the producer writes no clock in the pointer and the package seal does not cover one.
        for clock in self.CLOCKS:
            with self.subTest(clock), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                self.delivery(root,'2026/W50',week=50,**{clock:'2026-12-24T04:00:00Z'});newest=self.delivery(root,'2026/W51',week=51)
                self.assertEqual(self.refreshed_weekly_path(root),str(newest.relative_to(root)))

    def test_the_newest_week_wins_whatever_the_clocks_say(self):
        early,late='2020-01-01T00:00:00Z','2099-01-01T00:00:00Z'
        for name,old,new in (('both have one',late,early),('only the newest has one',None,early),('not a time','zzzz',''),('not text',{'at':late},7)):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                self.delivery(root,'2026/W50',week=50,generated_at_utc=old);newest=self.delivery(root,'2026/W51',week=51,generated_at_utc=new)
                self.assertEqual(self.refreshed_weekly_path(root),str(newest.relative_to(root)))

    def test_the_first_week_of_a_new_year_follows_the_last_of_the_old(self):
        for (y0,w0),(y1,w1) in (((2026,53),(2027,1)),((2027,52),(2028,1))):
            with self.subTest(year=y1), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root,canonical_weekly=False)
                self.delivery(root,f'{y0}/W{w0:02}',y0,w0,created_at_utc='2099-01-01T00:00:00Z');newest=self.delivery(root,f'{y1}/W{w1:02}',y1,w1)
                self.assertEqual(self.refreshed_weekly_path(root),str(newest.relative_to(root)))

    def test_a_byte_bound_delivery_is_ordered_by_its_folder_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root,canonical_weekly=False)
            self.write_week(root,'W33',pointer=lambda v:{**v,'created_at_utc':'2099-01-01T00:00:00Z'});newest=self.write_week(root,'W34')
            self.assertEqual(self.refreshed_weekly_path(root),str(newest.relative_to(root)))

    def test_every_other_output_is_still_ordered_by_its_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.write_json(root,'b.json',{'captured_at_utc':'2026-08-01T00:00:00Z'});newest=self.write_json(root,'a.json',{'captured_at_utc':'2026-08-02T00:00:00Z'})
            self.assertEqual(handoff_module.latest(root)[1],newest)

    def test_a_repository_reached_through_a_link_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            real=Path(tmp)/'real';self.base_repo(real,canonical_weekly=False);newest=self.delivery(real,'2026/W49')
            link=Path(tmp)/'link';link.symlink_to(real)
            self.assertEqual(self.refreshed_weekly_path(link),str(newest.relative_to(real)))

    def test_direct_weekly_verifier_rejects_relabelled_or_redirected_delivery(self):
        for case in ('exact','changed_after_seal','pointer_week','pointer_freeze','both_empty',
                     'different_folder','unsafe_relative','package_link','pointer_link','folder_link'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root)
                package=self.sealed_package('W49')
                pointer=self.semantic_week(root,'W49',package)
                target=pointer.with_name('MASTER_MONDAY_MACHINE_PACKAGE.json')
                doc=json.loads(pointer.read_text())
                if case=='changed_after_seal':
                    self.write_json(root,str(target.relative_to(root)),{**package,'status':'TAMPERED'})
                elif case=='pointer_week':
                    doc['iso_week']=50
                elif case=='pointer_freeze':
                    doc['freeze_sha256']='e'*64
                elif case=='both_empty':
                    package={k:v for k,v in package.items() if k not in self.IDENTITY}
                    doc={k:v for k,v in doc.items() if k not in self.IDENTITY}
                    target.write_text(json.dumps(package)+'\n')
                    doc['machine_package_sha256']=module.sha256_path(target)
                elif case=='different_folder':
                    doc['machine_package_path']=str(self.write_json(root,'research/elsewhere/MASTER_MONDAY_MACHINE_PACKAGE.json',package).relative_to(root))
                elif case=='unsafe_relative':
                    doc['machine_package_path']='../'+doc['machine_package_path']
                if case not in ('package_link','pointer_link','folder_link'):
                    pointer.write_text(json.dumps(doc)+'\n')
                else:
                    subject={'package_link':target,'pointer_link':pointer,'folder_link':pointer.parent}[case]
                    away=root/'research'/'elsewhere'
                    subject.rename(away);subject.symlink_to(away)
                rel=str(pointer.relative_to(root))
                self.assertEqual(module.verified_weekly_target(root,doc,rel)[2]=='MATCH',case=='exact')
                handoff=json.loads((root/'LATEST_HANDOFF.json').read_text())
                handoff['pointers']['latest_weekly_output']={'path':rel,'sha256':module.sha256_path(pointer)}
                self.write_json(root,'LATEST_HANDOFF.json',handoff)
                row=module.build_dashboard(root,datetime(2026,8,17,13,0,tzinfo=UTC))['systems']['weekly_output']
                self.assertEqual(row['target_hash_status']=='MATCH',case=='exact')
                if case!='exact':
                    self.assertNotEqual(row['status'],'GREEN')

    def test_direct_weekly_json_is_strict_for_pointer_and_both_package_bindings(self):
        # Even a correct byte hash cannot admit ambiguous or non-finite JSON.
        # The semantic duplicate is the same canonical object after last-key wins
        # and would appear valid to a lenient parser.
        variants={
            'duplicate': lambda raw: raw.replace(b'"iso_week": 49',b'"iso_week": 48, "iso_week": 49',1),
            'nested_duplicate': lambda raw: raw.replace(b'"status": "PASS"',b'"status": "FAIL", "status": "PASS"',1),
            'nan': lambda raw: raw.replace(b'"probe": 0',b'"probe": NaN',1),
            'infinity': lambda raw: raw.replace(b'"probe": 0',b'"probe": Infinity',1),
            'negative_infinity': lambda raw: raw.replace(b'"probe": 0',b'"probe": -Infinity',1),
            'overflow': lambda raw: raw.replace(b'"probe": 0',b'"probe": 1e10000',1),
        }
        for case, mutate in variants.items():
            for binding in ('byte','semantic'):
                with self.subTest(case=case,binding=binding), tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp);self.base_repo(root)
                    package=self.sealed_package('W49',probe=0)
                    pointer=self.semantic_week(root,'W49',package)
                    target=pointer.with_name('MASTER_MONDAY_MACHINE_PACKAGE.json')
                    original=target.read_bytes()
                    raw=mutate(original);self.assertNotEqual(raw,original)
                    doc=json.loads(pointer.read_text())
                    if binding=='byte':
                        doc['machine_package_sha256']=hashlib.sha256(raw).hexdigest()
                    else:
                        # Re-seal the leniently decoded object (including NaN/Inf).
                        # It remains illegal even when a lenient canonical hash matches.
                        value=json.loads(raw);body={k:v for k,v in value.items() if k!='package_sha256'}
                        seal=hashlib.sha256((json.dumps(body,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
                        raw=raw.replace(package['package_sha256'].encode(),seal.encode(),1)
                        doc['machine_package_sha256']=seal
                    target.write_bytes(raw)
                    self.assertEqual(module.verified_weekly_target(root,doc,str(pointer.relative_to(root)))[2],'INVALID_JSON')
        for case, mutate in variants.items():
            if case=='nested_duplicate':
                continue
            with self.subTest(pointer_case=case), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.base_repo(root)
                pointer=self.semantic_week(root,'W49',self.sealed_package('W49'))
                doc=json.loads(pointer.read_text());doc['probe']=0
                original=(json.dumps(doc,sort_keys=True)+'\n').encode()
                raw=mutate(original);self.assertNotEqual(raw,original)
                pointer.write_bytes(raw)
                entry,value,error=module.weekly_pointer_entry(root,{'path':str(pointer.relative_to(root)),'sha256':module.sha256_path(pointer)})
                self.assertEqual(entry['hash_status'],'MATCH')
                self.assertIsNone(value)
                self.assertEqual(error,'INVALID_POINTER_JSON')

    def test_direct_weekly_pointer_hash_and_json_share_one_read(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            pointer=self.semantic_week(root,'W49',self.sealed_package('W49'))
            original=pointer.read_bytes();calls=[]
            def once(path):
                self.assertEqual(path,pointer)
                calls.append(path)
                return original if len(calls)==1 else b'{"changed":true}'
            with patch.object(Path,'read_bytes',once):
                entry,doc,error=module.weekly_pointer_entry(root,{'path':str(pointer.relative_to(root)),'sha256':hashlib.sha256(original).hexdigest()})
            self.assertEqual(len(calls),1)
            self.assertEqual(entry['hash_status'],'MATCH')
            self.assertEqual(doc,json.loads(original))
            self.assertIsNone(error)

    def test_direct_weekly_freshness_uses_verified_package_not_pointer_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            package=self.sealed_package('W49',created_at_utc='2026-08-01T08:00:00Z')
            pointer=self.semantic_week(root,'W49',package)
            doc=json.loads(pointer.read_text());doc['generated_at_utc']='2026-12-03T08:00:00Z'
            pointer.write_text(json.dumps(doc)+'\n')
            handoff=json.loads((root/'LATEST_HANDOFF.json').read_text())
            rel=str(pointer.relative_to(root))
            handoff['pointers']['latest_weekly_output']={'path':rel,'sha256':module.sha256_path(pointer)}
            self.write_json(root,'LATEST_HANDOFF.json',handoff)
            now=datetime(2026,12,3,9,0,tzinfo=UTC)
            row=module.build_dashboard(root,now)['systems']['weekly_output']
            self.assertEqual((row['target_hash_status'],row['status'],row['reason'],row['timestamp_utc']),
                             ('MATCH','RED','STALE','2026-08-01T08:00:00Z'))
            target=pointer.with_name('MASTER_MONDAY_MACHINE_PACKAGE.json')
            target.write_bytes(target.read_bytes().replace(b'READY',b'TAMPERED',1))
            row=module.build_dashboard(root,now)['systems']['weekly_output']
            self.assertEqual(row['target_hash_status'],'TARGET_HASH_MISMATCH')
            self.assertIsNone(row['timestamp_utc'])
            self.assertNotEqual(row['status'],'GREEN')

    def test_incident_resolution_is_append_only_uncapped_and_dashboard_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            incident_root=root/'09_SOURCE_QA/incidents';incident_root.mkdir(parents=True)
            originals={}
            for index in range(25):
                path=incident_root/f'INCIDENT_{index:03d}.md'
                path.write_text(f'# incident {index}\n',encoding='utf-8')
                originals[path.name]=path.read_bytes()
            resolution=incident_root/'resolutions/resolved-000.json';resolution.parent.mkdir()
            resolution.write_text(json.dumps({
                'contract':'SOURCE_QA_INCIDENT_RESOLUTION_v1',
                'incident_path':'09_SOURCE_QA/incidents/INCIDENT_000.md',
                'owner':'automation-health-owner',
                'successful_run_id':123456,
                'successful_run_conclusion':'success',
                'resolved_at_utc':'2026-08-04T12:30:00Z',
            })+'\n',encoding='utf-8')

            self.refresh_handoff(root)
            handoff=json.loads((root/'LATEST_HANDOFF.json').read_text())
            self.assertEqual(handoff['incident_file_count'],25)
            self.assertEqual(handoff['resolved_incident_count'],1)
            self.assertEqual(len(handoff['open_incidents']),24)
            self.assertFalse(handoff['open_incidents_truncated'])
            self.assertNotIn('09_SOURCE_QA/incidents/INCIDENT_000.md',handoff['open_incidents'])
            self.assertIn('09_SOURCE_QA/incidents/INCIDENT_001.md',handoff['open_incidents'])
            self.assertIn('09_SOURCE_QA/incidents/INCIDENT_024.md',handoff['open_incidents'])
            for name, raw in originals.items():
                self.assertEqual((incident_root/name).read_bytes(),raw)

            dashboard=module.build_dashboard(root,datetime(2026,8,4,13,0,tzinfo=UTC))
            self.assertEqual(dashboard['incidents']['open_count'],24)
            self.assertEqual(dashboard['incidents']['incident_file_count'],25)
            self.assertEqual(dashboard['incidents']['resolved_count'],1)
            self.assertFalse(dashboard['incidents']['truncated'])

    def test_invalid_incident_resolution_receipt_cannot_close_incident(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.base_repo(root)
            incident_root=root/'09_SOURCE_QA/incidents';incident_root.mkdir(parents=True)
            incident=incident_root/'INCIDENT_old.md';incident.write_text('# unresolved\n',encoding='utf-8')
            resolution=incident_root/'resolutions/invalid.json';resolution.parent.mkdir()
            resolution.write_text(json.dumps({
                'contract':'SOURCE_QA_INCIDENT_RESOLUTION_v1',
                'incident_path':'09_SOURCE_QA/incidents/INCIDENT_old.md',
                'owner':'',
                'successful_run_conclusion':'success',
                'resolved_at_utc':'2026-08-04T12:30:00Z',
            })+'\n',encoding='utf-8')

            self.refresh_handoff(root)
            handoff=json.loads((root/'LATEST_HANDOFF.json').read_text())
            self.assertEqual(handoff['open_incidents'],['09_SOURCE_QA/incidents/INCIDENT_old.md'])
            self.assertEqual(handoff['resolved_incident_count'],0)
            self.assertEqual(handoff['incident_resolution_receipt_count'],1)
            self.assertEqual(handoff['invalid_incident_resolution_receipts'],[
                '09_SOURCE_QA/incidents/resolutions/invalid.json'
            ])


class OperationsDashboardClockTests(unittest.TestCase):
    """Bridge NAVIGATOR-CLOUD-CORE-REVIEW-20261201 F4: a future clock is never FRESH, and a
    non-finite, overflowing or boolean clock is TIMESTAMP_UNAVAILABLE instead of a crash or 1970."""
    REF=datetime(2026,8,4,13,0,tzinfo=UTC)

    def test_future_clock_within_skew_stays_fresh(self):
        self.assertEqual(module.freshness(datetime(2026,8,4,13,0,5,tzinfo=UTC),self.REF,18,30),('GREEN','FRESH',0.0))

    def test_future_clock_beyond_skew_is_unknown(self):
        for stamp in (datetime(2026,8,4,13,10,tzinfo=UTC),datetime(2026,9,3,13,0,tzinfo=UTC),datetime(2099,1,1,tzinfo=UTC)):
            with self.subTest(stamp=stamp):
                self.assertEqual(module.freshness(stamp,self.REF,18,30),('UNKNOWN','FUTURE_TIMESTAMP',None))

    def test_unusable_clock_values_parse_to_none(self):
        for value in (float('nan'),float('inf'),float('-inf'),1e20,-1e20,True,False):
            with self.subTest(value=value):
                self.assertIsNone(module.parse_time(value))
        self.assertEqual(module.parse_time(0),datetime(1970,1,1,tzinfo=UTC))
        self.assertEqual(module.parse_time(1785845400),datetime(2026,8,4,12,10,tzinfo=UTC))

    def build_with_automation_clock(self,raw_clock):
        """Write LATEST_AUTOMATION_HEALTH.json with `raw_clock` as raw JSON text (NaN is accepted by json.loads)."""
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root=Path(tmp.name);OperationsDashboardTests.base_repo(OperationsDashboardTests(),root)
        path=root/'research/architecture_health/LATEST_AUTOMATION_HEALTH.json'
        path.write_text('{"amber_count":0,"blockers":[],"generated_at_utc":'+raw_clock+',"red_count":0,"status":"GREEN"}\n',encoding='utf-8')
        return module.build_dashboard(root,self.REF)

    def test_dashboard_never_green_on_future_clock(self):
        fresh=self.build_with_automation_clock('"2026-08-04T13:00:05Z"')
        self.assertEqual(fresh['systems']['automation_health']['freshness_status'],'GREEN');self.assertEqual(fresh['overall_status'],'GREEN')
        for clock in ('"2026-08-04T13:10:00Z"','"2099-01-01T00:00:00Z"'):
            with self.subTest(clock=clock):
                doc=self.build_with_automation_clock(clock);system=doc['systems']['automation_health']
                self.assertEqual((system['status'],system['freshness_status'],system['reason'],system['age_hours']),('UNKNOWN','UNKNOWN','FUTURE_TIMESTAMP',None))
                self.assertNotEqual(doc['overall_status'],'GREEN')

    def test_dashboard_survives_unusable_clock_values(self):
        for clock in ('NaN','1e20','true'):
            with self.subTest(clock=clock):
                doc=self.build_with_automation_clock(clock);system=doc['systems']['automation_health']
                self.assertEqual((system['status'],system['freshness_status'],system['reason'],system['age_hours']),('UNKNOWN','UNKNOWN','TIMESTAMP_UNAVAILABLE',None))
                self.assertNotEqual(doc['overall_status'],'GREEN')

# Include the adversarial coverage cases in the EXISTING Operations Dashboard PR gate.
from tests.health.test_source_coverage_matrix import SourceCoverageObserverTests

if __name__=='__main__':unittest.main()
