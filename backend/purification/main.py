"""Local M1 API and UI. Only Orchestrator mutates workflow state."""
import os
import getpass
import asyncio
import hashlib
import json
import logging
from functools import partial

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .bridge import DATA, ROOT, _validate_image, capabilities
from .chemistry import basic_properties, canonical, digest, parent_structure, resolve_inputs
from .models import StructureProceedRequest, ConfirmRequest, PropertyImport, PropertyReview, Registration, RevisionRequest, UpdateRegistration, M2Selection, ConfigPublication, M2ReplayRequest
from .m2 import decide_m2, replay_m2, ENGINE_VERSION
from .predictor import enrich_properties
from .storage import Store, identifier, now

log = logging.getLogger(__name__)


def current_actor():
    # Single-user local deployment; this is not authenticated web identity.
    return "local-os:" + getpass.getuser()



class Orchestrator:
    def __init__(self, store):
        self.store = store

    def register(self, registration):
        sample_id, timestamp = identifier("S"), now()
        config_id = self.store.config_id
        payload = registration.model_dump()
        payload["counters"] = {k: 0 for k in ("screen_attempts", "opt_rounds", "reinject_per_condition", "wash_per_condition", "slope_halving", "ms_trigger_retry")}
        with self.store.connect() as db:
            db.execute("INSERT INTO samples VALUES (?,1,'REGISTERED',?,?,?,?)", (sample_id, json.dumps(payload), timestamp, timestamp, config_id))
            self.store.decision(db, sample_id, config_id, "REGISTER", "Sample registered; structure confirmation is required.")
        return self.store.get(sample_id)

    def update(self, sample_id, request):
        sample = self.store.get(sample_id)
        data = request.model_dump(exclude={"expected_revision"})
        data["counters"] = sample["registration"]["counters"]
        with self.store.connect() as db:
            self.store.guard(db, sample_id, request.expected_revision, "REGISTERED")
            db.execute("UPDATE samples SET data=? WHERE id=?", (json.dumps(data), sample_id))
            self.store.decision(db, sample_id, sample["config_id"], "EDIT_REGISTRATION", "Registration revised; confirmation requires checks against the current inputs.")
        return self.store.get(sample_id)

    async def resolve(self, sample_id, request):
        sample = self.store.get(sample_id)
        if sample["state"] != "REGISTERED" or sample["revision"] != request.expected_revision:
            raise HTTPException(409, "Reload the sample before resolving its structure.")
        result = await resolve_inputs(sample["registration"]["inputs"], self.store.config(sample["config_id"]))
        result.update(id=identifier("RES"), created_at=now())
        with self.store.connect() as db:
            self.store.guard(db, sample_id, request.expected_revision, "REGISTERED")
            self.store.append(db, "resolutions", sample_id, result)
            self.store.decision(db, sample_id, sample["config_id"], "RESOLVE", "All supplied inputs agree; awaiting visual confirmation." if result["consistent"] else "E01: Resolve the failed checks before continuing.", {"resolution_id": result["id"], "checks": result["checks"]}, None if result["consistent"] else "E01")
        return self.store.get(sample_id)

    async def confirm(self, sample_id, request):
        sample = self.store.get(sample_id)
        resolution = sample["resolution"]
        if not resolution or resolution["id"] != request.resolution_id or not resolution["consistent"] or resolution["input_hash"] != digest(sample["registration"]["inputs"]):
            raise HTTPException(409, "E01: All current inputs must resolve consistently before confirmation.")
        if sample["state"] != "REGISTERED" or sample["revision"] != request.expected_revision:
            raise HTTPException(409, "Reload the sample before confirming.")
        compound = {"id": identifier("CMP"), "sample_id": sample_id, "input_type": [e["type"] for e in resolution["evidence"]],
                    "input_raw": sample["registration"]["inputs"], "smiles": resolution["canonical_smiles"],
                    "parent_smiles": resolution["parent_smiles"], "confirmed_by": request.confirmed_by if request.reviewed_structure else None, "confirmation_method": "manual" if request.reviewed_structure else "input_consistency", "confirmed_at": now()}
        properties = basic_properties(compound["parent_smiles"], self.store.config(sample["config_id"]))
        properties = await run_in_threadpool(enrich_properties, properties, self.store.config(sample["config_id"]))
        compound["formula"] = properties["formula"]
        properties.update(id=identifier("PROP"), compound_id=compound["id"], created_at=now(), calculated_at=now())
        with self.store.connect() as db:
            self.store.guard(db, sample_id, request.expected_revision, "REGISTERED")
            self.store.append(db, "compounds", sample_id, compound)
            self.store.append(db, "properties", sample_id, properties)
            db.execute("UPDATE samples SET state='STRUCTURE_CONFIRMED' WHERE id=?", (sample_id,))
            self.store.decision(db, sample_id, sample["config_id"], "CONFIRM_STRUCTURE", (f"Structure visually confirmed by {request.confirmed_by}; calculated parent properties." if request.reviewed_structure else "Current inputs passed consistency checks; user proceeded to property calculation. No visual approval recorded."),
                                {"compound_id": compound["id"], "property_set_id": properties["id"], "from": "REGISTERED", "to": "STRUCTURE_CONFIRMED"})
            if properties["logd_ph2_0"] is None:
                self.store.decision(db, sample_id, sample["config_id"], "REVIEW_PROPERTIES", "E02: logD requires reviewed external values before the M2 handoff.", error="E02")
        return self.store.get(sample_id)

    def import_properties(self, sample_id, request):
        sample = self.store.get(sample_id)
        if not sample["compound"] or canonical(request.parent_smiles) != sample["compound"]["parent_smiles"]:
            raise HTTPException(422, "Imported properties must refer to the exact confirmed free-parent SMILES.")
        props = dict(sample["properties"])
        sites = [s.model_dump() for s in request.pka_sites]
        acid = [s["value"] for s in sites if s["type"] == "acid"]
        base = [s["value"] for s in sites if s["type"] == "base"]
        ready = bool(props["target_ions"])
        props.update(id=identifier("PROP"), created_at=now(), pka_sites=sites,
                     strongest_acid_pka=min(acid) if acid else None, strongest_base_pka=max(base) if base else None,
                     logd_ph2_0=request.logd_ph2_0, logd_ph10_5=request.logd_ph10_5,
                     pka_engine={"name": request.engine_name, "version": request.engine_version},
                     logd_method="Reviewed external values", status="reviewed" if ready else "partial", ready_for_m2=ready,
                     manual_provenance=request.model_dump(exclude={"expected_revision"}),
                     warnings=["Externally supplied pKa/logD; source and reviewer are recorded. Computed mass, TPSA and logP remain from RDKit."])
        if not ready:
            props["warnings"].append("Target ions require manual handling for this charged parent; M2 handoff remains blocked.")
        with self.store.connect() as db:
            self.store.guard(db, sample_id, request.expected_revision, "STRUCTURE_CONFIRMED")
            self.store.append(db, "properties", sample_id, props)
            self.store.decision(db, sample_id, sample["config_id"], "IMPORT_PROPERTIES", f"Property values reviewed by {request.entered_by}; source: {request.source_reference}.", {"property_set_id": props["id"]})
        return self.store.get(sample_id)


    def m2_preview(self, sample_id):
        sample = self.store.get(sample_id)
        if not sample['compound']:
            raise HTTPException(409, 'Confirm the M1 structure before M2.')
        result = decide_m2(sample['properties'] or {}, sample['registration']['stability'], self.store.config(sample['config_id']))
        result['input_refs'] = {'sample_id':sample_id, 'property_set_id':sample['properties']['id'] if sample['properties'] else None, 'config_version_id':sample['config_id']}
        result['expected_revision'] = sample['revision']
        return result

    def m2_select(self, sample_id, request):
        sample = self.store.get(sample_id)
        if sample['state'] != 'STRUCTURE_CONFIRMED' or not sample['properties'] or sample['properties']['id'] != request.property_set_id:
            raise HTTPException(409, 'Reload the current confirmed M1 property set before selecting a first condition.')
        result = self.m2_preview(sample_id)
        with self.store.connect() as db:
            self.store.guard(db, sample_id, request.expected_revision, 'STRUCTURE_CONFIRMED')
            if result['status'] == 'ready':
                condition = {**result['first_condition'], 'id':identifier('COND'), 'sample_id':sample_id, 'created_at':now(), 'config_version_id':sample['config_id']}
                self.store.append(db, 'conditions', sample_id, condition)
                result['first_condition'] = condition
                result['selected_by'] = request.selected_by
                result['next_action'] = 'PREPARE_SOLUTION'
                registration = sample['registration']
                registration['counters']['screen_attempts'] = 1
                db.execute("UPDATE samples SET state='SCREENING',data=? WHERE id=?", (json.dumps(registration),sample_id))
                task = {'id':identifier('TASK'), 'sample_id':sample_id, 'type':'prepare_solution', 'status':'pending',
                        'created_at':now(), 'condition_id':condition['id'], 'registered_solvent':registration['solvent'],
                        'registered_conc_mg_mL':registration['conc_mg_mL'], 'screening_reference':result.get('method_reference'),
                        'instructions':'Prepare and verify the screening solution before any future instrument submission. Confirm preparation and vial loading in M3 before submitting a mock Instrument A run.'}
                self.store.append(db, 'tasks', sample_id, task)
            elif result['error_code']=='M2_NO_ALLOWED_LINE':
                db.execute("UPDATE samples SET state='ESCALATED' WHERE id=?", (sample_id,))
            self.store.decision(db, sample_id, sample['config_id'], result['next_action'], result['explanation'], result, result['error_code'],
                                module='M2', rule_ids=result['rule_ids'], input_refs=result['input_refs'], engine_version=ENGINE_VERSION)
        return self.store.get(sample_id)


