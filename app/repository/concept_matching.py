"""Find the same or similar concepts across document graphs and join them for viewing.

Deterministic and read-only: the source graphs keep their own entities, evidence
and review decisions. A joined node is a view over several source accounts and
records which accounts it contains and why they were matched. A name match is
not proof of identity, so joined nodes are always labelled as suggestions.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import copy
from difflib import SequenceMatcher
import hashlib
import re
import unicodedata

# A shared label does not collapse distinct taxonomic ranks or event/category types.
# Anything not listed here also joins only with its own type.
TYPE_CLASSES = {
    "WordForm": "form", "Language": "language", "Place": "place", "Person": "person",
    "Organization": "organization", "TimeExpression": "time",
    "LanguageVariety": "language",
}
FUZZY_CLASSES = {"place", "language", "person", "organization"}
FUZZY_RATIO = 0.92
FUZZY_MIN_LENGTH = 6
STOP_LABELS = {"the", "and", "of", "a", "an", "it", "this", "that", "unknown", "other", "various", "etc"}
LANGUAGE_ALIASES = {
    "trukese": "chuukese", "truk": "chuukese", "chuuk": "chuukese", "ponapean": "pohnpeian",
    "ponape": "pohnpeian", "pohnpei": "pohnpeian", "belauan": "palauan", "palau": "palauan",
    "yap": "yapese", "woleai": "woleaian", "ulithi": "ulithian", "mokil": "mokilese",
    "satawal": "satawalese", "gilbertese": "kiribati", "kusaiean": "kosraean", "kosrae": "kosraean",
    "ilocano": "ilokano", "iloko": "ilokano", "chamoru": "chamorro", "hova": "malagasy",
    "merina": "malagasy", "pulawat": "puluwatese", "puluwat": "puluwatese",
    # Common dictionary codes (Bender et al. 2003; Wolff 1994). Ambiguous codes are left out.
    "chk": "chuukese", "pul": "puluwatese", "wol": "woleaian", "pon": "pohnpeian", "mrs": "marshallese",
    "ksr": "kosraean", "crl": "carolinian", "uli": "ulithian", "yap": "yapese", "tag": "tagalog",
    "ceb": "cebuano", "ilk": "ilokano", "jav": "javanese",
    "fij": "fijian", "mlg": "malagasy", "sun": "sundanese", "bug": "buginese",
}
AMBIGUOUS_LANGUAGE_CODES = {"mal", "tbb", "ngd"}
FORM_WITHOUT_LANGUAGE_MIN = 4
UNKNOWN_SCOPE_VALUES = {"", "unknown", "unspecified", "not recorded", "unrecorded", "unavailable", "?"}
SCOPE_ALIASES = {"taxon_rank": "rank", "taxon_namespace": "namespace", "taxonomy_namespace": "namespace",
                 "typology_scheme_id": "scheme_id"}
CONTEXT_FIELDS = {"rank", "taxon_rank", "namespace", "taxonomy_namespace", "taxon_namespace", "scheme_id",
                  "typology_scheme_id", "language_id", "place_id", "time_id", "case_id", "place", "time",
                  "date", "period", "start_date", "end_date"}
NON_IDENTITY_PREDICATES = {"different", "distinct", "is_not", "non_identity", "nonidentity", "excludes",
                           "disjoint_with", "identification_uncertain", "opposite_of", "antonym_of", "mutually_exclusive_with"}
INSTANCE_TYPES = {"Activity", "Artifact", "ArchaeologicalObject", "Assemblage", "FindContext", "ProductionCase",
                  "MaterialBatch", "Participation", "Participant", "LinguisticAttestation", "ReportedStage",
                  "DatingAssessment", "Event", "Observation", "ActivityOccurrence"}


def normalize(value) -> str:
    """Case-, diacritic- and punctuation-insensitive key; ŋ and ʷ keep their sound."""
    text = unicodedata.normalize("NFKD", str(value or "")).casefold()
    text = text.replace("ŋ", "ng").replace("ʷ", "w").replace("ː", "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[*ʔ'’`ʻ‘\"“”()\[\]{}.,;:!?/\\|_-]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_language(value) -> str:
    text = normalize(re.sub(r"\(.*?\)", " ", str(value or "")))
    text = re.sub(r"\s+(language|dialect)$", "", text)
    return LANGUAGE_ALIASES.get(text, text)


def _form_label(value) -> str:
    """Keep phonemic marks, length, glottals and reconstruction markers intact."""
    return unicodedata.normalize("NFC", " ".join(str(value or "").casefold().split()))


def _form_keys(value) -> set[str]:
    """A word form's spellings for matching, ignoring conventions that do not change the word.

    Hyphens and spaces only split reduplications; an OCR digit between letters is the letter it imitates
    (``b1ab1anga`` = ``blablanga``). A trailing digit is either a dictionary's
    homonym number (Sohn's ``rang1`` = ``rang``) or an OCR ``l`` (``goco1`` =
    ``gocol``), so both readings are kept. Accents, length, glottals and the
    reconstruction asterisk still distinguish forms.
    """
    text = _form_label(value)  # ŋ and ng stay distinct: some transcriptions write [ŋg] as ng
    for digit, letter in (("1", "l"), ("0", "o"), ("5", "s")):
        text = re.sub(rf"(?<=[^\W\d_]){digit}(?=[^\W\d_])", letter, text)
        text = re.sub(rf"^{digit}(?=[^\W\d_]{{2}})", letter, text)
    text = re.sub(r"[\s\-‐‑–]+", "", text)
    keys = {text}
    match = re.fullmatch(r"(.*[^\W\d_])(\d+)", text)
    if match:
        keys = {match.group(1)}  # homonym number
        if match.group(2) in {"1", "0", "5"}:
            keys.add(match.group(1) + {"1": "l", "0": "o", "5": "s"}[match.group(2)])  # OCR letter
    return {key for key in keys if key}


def _kind(entity) -> str:
    return TYPE_CLASSES.get(entity.get("entity_type"), "type:" + str(entity.get("entity_type")))


def _language_label(entity) -> str:
    # A source's explicit expansion is safer than guessing what a dictionary code means.
    return normalize_language(entity.get("label_en") or entity.get("label_original"))


def _labels(entity) -> list[str]:
    values = [entity.get("label_original"), entity.get("label_en"), *(entity.get("aliases") or [])]
    seen = []
    for value in values:
        key = normalize(value)
        if len(key) >= 2 and not key.isnumeric() and key not in STOP_LABELS and key not in seen:
            seen.append(key)
    return seen


def _source_of(entity) -> str:
    return entity.get("source_id") or entity.get("source_account_id") or entity.get("account_id") or ""


def _scope_value(value, entities, seen=frozenset()):
    """Compare source-local scope references by their reported type/name and scope."""
    if isinstance(value, str):
        if value in entities and value not in seen:
            entity = entities[value]
            kind = _kind(entity)
            label = (_form_label(entity.get("label_original")) if kind == "form" else
                     _language_label(entity) if kind == "language" else normalize(entity.get("label_original")))
            return (kind, label, _scope_value(_entity_scope(entity), entities, seen | {value}))
        text = unicodedata.normalize("NFC", value).casefold().strip()
        return None if text in UNKNOWN_SCOPE_VALUES else text
    if isinstance(value, dict):
        return tuple(sorted((key, scoped) for key, item in value.items()
                            if key != "source_id" and (scoped := _scope_value(item, entities, seen)) is not None)) or None
    if isinstance(value, list):
        return tuple(sorted((scoped for item in value if (scoped := _scope_value(item, entities, seen)) is not None), key=repr)) or None
    return value


def _entity_scope(entity):
    scope = {**(entity.get("scope") or {})}
    scope.update({key: entity[key] for key in CONTEXT_FIELDS if key in entity and key not in scope})
    return {SCOPE_ALIASES.get(key, key): value for key, value in scope.items() if key != "source_id"}


def _compatible(left, right, entities, languages, blocked):
    if _kind(left) != _kind(right) or frozenset((left["entity_id"], right["entity_id"])) in blocked:
        return False
    if _kind(left) == "form":
        left_languages, right_languages = languages[left["entity_id"]], languages[right["entity_id"]]
        if left_languages and right_languages and left_languages != right_languages:
            return False
    left_scope, right_scope = _entity_scope(left), _entity_scope(right)
    for key in left_scope.keys() & right_scope.keys():
        left_value = _scope_value(left_scope[key], entities)
        right_value = _scope_value(right_scope[key], entities)
        if left_value is not None and right_value is not None and left_value != right_value:
            return False
    return True


def _blocks_join(statement):
    predicate = re.sub(r"[\s-]+", "_", str(statement.get("predicate", "")).casefold())
    return (statement.get("polarity") in {"negative", "contradictory"} or
            predicate in NON_IDENTITY_PREDICATES or
            any(token in predicate for token in ("different_from", "distinct_from", "not_same", "not_identical",
                                                  "not_equivalent", "contradict", "incompatible", "disjoint")))


class _Union:
    def __init__(self):
        self.parent = {}
        self.members = {}

    def find(self, item):
        if item not in self.parent:
            self.parent[item] = item
            self.members[item] = {item}
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left, right):
        a, b = self.find(left), self.find(right)
        if a != b:
            root, other = min(a, b), max(a, b)
            self.parent[other] = root
            self.members[root].update(self.members.pop(other))


def concept_groups(graph: dict) -> list[dict]:
    """Groups of two or more entities from different source accounts that match."""
    entities = {row["entity_id"]: row for row in graph.get("entities", [])}
    languages = defaultdict(set)
    statements = [row for field in ("assertions", "alignments", "inferences", "supported_relationships")
                  for row in graph.get(field, [])]
    blocked = {frozenset((row.get("subject_id"), row.get("object_id"))) for row in statements if _blocks_join(row)}
    for statement in graph.get("assertions", []):
        if (statement.get("predicate") == "attested_in_variety" and statement.get("object_id") in entities
                and statement.get("polarity", "positive") == "positive"):
            language = _language_label(entities[statement["object_id"]])
            if language:
                languages[statement.get("subject_id")].add(language)
    for entity_id, entity in entities.items():
        language_id = _entity_scope(entity).get("language_id")
        if language_id in entities:
            language = _language_label(entities[language_id])
            if language:
                languages[entity_id].add(language)
    keys = defaultdict(list)
    forms_by_spelling = defaultdict(list)
    reasons = {}
    for entity_id, entity in entities.items():
        entity_type = str(entity.get("entity_type", ""))
        if not _source_of(entity) or entity_type in INSTANCE_TYPES or entity_type.endswith(("Instance", "Record")):
            continue  # matching names do not identify the same physical object, context or event
        kind = _kind(entity)
        labels = _labels(entity)
        if kind == "form":
            # A word form is the same only in the same language; spelling alone is not enough.
            for spelling in _form_keys(entity.get("label_original")):
                if len(languages[entity_id]) == 1:
                    keys[("form", spelling, next(iter(languages[entity_id])))].append(entity_id)
                if len(spelling) >= FORM_WITHOUT_LANGUAGE_MIN:
                    forms_by_spelling[spelling].append(entity_id)
        elif kind == "language":
            labels = {_language_label(entity), *(normalize_language(value) for value in entity.get("aliases", []))}
            if entity.get("label_en"):
                labels.difference_update(AMBIGUOUS_LANGUAGE_CODES)
            for label in labels:
                if label:
                    keys[("language", label)].append(entity_id)
        else:
            for label in labels:
                keys[(kind, label)].append(entity_id)
    union = _Union()

    def try_join(left, right, reason, same_source=False):
        left_root, right_root = union.find(left), union.find(right)
        if left_root == right_root:
            return
        left_members, right_members = union.members[left_root], union.members[right_root]
        # Exact repeats inside one source (one node per passage) may merge;
        # near matches still need two different sources.
        if not same_source and len({_source_of(entities[m]) for m in left_members | right_members}) < 2:
            return
        # An unscoped/aliased node must never bridge incompatible known accounts.
        if not all(_compatible(entities[a], entities[b], entities, languages, blocked)
                   for a in left_members for b in right_members):
            return
        union.union(left, right)
        reasons.setdefault(left, reason)
        reasons.setdefault(right, reason)

    for key, members in keys.items():
        if len(members) < 2:
            continue
        single = len({_source_of(entities[m]) for m in members}) < 2
        reason = ("the same name repeated in this source" if single else
                  "same word form in the same language" if key[0] == "form" else
                  "same language name" if key[0] == "language" else "same name")
        for index, left in enumerate(members):
            for right in members[index + 1:]:
                try_join(left, right, reason, same_source=True)
    # A form recorded without a language joins the same spelling only when every
    # member that does have a language agrees on one; otherwise it stays apart.
    for spelling, members in forms_by_spelling.items():
        unknown = [m for m in members if not languages.get(m)]
        known_languages = {language for m in members for language in languages.get(m, ())}
        if not unknown or len(known_languages) != 1 or len({_source_of(entities[m]) for m in members}) < 2:
            continue
        known = [m for m in members if languages[m]]
        for left in known:
            # Attach missing-language accounts to a known anchor, never to each
            # other when all compatible known anchors have been excluded.
            for right in sorted(unknown, key=lambda m: _source_of(entities[m]) == _source_of(entities[left])):
                try_join(left, right, "same word form (language not recorded in every source)")
    # Near-identical proper names are review suggestions; taxonomic labels and
    # generic meanings require exact names and compatible types/scopes.
    blocks = defaultdict(list)
    for entity_id, entity in entities.items():
        kind = _kind(entity)
        label = _language_label(entity) if kind == "language" else normalize(entity.get("label_original"))
        if _source_of(entity) and kind in FUZZY_CLASSES and len(label) >= FUZZY_MIN_LENGTH:
            blocks[(kind, label[:3])].append((entity_id, label))
    for members in blocks.values():
        if len(members) > 400:
            continue  # bounded work per block
        for index, (left, left_label) in enumerate(members):
            for right, right_label in members[index + 1:]:
                if left_label == right_label or _source_of(entities[left]) == _source_of(entities[right]):
                    continue
                if abs(len(left_label) - len(right_label)) > 2:
                    continue
                if SequenceMatcher(None, left_label, right_label).ratio() >= FUZZY_RATIO:
                    try_join(left, right, "near-identical spelling")
    grouped = defaultdict(list)
    for entity_id in entities:
        if entity_id in union.parent:
            grouped[union.find(entity_id)].append(entity_id)
    groups = []
    for members in grouped.values():
        accounts = {_source_of(entities[m]) for m in members}
        if len(members) < 2:
            continue
        members.sort()
        label = Counter(entities[m].get("label_original") for m in members).most_common(1)[0][0]
        types = Counter(entities[m].get("entity_type") for m in members).most_common(1)[0][0]
        groups.append({"group_id": "JOINED:" + hashlib.sha256("|".join(members).encode()).hexdigest()[:20],
                       "label": label, "entity_type": types, "entity_ids": members,
                       "account_count": len(accounts),
                       "reasons": sorted({reasons.get(m, "same name") for m in members})})
    groups.sort(key=lambda group: (-group["account_count"], group["label"] or ""))
    return groups


def join_graph(graph: dict, groups: list[dict]) -> dict:
    """Replace each group's members with one node so their connections meet."""
    graph = copy.deepcopy(graph)
    entities = {row["entity_id"]: row for row in graph.get("entities", [])}
    sources = {row["source_id"]: row for row in graph.get("sources", [])}
    replacement = {}
    joined_nodes = []
    for group in groups:
        members = [entities[m] for m in group["entity_ids"] if m in entities]
        if len(members) < 2:
            continue
        representative = next((m for m in members if m.get("label_original") == group["label"]), members[0])
        labels = []
        for member in members:
            for value in (member.get("label_original"), *(member.get("aliases") or [])):
                if value and value != group["label"] and value not in labels:
                    labels.append(value)
        node = {**{k: v for k, v in representative.items() if k not in {"entity_id", "aliases", "evidence_ids"}},
                "entity_id": group["group_id"], "label_original": group["label"], "aliases": labels[:20],
                "evidence_ids": sorted({e for m in members for e in m.get("evidence_ids", [])}),
                "joined": True, "join_reasons": group["reasons"],
                "joined_from": [{"entity_id": m["entity_id"], "label": m.get("label_original"),
                                 "original_id": m.get("original_id", m["entity_id"]),
                                 "source_id": m.get("source_id"),
                                 "label_original": m.get("label_original"),
                                 "entity_type": m.get("entity_type"),
                                 "source_title": (sources.get(m.get("source_id")) or {}).get("title"),
                                 "scope": m.get("scope", {}), "origin_run_id": m.get("origin_run_id"),
                                 "run_id": m.get("origin_run_id")} for m in members],
                "review_status": "needs_specialist_review"}
        joined_nodes.append(node)
        for member in members:
            replacement[member["entity_id"]] = group["group_id"]
    if not replacement:
        return {**graph, "joined_groups": 0}

    def remap_scope(value, key=""):
        if isinstance(value, dict):
            return {name: remap_scope(child, name) for name, child in value.items()}
        if isinstance(value, list):
            return [remap_scope(child, key) for child in value]
        if isinstance(value, str) and key != "source_id" and (key.endswith("_id") or key.endswith("_ids")):
            return replacement.get(value, value)
        return value

    def scoped(row):
        original_scope = row.get("scope", {})
        scope = remap_scope(original_scope)
        if scope != original_scope:
            return {**row, "scope": scope, "origin_scope": row.get("origin_scope", original_scope)}
        return row

    def remap(rows):
        result = []
        for row in rows:
            row = scoped(row)
            subject = replacement.get(row.get("subject_id"), row.get("subject_id"))
            obj = replacement.get(row.get("object_id"), row.get("object_id")) if row.get("object_id") else row.get("object_id")
            if subject != row.get("subject_id"):
                row = {**row, "origin_subject_id": row.get("origin_subject_id", row.get("subject_id")), "subject_id": subject}
            if obj != row.get("object_id"):
                row = {**row, "origin_object_id": row.get("origin_object_id", row.get("object_id")), "object_id": obj}
            # A visual self-loop still carries its original source assertion.
            result.append(row)
        return result

    joined = {**graph,
              "entities": [scoped(row) for row in graph.get("entities", []) if row["entity_id"] not in replacement] +
                          [scoped(row) for row in joined_nodes],
              "assertions": remap(graph.get("assertions", [])),
              "alignments": remap(graph.get("alignments", [])),
              "inferences": remap(graph.get("inferences", [])),
              "supported_relationships": remap(graph.get("supported_relationships", [])),
              "joined_groups": len(joined_nodes),
              "joined_entities": len(replacement),
              # Shared across documents vs one document's repeated mentions.
              "shared_groups": sum(len({row.get("source_id") for row in node["joined_from"]}) > 1 for node in joined_nodes),
              "repeat_groups": sum(len({row.get("source_id") for row in node["joined_from"]}) <= 1 for node in joined_nodes)}
    return joined
