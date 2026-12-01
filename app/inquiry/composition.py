"""Researcher-composed argument pages over explicit, source-attributed inputs."""
from __future__ import annotations

from copy import deepcopy
from typing import Literal
import uuid

from pydantic import Field, field_validator, model_validator

from .comparison import comparison_view, load_source_observation
from .impact import claim_digest, impact_report, lineage_digest, place_basis, record_digest
from .models import Strict
from .store import Transaction, digest, now
from .release import _visible

Layer = Literal['lexical_attestation', 'plant_presence', 'productive_cultivation', 'powder_production', 'imported_product', 'proposed_movement']
Frame = Literal['document_date', 'observation_date', 'relative_order', 'proposed_event']
CONTEXT_KINDS = ('plant_presence', 'productive_cultivation', 'powder_production', 'imported_product')


class MapLayer(Strict):
    record_id: str = Field(min_length=1, max_length=200)
    layer: Layer = 'lexical_attestation'
    place: str = Field(default='', max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    location_note: str = Field(default='', max_length=4000)
    basis: str = Field(default='', max_length=4000)

    @model_validator(mode='after')
    def coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('Supply both coordinates or neither coordinate')
        return self


class TimeEntry(Strict):
    id: str = Field(min_length=1, max_length=100)
    label: str = Field(default='', max_length=500)
    frame: Frame = 'observation_date'
    value: str = Field(default='', max_length=2000)
    relation: Literal['before', 'after', 'overlaps', 'unknown'] = 'unknown'
    relative_to: str = Field(default='', max_length=2000)
    basis: str = Field(default='', max_length=4000)
    caveat: str = Field(default='', max_length=4000)
    record_ids: list[str] = Field(default_factory=list, max_length=500)
    claim_ids: list[str] = Field(default_factory=list, max_length=100)

    @field_validator('label', 'basis')
    @classmethod
    def stated_evidence(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('A chronological statement needs a label and its evidential basis')
        return value

    @model_validator(mode='after')
    def relative_constraint(self):
        if self.frame == 'relative_order' and (self.relation == 'unknown' or not self.relative_to.strip() or not self.basis.strip()):
            raise ValueError('Relative order needs a relation, comparison event and stated basis')
        return self


class ApproximateArea(Strict):
    id: str = Field(min_length=1,max_length=100)
    label: str = Field(min_length=1,max_length=500)
    latitude: float = Field(ge=-90,le=90,allow_inf_nan=False)
    longitude: float = Field(ge=-180,le=180,allow_inf_nan=False)
    radius_km: float = Field(gt=0,le=20000,allow_inf_nan=False)
    basis: str = Field(min_length=1,max_length=4000)
    group: str = Field(default='',max_length=200)
    uncertainty: str = Field(default='',max_length=4000)

    @field_validator('id','label','basis')
    @classmethod
    def nonblank(cls,value: str) -> str:
        if not value.strip():
            raise ValueError('Approximate areas need a label and an explicit evidential basis')
        return value


class Block(Strict):
    id: str = Field(min_length=1, max_length=100)
    kind: Literal['text', 'table', 'map', 'reasoning', 'chronology'] = 'text'
    title: str = Field(default='', max_length=500)
    text: str = Field(default='', max_length=20000)
    record_ids: list[str] = Field(default_factory=list, max_length=1000)
    claim_ids: list[str] = Field(default_factory=list, max_length=100)
    map_layers: list[MapLayer] = Field(default_factory=list, max_length=1000)
    areas: list[ApproximateArea] = Field(default_factory=list,max_length=50)
    chronology: list[TimeEntry] = Field(default_factory=list, max_length=200)


class PageIn(Strict):
    title: str = Field(min_length=1, max_length=500)
    blocks: list[Block] = Field(default_factory=list, max_length=100)
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default='', max_length=200)

    @field_validator('title', 'note')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('A title and revision note are required')
        return value


class PageReviewIn(Strict):
    status: Literal['reviewed', 'needs_revision']
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default='', max_length=200)

    @field_validator('note')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('A review note is required')
        return value


