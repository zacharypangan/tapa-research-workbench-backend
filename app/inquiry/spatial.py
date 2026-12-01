"""Source-attributed environment observations and inspectable pre-model tables.

These are covariates and coverage descriptions, not a fitted model or causal
estimand. Place identity is retained even when locations coincide.
"""
from __future__ import annotations

from copy import deepcopy
import csv
import io
import json
from typing import Literal
from urllib.parse import urlparse
import zipfile

from pydantic import Field, field_validator, model_validator

from .lineage import source_families
from .models import Review, Strict
from .store import Transaction, now

IslandType = Literal['volcanic', 'high_island', 'atoll', 'raised_limestone', 'mixed', 'unknown']
Basis = Literal['primary', 'all_working', 'paper']
COVERAGES = {'attested', 'not_elicited', 'no_equivalent_elicited', 'not_searched', 'source_unavailable', 'documented_absence', 'unclear'}


class EnvironmentSource(Strict):
    citation: str = Field(default='', max_length=2000)
    page: str = Field(default='', max_length=500)
    url: str = Field(default='', max_length=2000)
    as_reported_date: str = Field(default='', max_length=500)
    note: str = Field(default='', max_length=4000)

    @field_validator('url')
    @classmethod
    def public_url(cls, value: str) -> str:
        if value and (urlparse(value).scheme not in ('https', 'http') or not urlparse(value).netloc):
            raise ValueError('Source URL must be an HTTP or HTTPS address')
        return value


class PlaceEnvironment(Strict):
    island_type: IslandType = 'unknown'
    elevation_m: float | None = Field(default=None, ge=-500, le=9000, allow_inf_nan=False)
    elevation_datum: str = Field(default='', max_length=1000)
    elevation_scope: str = Field(default='', max_length=2000)
    island_source: EnvironmentSource = Field(default_factory=EnvironmentSource)
    elevation_source: EnvironmentSource = Field(default_factory=EnvironmentSource)
    note: str = Field(default='', max_length=4000)

    @model_validator(mode='after')
    def source_basis(self):
        if self.island_type != 'unknown' and not (self.island_source.citation.strip() or self.island_source.url):
            raise ValueError('An island classification needs its source citation or URL')
        if self.elevation_m is not None:
            if not (self.elevation_source.citation.strip() or self.elevation_source.url):
                raise ValueError('Elevation needs its source citation or URL')
            if not self.elevation_datum.strip() or not self.elevation_scope.strip():
                raise ValueError('Elevation needs its datum and measurement scope; a representative island maximum is not a collection-site elevation')
        return self


class EnvironmentPatch(Strict):
    environment: PlaceEnvironment
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default='', max_length=200)

    @field_validator('note')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Explain this environmental annotation revision')
        return value


class ApproximateArea(Strict):
    id: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=500)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    radius_km: float = Field(gt=0, le=20000, allow_inf_nan=False)
    basis: str = Field(min_length=1, max_length=4000)
    group: str = Field(default='', max_length=200)
    uncertainty: str = Field(default='', max_length=4000)

    @field_validator('id', 'label', 'basis')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('An approximate area needs a stable identifier, label and stated basis')
        return value


class AreasPatch(Strict):
    areas: list[ApproximateArea] = Field(default_factory=list, max_length=100)
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def distinct_areas(self):
        if not self.note.strip() or len({area.id for area in self.areas}) != len(self.areas):
            raise ValueError('Use distinct area identifiers and a nonblank revision note')
        return self


def number(value, limit: float) -> float | None:
    try:
        result = float(value)
        return result if -limit <= result <= limit else None
    except (ValueError, TypeError):
        return None


def place_rows(tx: Transaction) -> list[dict]:
    result = []
    for record in tx.items('records').values():
        if record.get('type') != 'language_ref':
            continue
        fields = record.get('fields', {})
        latitude, longitude = number(fields.get('lat'), 90), number(fields.get('lon'), 180)
        if latitude is None or longitude is None:
            latitude = longitude = None
        result.append({'id':record['id'], 'label':record['label'], 'name':fields.get('name') or record['label'],
                       'latitude':latitude, 'longitude':longitude, 'location_note':fields.get('note', ''),
                       'environment':deepcopy(fields.get('environment') or PlaceEnvironment().model_dump()),
                       'review':deepcopy(record.get('review') or {})})
    return sorted(result, key=lambda item:(item['label'], item['id']))