def create_app(store=None):
    store = store or Store()
    orchestrator = Orchestrator(store)
    app = FastAPI(title="Purification Decision System", version="0.5.0")
    @app.middleware("http")
    async def fresh_local_ui(request, call_next):
        response = await call_next(request)
        if request.url.path in ['/', '/index.html', '/app.js', '/trial-history.js', '/m4.js', '/m5.js', '/m6.js', '/styles.css']:
            response.headers['Cache-Control'] = 'no-store'
        return response
    app.state.store = store
    from .instrument_a import MockA
    from .m3_service import M3Service
    gateway = MockA(store)
    m3 = M3Service(store, gateway, current_actor)
    from .m4_service import M4Service
    m4 = M4Service(store, m3, current_actor)
    app.include_router(m4.router(), tags=["M4 method transfer"])
    from .instrument_bc import MockBC
    from .m5_service import M5Service
    b, c = MockBC(store, 'B'), MockBC(store, 'C')
    m5 = M5Service(store, m4, b, c, current_actor)
    from .m6_service import M6Service
    m6 = M6Service(store, m5, current_actor)
    app.include_router(m6.router(), tags=["M6 evaluation and M7 production"])
    app.state.instrument_b, app.state.instrument_c = b, c
    app.include_router(m5.router(), tags=["M5 prep and purity"])
    app.include_router(b.router(), prefix="/mock/instrument-b", tags=["MOCK B"])
    app.include_router(c.router(), prefix="/mock/instrument-c", tags=["MOCK C"])
    app.state.instrument_a = gateway
    app.include_router(gateway.router(), prefix="/mock/instrument-a", tags=["MOCK Instrument A"])
    app.include_router(m3.router(), tags=["M3 screening"])


    @app.get("/api/health")
    def health():
        return {"status": "ok", "module": "M1/M2/M3/M4/M5/M6/M7", "capabilities": capabilities(), "config_version_id": store.config_id}

    @app.get("/api/config")
    def config():
        return store.config()

    @app.get("/api/samples")
    def samples():
        return store.list()

    @app.get("/api/rule-catalog")
    def rule_catalog():
        from .rule_catalog import catalog
        return catalog()

    @app.get("/api/configs")
    def configs():
        with store.connect() as db:
            return [{'id':r['id'], 'created_by':json.loads(r['data']).get('created_by'), 'description':json.loads(r['data']).get('description')} for r in db.execute('SELECT id,data FROM configs ORDER BY rowid DESC')]

    @app.post("/api/configs", status_code=201)
    def publish_config(request: ConfigPublication):
        return store.publish_config(request.model_copy(update={"published_by": current_actor()}))

    @app.get("/api/configs/{config_id}")
    def config_by_id(config_id: str):
        return store.config(config_id)

    @app.get("/api/samples/{sample_id}/m2/preview")
    def m2_preview(sample_id: str):
        return orchestrator.m2_preview(sample_id)

    @app.post("/api/samples/{sample_id}/m2/select")
    def m2_select(sample_id: str, request: M2Selection):
        request = request.model_copy(update={"selected_by": current_actor()})
        return orchestrator.m2_select(sample_id, request)

    @app.post("/api/samples/{sample_id}/m2/replay")
    def m2_replay(sample_id: str, request: M2ReplayRequest):
        sample = store.get(sample_id)
        if not sample['compound']:
            raise HTTPException(409, 'M1 confirmation is required for replay.')
        result = replay_m2(sample['properties'] or {}, sample['registration']['stability'], store.config(sample['config_id']), store.config(request.target_config_id))
        result['input_refs'] = {'sample_id':sample_id, 'property_set_id':sample['properties']['id'] if sample['properties'] else None}
        return result

    @app.post("/api/samples", status_code=201)
    def register(request: Registration):
        return orchestrator.register(request)

    @app.get("/api/samples/{sample_id}")
    def get(sample_id: str):
        return store.get(sample_id)

    @app.put("/api/samples/{sample_id}")
    def update(sample_id: str, request: UpdateRegistration):
        return orchestrator.update(sample_id, request)

    @app.post("/api/samples/{sample_id}/resolve")
    async def resolve(sample_id: str, request: RevisionRequest):
        return await orchestrator.resolve(sample_id, request)

    @app.post("/api/samples/{sample_id}/confirm")
    async def confirm(sample_id: str, request: StructureProceedRequest):
        return await orchestrator.confirm(sample_id, request)

    @app.post("/api/samples/{sample_id}/properties/review")
    def review_properties(sample_id: str, request: PropertyReview):
        sample = store.get(sample_id)
        original = sample["properties"]
        if not original or original["id"] != request.property_set_id:
            raise HTTPException(409, "The property set changed. Reload before saving.")
        values = request.model_dump(exclude={"expected_revision", "property_set_id", "all_sites_reviewed"})
        submitted, predicted = values["pka_sites"], original.get("pka_sites")
        key = lambda site: (site["type"], site["label"], site["value"])
        # A missing prediction is not evidence of neutrality: saving it as an
        # empty reviewed list would silently classify the compound as neutral.
        if predicted is None and not submitted:
            raise HTTPException(422, "pKa prediction is unavailable for this compound, so there are no sites to review here. Import reviewed pKa/logD values with their source instead.")
        flags = original.get("validation_flags") or []
        kept = [f["site"]["label"] for f in flags if key(f["site"]) in {key(s) for s in submitted}]
        if kept:
            raise HTTPException(422, f"The pKa for {', '.join(kept)} failed the sanity check and is unchanged. Correct it before approving, or import independently reviewed values with their source.")
        sites_changed = [key(s) for s in submitted] != [key(s) for s in predicted or []]
        if predicted and len(predicted) == len(submitted) and all(o["type"] == s["type"] and o["label"] == s["label"] for o, s in zip(predicted, submitted)):
            # Inline edits change values only; keep each site's atom index and note edited values.
            values["pka_sites"] = [o if o["value"] == s["value"] else {**o, "value": s["value"], "method": "User-reviewed value", "predicted_value": o["value"]}
                                   for o, s in zip(predicted, submitted)]
        acids = [s["value"] for s in values["pka_sites"] if s["type"] == "acid"]
        bases = [s["value"] for s in values["pka_sites"] if s["type"] == "base"]
        ready = bool(original["target_ions"])
        props = {**original, **values, "id": identifier("PROP"), "created_at": now(),
                 "strongest_acid_pka": min(acids) if acids else None,
                 "strongest_base_pka": max(bases) if bases else None,
                 "status": "reviewed" if ready else "partial", "ready_for_m2": ready,
                 "logd_method": "User-reviewed values",
                 "review": {"reviewed_by": current_actor(), "source_property_set_id": original["id"],
                            "changed_fields": [k for k, v in values.items() if (sites_changed if k == "pka_sites" else original.get(k) != v)]},
                 "warnings": ["Values reviewed by the user; original calculations and warnings remain in property history."]}
        if not ready:
            props["warnings"].append("Target ions require manual handling; M2 handoff remains blocked.")
        if flags:
            # The flagged values were replaced; keep the flags as history, not as a live block.
            props["review"]["resolved_validation_flags"] = props.pop("validation_flags")
        with store.connect() as db:
            store.guard(db, sample_id, request.expected_revision, "STRUCTURE_CONFIRMED")
            store.append(db, "properties", sample_id, props)
            store.decision(db, sample_id, sample["config_id"], "REVIEW_PROPERTIES",
                           f"Property values reviewed by {current_actor()}.", {"property_set_id": props["id"], "review": props["review"]})
        return store.get(sample_id)

    @app.post("/api/samples/{sample_id}/properties/import")
    def import_properties(sample_id: str, request: PropertyImport):
        return orchestrator.import_properties(sample_id, request)

    @app.post("/api/samples/{sample_id}/properties/accept")
    def accept_estimates(sample_id: str, request: ConfirmRequest):
        request = request.model_copy(update={"confirmed_by": current_actor()})
        sample = store.get(sample_id)
        props = dict(sample["properties"] or {})
        if props.get("status") != "estimated_review_required" or not props.get("target_ions") or request.resolution_id != sample["resolution"]["id"]:
            raise HTTPException(409, "Only a complete estimated property set can be accepted here.")
        props.update(id=identifier("PROP"), created_at=now(), status="estimated_reviewed", ready_for_m2=True,
                     reviewed_by=request.confirmed_by, reviewed_at=now())
        with store.connect() as db:
            store.guard(db, sample_id, request.expected_revision, "STRUCTURE_CONFIRMED")
            store.append(db, "properties", sample_id, props)
            store.decision(db, sample_id, sample["config_id"], "ACCEPT_ESTIMATES", f"{request.confirmed_by} accepted the documented pKa/logD estimates for the M2 handoff.", {"property_set_id": props["id"]})
        return store.get(sample_id)

    @app.get("/api/samples/{sample_id}/export")
    def export(sample_id: str):
        sample = store.get(sample_id)
        sample["config_snapshot"] = store.config(sample["config_id"])
        sample["m3"] = m3.get(sample_id)
        sample["m4"] = m4.get(sample_id)["plan"]
        sample["m4_history"] = m4.get(sample_id)["plans"]
        sample["m5"] = m5.current(sample_id)
        sample["m5_history"] = m5.history(sample_id)
        sample["production"] = m6.response(sample_id)["workflow"]
        return JSONResponse(sample, headers={"Content-Disposition": f'attachment; filename="{sample["id"]}.json"'})

    @app.post("/api/images", status_code=201)
    async def upload(file: UploadFile = File(...)):
        raw = await file.read(5 * 1024 * 1024 + 1)
        if len(raw) > 5 * 1024 * 1024:
            raise HTTPException(413, "Image exceeds 5 MB.")
        # Preserve original bytes for traceability; use the validated/downscaled
        # image only during OCR. Content validation is provided by the bundled adapter.
        _validate_image(raw)
        image_id = hashlib.sha256(raw).hexdigest()
        folder = DATA / "images"
        folder.mkdir(exist_ok=True)
        path = folder / image_id
        if not path.exists():
            path.write_bytes(raw)
        return {"image_id": image_id}

    @app.get("/api/images/{image_id}")
    def image(image_id: str):
        import re
        from PIL import Image
        if not re.fullmatch("[a-f0-9]{64}", image_id):
            raise HTTPException(404)
        path = DATA / "images" / image_id
        if not path.is_file():
            raise HTTPException(404)
        with Image.open(path) as picture:
            mime = Image.MIME[picture.format]
        return FileResponse(path, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})

    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="ui")
    return app


app = create_app()