class ContextIn(Strict):
    statement: str = Field(min_length=1, max_length=12000)
    kind: Literal['plant_presence', 'productive_cultivation', 'powder_production', 'imported_product']
    place: str = Field(default='', max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    location_note: str = Field(default='', max_length=4000)
    time_frame: Frame = 'observation_date'
    time_value: str = Field(default='', max_length=2000)
    time_basis: str = Field(default='', max_length=4000)
    source_title: str = Field(default='', max_length=1000)
    source_page: str = Field(default='', max_length=1000)
    cited_source: str = Field(default='', max_length=2000)
    note: str = Field(min_length=1, max_length=4000)
    material_id: str | None = Field(default=None, max_length=200)
    observation_id: str | None = Field(default=None, max_length=200)

    @model_validator(mode='after')
    def source_and_coordinates(self):
        if not self.statement.strip() or not self.note.strip():
            raise ValueError('A source statement and provisional capture note are required')
        if bool(self.material_id) != bool(self.observation_id):
            raise ValueError('A registered source needs both material and observation identifiers')
        if not self.material_id and (not self.source_title.strip() or not (self.source_page.strip() or self.cited_source.strip())):
            raise ValueError('Manual context needs a source title and page/entry or citation')
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('Supply both coordinates or neither coordinate')
        return self


def _refs(tx: Transaction, collection: str, values: list[str]) -> list[str]:
    ids = [tx.resolve(collection, value) for value in values]
    if len(set(ids)) != len(ids):
        raise ValueError('Each selection must contain distinct references')
    return ids


def _blocks(tx: Transaction, supplied: list[Block]) -> list[dict]:
    if len({block.id for block in supplied}) != len(supplied):
        raise ValueError('Block identifiers must be unique')
    result = []
    for source in supplied:
        block = source.model_dump()
        block['record_ids'] = _refs(tx, 'records', block['record_ids'])
        block['claim_ids'] = _refs(tx, 'claims', block['claim_ids'])
        if len({area['id'] for area in block['areas']}) != len(block['areas']):
            raise ValueError('Approximate area identifiers must be unique')
        seen = set()
        for layer in block['map_layers']:
            layer['record_id'] = tx.resolve('records', layer['record_id'])
            if layer['record_id'] not in block['record_ids']:
                raise ValueError('Map layers must refer to selected block records')
            if (layer['record_id'], layer['layer']) in seen:
                raise ValueError('A map layer assignment must be unique')
            seen.add((layer['record_id'], layer['layer']))
            record = tx.items('records')[layer['record_id']]
            if layer['layer'] == 'lexical_attestation' and record['type'] != 'form':
                raise ValueError('A lexical layer needs an attested form')
            context = record['fields'].get('context')
            if layer['layer'] in CONTEXT_KINDS and (record['type'] != 'fact' or not isinstance(context, dict) or context.get('kind') != layer['layer']):
                raise ValueError('Plant/cultivation/product layers need an explicitly typed context observation, not a lexical form')
            if layer['layer'] == 'proposed_movement' and record['type'] != 'route':
                raise ValueError('Proposed movement needs a route proposal record')
            if layer['layer'] != 'lexical_attestation' and not layer['basis'].strip():
                raise ValueError('A physical or proposed movement layer needs its source basis')
        if len({entry['id'] for entry in block['chronology']}) != len(block['chronology']):
            raise ValueError('Chronology row identifiers must be unique')
        for entry in block['chronology']:
            if not entry['label'].strip() or not entry['basis'].strip():
                raise ValueError('A chronological statement needs a label and its evidential basis')
            entry['record_ids'] = _refs(tx, 'records', entry['record_ids'])
            entry['claim_ids'] = _refs(tx, 'claims', entry['claim_ids'])
        result.append(block)
    return result


def selected_inputs(tx: Transaction, blocks: list[dict]) -> tuple[list[str], list[str]]:
    records, claims = set(), set()
    for block in blocks:
        records.update(block.get('record_ids', []))
        claims.update(block.get('claim_ids', []))
        for layer in block.get('map_layers', []):
            records.add(layer['record_id'])
        for entry in block.get('chronology', []):
            records.update(entry.get('record_ids', [])); claims.update(entry.get('claim_ids', []))
    # A reasoning block carries the whole argument, including its premises and
    # their readings. Never replace an omitted input with today's working data.
    pending = list(claims)
    while pending:
        cid = pending.pop()
        claim = tx.items('claims').get(cid)
        if not claim:
            continue
        records.update(item['record_id'] for item in (claim.get('analysis') or {}).get('observations', []))
        for link in tx.items('links').values():
            if link.get('claim_id') == cid and link.get('target_kind') == 'record':
                records.add(link['target_id'])
        for dependency in claim.get('depends_on', []):
            try:
                dependency = tx.resolve('claims', dependency)
            except KeyError:
                continue
            if dependency not in claims:
                claims.add(dependency); pending.append(dependency)
    return sorted(records), sorted(claims)


def _basis(tx: Transaction, blocks: list[dict]) -> dict:
    rids, cids = selected_inputs(tx, blocks)
    records, claims = tx.items('records'), tx.items('claims')
    return {'records': {rid: record_digest(records[rid]) for rid in rids if rid in records},
            'claims': {cid: claim_digest(claims[cid]) for cid in cids if cid in claims},
            'places': place_basis(tx, set(rids), {layer['place'] for block in blocks for layer in block.get('map_layers', []) if layer.get('place')}),
            'source_checks': digest({sid: check for sid, check in tx.items('source_checks').items() if check.get('record_id') in rids}),
            'source_lineage': lineage_digest(tx.meta, set(rids))}


def page_impact(tx: Transaction, page: dict, report: dict | None = None) -> dict:
    current = _basis(tx, page.get('blocks', []))
    before = page.get('input_basis') or {}
    names = {'records':'Selected source readings or grouping annotations changed', 'claims':'A selected argument or premise changed',
             'places':'The location registry changed', 'source_checks':'A selected source comparison changed', 'source_lineage':'Source lineage information changed'}
    reasons = [description for key, description in names.items() if before.get(key) != current.get(key)]
    _, claims = selected_inputs(tx, page.get('blocks', []))
    for item in (report or impact_report(tx)).get('items', []):
        if item['claim_id'] in claims and (item['status'] == 'needs_reconsideration' or
                (item['status'] == 'baseline_missing' and tx.items('claims').get(item['claim_id'], {}).get('analysis'))):
            reasons.append(f"{item['label']}: {item['status'].replace('_', ' ')}")
    return {'status':'needs_reconsideration' if reasons else 'current', 'reasons':list(dict.fromkeys(reasons))}


def composition_view(tx: Transaction) -> dict:
    report = impact_report(tx)
    pages = [{**deepcopy(page), 'impact':page_impact(tx, page, report)} for page in (tx.meta.get('composition') or {}).get('pages', [])]
    impacts = {item['claim_id']:item for item in report['items']}
    claims = [{**deepcopy(claim), 'analysis_impact':deepcopy(impacts[claim['id']]),
               'analysis_inputs_changed':list(impacts[claim['id']]['changed_records'])} for claim in tx.items('claims').values()]
    return {'revision':tx.meta['revision'], 'pages':pages, 'records':list(tx.items('records').values()),
            'claims':claims, 'places':comparison_view(tx)['places'], 'impact':report}


def save_page(tx: Transaction, body: PageIn, page_id: str | None = None) -> dict:
    composition = deepcopy(tx.meta.get('composition') or {'version':0,'pages':[]})
    previous = next((page for page in composition['pages'] if page['id'] == page_id), None)
    if page_id and previous is None:
        raise ValueError('Argument page not found')
    blocks = _blocks(tx, body.blocks)
    basis = _basis(tx, blocks)
    if previous and previous['title'] == body.title and previous['blocks'] == blocks and previous.get('input_basis') == basis:
        return {**previous, 'impact':page_impact(tx, previous)}
    history = deepcopy(previous.get('history', [])) if previous else []
    if previous:
        history.append({key:deepcopy(value) for key, value in previous.items() if key != 'history'})
    page = {'id':page_id or f'page_{uuid.uuid4().hex[:12]}', 'title':body.title, 'version':previous['version']+1 if previous else 1,
            'blocks':blocks, 'input_basis':basis, 'updated_by':body.by or tx.actor, 'updated_at':now(), 'revision_note':body.note,
            'history':history[-20:], 'review':{'status':'needs_revision' if previous and previous['review']['status']=='reviewed' else 'draft',
                                            'by':None,'at':None,'note':'Page revised; previous review is retained in history.' if previous else ''}}
    composition['pages'] = [page if existing['id']==page['id'] else existing for existing in composition['pages']]
    if not previous:
        composition['pages'].append(page)
    composition['version'] += 1
    tx.set_meta({'composition':composition})
    return {**page, 'impact':page_impact(tx, page)}


def review_page(tx: Transaction, page_id: str, body: PageReviewIn) -> dict:
    composition = deepcopy(tx.meta.get('composition') or {'version':0,'pages':[]})
    page = next((page for page in composition['pages'] if page['id']==page_id), None)
    if page is None:
        raise ValueError('Argument page not found')
    impact = page_impact(tx, page)
    if body.status == 'reviewed' and impact['status'] != 'current':
        raise ValueError('Reconsider affected arguments and save the page against current inputs before reviewing it')
    page['review'] = {'status':body.status,'by':body.by or tx.actor,'at':now(),'note':body.note}
    composition['version'] += 1
    tx.set_meta({'composition':composition})
    return {**page,'impact':impact}


def capture_context(tx: Transaction, body: ContextIn) -> dict:
    anchor = {'document_label':body.source_title,'page':body.source_page,'locator':''}
    source = None
    if body.material_id:
        material, observation = load_source_observation(body.material_id, body.observation_id)
        anchor = {'material_id':body.material_id,'document_label':material.get('title',''),
                  'page':observation.get('source_page_ref') or '', 'locator':observation.get('source_locator') or ''}
        source = {'material_id':body.material_id,'observation_id':body.observation_id,'observed_text':observation.get('observed_text'),
                  'context_quote':observation.get('context_quote'),'segment_id':observation.get('source_segment_id'),
                  'image_id':observation.get('source_image_id'),'page_ref':anchor['page'],'source_locator':anchor['locator'],
                  'updated_at':observation.get('updated_at')}
    context = {'kind':body.kind,'latitude':body.latitude,'longitude':body.longitude,'location_note':body.location_note,
               'time_frame':body.time_frame,'time_value':body.time_value,'time_basis':body.time_basis,'note':body.note}
    fields = {'text':body.statement,'place':body.place,'context':context}
    if source:
        fields['source_observation'] = source
    provenance = {'anchor':anchor,'cited_source':body.cited_source or None,'method':'manual',
                  'verification':{'status':'not_checked','detail':'Provisional context reading; lexical presence does not establish this physical observation.'}}
    for record in tx.items('records').values():
        if record['type']=='fact' and record['fields']==fields and record.get('provenance')==provenance:
            return record
    key = tx.add('records',{'label':f'Context {uuid.uuid4().hex[:12]}','type':'fact','fields':fields,'provenance':provenance},note=body.note)
    return tx.items('records')[key]


def frozen_pages(tx: Transaction, include_drafts: bool) -> tuple[list[dict], int]:
    """Return self-contained page editions; never include working histories."""
    result, omitted_pages = [], 0
    report = impact_report(tx)
    impacts = {item['claim_id']:item for item in report['items']}
    for page in (tx.meta.get('composition') or {}).get('pages', []):
        impact = page_impact(tx, page, report)
        if not include_drafts and (page.get('review', {}).get('status') != 'reviewed' or impact['status'] != 'current'):
            omitted_pages += 1
            continue
        rids, cids = selected_inputs(tx, page['blocks'])
        records = [deepcopy(tx.items('records')[rid]) for rid in rids if rid in tx.items('records') and _visible(tx.items('records')[rid], include_drafts)]
        claims = [deepcopy(tx.items('claims')[cid]) for cid in cids if cid in tx.items('claims') and _visible(tx.items('claims')[cid], include_drafts)]
        for claim in claims:
            claim.pop('analysis_history', None)
            claim['analysis_impact'] = deepcopy(impacts[claim['id']])
            claim['analysis_inputs_changed'] = list(impacts[claim['id']]['changed_records'])
        visible = {record['id'] for record in records}
        snapshot = {key:deepcopy(page.get(key)) for key in ('id','title','version','blocks','review','updated_by','updated_at','revision_note')}
        snapshot.update({'records':records,'claims':claims,'places':deepcopy(comparison_view(tx)['places']),
                         'source_checks':[deepcopy(check) for check in tx.items('source_checks').values()
                                          if check.get('record_id') in visible and _visible(check, include_drafts)],
                         'lineage':deepcopy(tx.meta.get('source_lineage') or {}),
                         'impact':impact,
                         'omitted':len(rids)-len(records)+len(cids)-len(claims)})
        result.append(snapshot)
    return result, omitted_pages
