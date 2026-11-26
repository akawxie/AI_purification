"""M4 orchestration: reviewed, append-only plans; no Instrument B dispatch."""
from copy import deepcopy
from fastapi import APIRouter, HTTPException
from pydantic import Field
from typing import Literal
from .models import Model
from .storage import identifier, now
from .m3 import target
from .m4 import DEFAULTS, calculate, paired_column
from .rule_catalog import module_rules


class Preview(Model):
    expected_revision: int = Field(ge=1)
    prep_dwell_mL: float = Field(ge=0, le=100)
    recovery_fraction: float | None = Field(default=None, gt=0, le=1)


class Save(Preview):
    accepted_assumptions: Literal[True]


class M4Service:
    def __init__(self, store, m3, actor):
        self.store, self.m3, self.actor = store, m3, actor

    def get(self, sid):
        sample = self.store.get(sid); session = self.m3.get(sid)
        plans = [d['output'] for d in sample['decisions'] if d['module'] == 'M4']
        current = next((p for p in reversed(plans) if session and p['source']['session_id'] == session['id']), None)
        return {'sample': sample, 'plan': current, 'plans': plans,
                'defaults': {'recovery_fraction': module_rules(self.store.config(sample['config_id']), 'M4', DEFAULTS)['recovery_fraction']}}

    def preview(self, sid, req):
        s = self.store.get(sid); session = self.m3.get(sid)
        if s['revision'] != req.expected_revision or s['state'] != 'PREP_PLANNED' or not session or session['status'] != 'ready_m4':
            raise HTTPException(409, 'A current passing M3 session is required. Reload the sample.')
        # Content comes from the passing screen of the final condition, not a later
        # focused run, rejected response, or an earlier archived session.
        source = None
        for d in reversed(s['decisions']):
            run = d['output'].get('run'); verdict = d['output'].get('verdict', {})
            if d['module'] == 'M3' and run and run['run_id'] in session['runs'] and verdict.get('rule') == 'SCREEN_PASS' and verdict.get('action') in ['ready_m4', 'verify']:
                method = run['request']['method']
                if method['column_id'] == session['method']['column_id'] and method['mobile_phase_id'] == session['method']['mobile_phase_id']:
                    source = run; break
        if not source:raise HTTPException(422, 'No passing screening evidence for the current condition.')
        try:
            peak, channel = target(source['result'], session['timing']['uv_ms_delay_min'], session['rules'])
            analytical = deepcopy(session['method'])
            analytical['gradient'] = deepcopy(session['focused']['gradient'])
            analytical['method_kind'] = 'focused'
            rules = module_rules(self.store.config(s['config_id']), 'M4', DEFAULTS)
            recovery = req.recovery_fraction if req.recovery_fraction is not None else rules['recovery_fraction']
            dictionary_config=self.store.config(s['config_id'])
            dictionary_column=next(c for c in dictionary_config['dictionaries']['columns'] if c['column_id']==analytical['column_id'])
            # Older sample snapshots have no prep profile; use the currently
            # published profile for this new plan and save its version below.
            if 'preparative' not in dictionary_column:
                dictionary_config=self.store.config()
                dictionary_column=next(c for c in dictionary_config['dictionaries']['columns'] if c['column_id']==analytical['column_id'])
            plan = calculate(analytical, paired_column(analytical,dictionary_column),
                {'analytical_dwell_mL': session['timing']['dwell_volume_mL'], 'prep_dwell_mL': req.prep_dwell_mL},
                {k: s['registration'][k] for k in ['crude_mg', 'deliver_mg', 'conc_mg_mL', 'solvent']},
                peak.get('area_pct') if peak else None, recovery, rules)
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(422, f'M4 needs review: {exc}') from exc
        plan['source'] = {'session_id': session['id'], 'screening_run_id': source['run_id'],
                          'qualified_run_id': session['last_run']['run_id'], 'area_channel': channel,
                          'config_id': s['config_id'], 'property_set_id': session['property_set_id'],
                          'focused_verified': session['last_decision']['rule'] == 'FOCUSED_PASS', 'synthetic': True}
        plan['inputs'] = {'prep_dwell_mL': req.prep_dwell_mL, 'recovery_fraction': recovery}
        plan['source']['prep_dictionary_config_id']=dictionary_config['config_version_id']
        return plan

    def save(self, sid, req):
        plan = self.preview(sid, req)
        existing = self.get(sid)['plan']
        if existing:raise HTTPException(409, 'An M4 decision is already saved for this session. Restart mock M3 to plan another simulation.')
        plan.update(id=identifier('M4'), created_at=now(), reviewed_by=self.actor(), accepted_assumptions=True)
        s = self.store.get(sid)
        with self.store.connect() as db:
            self.store.guard(db, sid, req.expected_revision, 'PREP_PLANNED')
            if plan['status'] == 'blocked':db.execute("UPDATE samples SET state='ESCALATED' WHERE id=?", (sid,))
            self.store.decision(db, sid, s['config_id'], 'PREPARE_B' if plan['status']=='ready' else 'ESCALATE',
                plan['reason'], plan, error=plan['error_code'], module='M4', rule_ids=['SOP_5_2','SOP_5_3','SOP_5_4','SOP_5_6','SOP_5_7'],
                input_refs=plan['source'], engine_version=DEFAULTS['version'])
        return self.get(sid)

    def router(self):
        router = APIRouter()
        @router.get('/api/samples/{sid}/m4')
        def get(sid: str):return self.get(sid)
        @router.post('/api/samples/{sid}/m4/preview')
        def preview(sid: str, req: Preview):return self.preview(sid, req)
        @router.post('/api/samples/{sid}/m4/save')
        def save(sid: str, req: Save):return self.save(sid, req)
        return router