def resolve_place(record: dict, places: list[dict]) -> tuple[str | None, list[str]]:
    """Use exact registry labels/names; ambiguity stays unresolved, not coalesced."""
    fields = record.get('fields', {})
    annotation = fields.get('comparison') or {}
    for name in (fields.get('place'), annotation.get('locality'), fields.get('locality'), fields.get('language')):
        if not name:
            continue
        matches = [place['id'] for place in places if name in (place['id'], place['label'], place['name'])]
        if len(matches) == 1:
            return matches[0], []
        if matches:
            return None, matches
    return None, []


def spatial_view(tx: Transaction) -> dict:
    places = place_rows(tx)
    forms = [record for record in tx.items('records').values() if record.get('type') == 'form']
    unresolved = [record['id'] for record in forms if resolve_place(record, places)[0] is None]
    return {'revision':tx.meta['revision'], 'places':places,
            'areas':deepcopy((tx.meta.get('spatial_areas') or {}).get('areas', [])),
            'unmatched_record_ids':unresolved}


def patch_environment(tx: Transaction, reference: str, body: EnvironmentPatch) -> dict:
    record = tx.items('records')[tx.resolve('records', reference)]
    if record.get('type') != 'language_ref':
        raise ValueError('Environmental annotations belong to a place registry record')
    fields = deepcopy(record['fields'])
    annotation = body.environment.model_dump()
    if fields.get('environment') != annotation:
        history = list(fields.get('environment_history') or [])
        history.append({'at':now(), 'by':body.by or tx.actor, 'note':body.note,
                        'before':deepcopy(fields.get('environment')), 'after':deepcopy(annotation)})
        fields['environment_history'] = history[-50:]
        fields['environment'] = annotation
        review = Review(by=body.by or tx.actor, at=now(), note='Environmental source reading revised; prior place review does not cover it.').model_dump()
        tx.update('records', record['id'], {'fields':fields, 'review':review}, note=body.note)
    return next(place for place in place_rows(tx) if place['id'] == record['id'])


def save_areas(tx: Transaction, body: AreasPatch) -> dict:
    previous = deepcopy(tx.meta.get('spatial_areas') or {'version':0, 'areas':[]})
    areas = [area.model_dump() for area in body.areas]
    if areas != previous['areas']:
        history = list(tx.meta.get('spatial_areas_history') or [])
        if previous['version']:
            history.append(previous)
        tx.set_meta({'spatial_areas':{'version':previous['version']+1, 'areas':areas, 'by':body.by or tx.actor,
                                     'at':now(), 'note':body.note}, 'spatial_areas_history':history[-20:]})
    return {'areas':areas}


def memberships(record: dict, basis: Basis) -> list[tuple[str, str]]:
    fields = record.get('fields', {})
    annotation = fields.get('comparison') or {}
    if basis == 'paper':
        return [(str(fields.get('group') or ''), 'paper')]
    result = [(str(annotation.get('primary_group') or ''), 'primary')]
    if basis == 'all_working':
        result.extend((str(group), 'alternative') for group in annotation.get('alternative_groups', []) if group)
    assigned = [(group, role) for group, role in result if group]
    return list(dict.fromkeys(assigned)) or [('', 'unassigned')]


def source_reading(record: dict) -> str:
    p = record.get('provenance') or {}
    anchor = p.get('anchor') or {}
    return ' · '.join(str(value) for value in (p.get('cited_source') or record.get('fields', {}).get('source'),
                         anchor.get('document_label'), anchor.get('page')) if value)


def model_table(tx: Transaction, basis: Basis = 'primary') -> dict:
    places = place_rows(tx)
    forms = [record for record in tx.items('records').values() if record.get('type') == 'form']
    groups = sorted({group for record in forms for group, _ in memberships(record, basis)})
    families = source_families(tx.meta.get('source_lineage') or {})
    family_of = {}
    for family in families:
        for rid in family['record_ids']:
            family_of.setdefault(rid, []).append(family['id'])
    by_cell = {}
    unmatched, ambiguous = [], {}
    for record in forms:
        place_id, matches = resolve_place(record, places)
        if place_id is None:
            unmatched.append(record['id'])
            if matches:
                ambiguous[record['id']] = matches
            continue
        for group, role in memberships(record, basis):
            by_cell.setdefault((place_id, group), []).append((record, role))
    rows = []
    for place in places:
        env = place['environment']
        for group in groups:
            entries = by_cell.get((place['id'], group), [])
            coverage = sorted({(record['fields'].get('comparison') or {}).get('coverage', 'attested') for record, _ in entries})
            coverage = [value if value in COVERAGES else 'unclear' for value in coverage]
            observed = [record for record, _ in entries if (record['fields'].get('comparison') or {}).get('coverage', 'attested') == 'attested']
            status = 'observed' if observed else 'documented_absence' if coverage == ['documented_absence'] else 'unobserved'
            sources = sorted({source_reading(record) for record, _ in entries if source_reading(record)})
            records = list({record['id']:record for record, _ in entries}.values())
            rows.append({'place_id':place['id'], 'place_label':place['label'], 'place_name':place['name'],
                         'set':group, 'group_assigned':bool(group), 'group_basis':basis,
                         'membership_roles':sorted({role for _, role in entries}),
                         'attestation_status':status, 'coverage_statuses':coverage or ['not_recorded'],
                         'absence_documented':status == 'documented_absence',
                         'coverage_conflict':bool(observed and any(value != 'attested' for value in coverage)),
                         'coverage_notes':sorted({str((record['fields'].get('comparison') or {}).get('coverage_note') or '') for record in records} - {''}),
                         'record_ids':sorted(record['id'] for record in records), 'record_count':len(records),
                         'attested_record_count':len({record['id'] for record in observed}),
                         'language_readings':sorted({str(record['fields'].get('language') or '') for record in records}),
                         'form_readings':sorted({str(record['fields'].get('value_printed') or record['fields'].get('form') or '') for record in records}),
                         'gloss_readings':sorted({str(record['fields'].get('gloss') or '') for record in records}),
                         'sense_readings':sorted({str(sense) for record in records for sense in (record['fields'].get('comparison') or {}).get('senses', [])}),
                         'sources':sources, 'source_label_count':len(sources), 'source_independence':'not_established',
                         'source_family_ids':sorted({fid for record in records for fid in family_of.get(record['id'], [])}),
                         'unassigned_source_record_ids':sorted(record['id'] for record in records if record['id'] not in family_of),
                         'lexical_review_statuses':sorted({str((record.get('review') or {}).get('status') or 'draft') for record in records}),
                         'place_review_status':(place.get('review') or {}).get('status', 'draft'),
                         'latitude':place['latitude'], 'longitude':place['longitude'], 'location_note':place['location_note'],
                         'island_type':env.get('island_type', 'unknown'), 'island_source':deepcopy(env.get('island_source') or {}),
                         'elevation_m':env.get('elevation_m'), 'elevation_datum':env.get('elevation_datum', ''),
                         'elevation_scope':env.get('elevation_scope', ''), 'elevation_source':deepcopy(env.get('elevation_source') or {}),
                         'environment_note':env.get('note', ''), 'dataset_revision':tx.meta['revision']})
    manifest = {'contract':'linguistic-place-inputs/1', 'inquiry':tx.meta.get('label'), 'revision':tx.meta['revision'],
                'group_basis':basis, 'place_count':len(places), 'form_record_count':len(forms), 'row_count':len(rows),
                'unmatched_record_ids':sorted(unmatched), 'ambiguous_place_matches':ambiguous,
                'missingness':'Unobserved place/set cells have no recorded coverage in this selected evidence; they are not absences and do not establish whether anyone searched. Explicit negative coverage is retained separately.',
                'units':'Place/lect registry identities are retained even at identical coordinates. Record and citation counts are not independent observations.',
                'classification':'primary uses primary working groups; all_working includes primary and alternative placements with membership roles; paper uses the source classification. None establishes cognacy.',
                'model_status':'Input audit only: no statistical model, estimand, adjustment set, causal effect or plant-introduction inference is supplied.',
                'elevation':'Metres as reported; inspect datum, measurement scope, source and uncertainty. Island maxima or representative values are not collection-site exposures.',
                'environment_status':'Manual source readings remain provisional; high island is not automatically volcanic.',
                'source_families':[family for family in families if set(family['record_ids']) & {record['id'] for record in forms}],
                'source_family_basis':'Families merge only through reviewed derivations; singleton source units are retained. Separate families and unassigned records do not establish independence.'}
    return {'contract':manifest['contract'], 'revision':tx.meta['revision'], 'basis':basis, 'rows':rows, 'manifest':manifest}


def export_zip(table: dict) -> bytes:
    output = io.BytesIO()
    stream = io.StringIO(newline='')
    rows = table['rows']
    columns = list(rows[0]) if rows else ['place_id', 'set', 'attestation_status', 'coverage_statuses', 'dataset_revision']
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        writer.writerow({key:json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (list, dict))
                         else '' if value is None else value for key, value in row.items()})
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('place-set-inputs.csv', '\ufeff'+stream.getvalue())
        archive.writestr('manifest.json', json.dumps(table['manifest'], ensure_ascii=False, sort_keys=True, indent=2))
    return output.getvalue()
