"""Source-scoped ontology used by manual and atomic graph extraction."""

from __future__ import annotations

from . import ONTOLOGY_ID as TURMERIC_ONTOLOGY_ID

TURMERIC_ONTOLOGY_VERSION = "micronesian-turmeric/1.0"


def turmeric_ontology() -> dict:
    observations = ["CultivationObservation", "TradeObservation", "ArchaeologicalObservation"]

    def relation(subjects: str | list[str], objects: str | list[str], definition: str) -> dict:
        return {
            "definition": definition,
            "subject_types": [subjects] if isinstance(subjects, str) else subjects.copy(),
            "object_types": [objects] if isinstance(objects, str) else objects.copy(),
            "requires_object": True,
        }

    return {
        "ontology_id": TURMERIC_ONTOLOGY_ID,
        "version": TURMERIC_ONTOLOGY_VERSION,
        "namespace": "urn:workbench:vocab:micronesian-turmeric:",
        "design": "Keep original lexical forms, described senses, referents and evidence-bearing events distinct. "
                  "Record only attributed source statements. Preserve negation and uncertainty. "
                  "No inferred taxonomy, identity, trade route or historical transmission.",
        "entity_types": {
            "WordForm": "An explicitly attested original lexical form, preserving spelling and diacritics; never a gloss.",
            "Sense": "The source's explicit gloss, meaning or use phrase for a form in this context. "
                     "A broad gloss such as turmeric need not distinguish plant, product, or another referent.",
            "Referent": "An explicitly named plant, prepared substance, or other thing denoted by a sense or described in an observation. "
                        "Do not infer a species or processing stage from a generic gloss.",
            "Language": "A language or variety explicitly named in the source; island names do not establish a language.",
            "Place": "An explicitly named geographic locality. Do not infer coordinates, island identity or exact boundaries.",
            "TimeExpression": "A stated date or range describing the attestation or observation, not the source publication date.",
            "CultivationObservation": "A source-documented observation or account of growing a plant; suitability does not establish cultivation.",
            "TradeObservation": "A source-documented event or account of exchange; unrelated terms at two locations do not establish trade.",
            "ArchaeologicalObservation": "A documented archaeological finding with an explicit context; do not treat a museum specimen as excavation evidence.",
        },
        "predicates": {
            "records_word_form": {
                "definition": "Manual annotation only: the source directly records this form but does not establish a sense, "
                              "variety or locality. Use the exact original word as a literal value. Omit from entity-object extraction.",
                "subject_types": ["WordForm"],
            },
            "has_sense": relation("WordForm", "Sense", "The passage or reviewed row explicitly glosses this form with this sense."),
            "attested_in_variety": relation("WordForm", "Language", "The source explicitly assigns the form to this variety."),
            "sense_refers_to": relation("Sense", "Referent", "The source explicitly identifies what this meaning denotes. "
                                       "Do not equate an ambiguous turmeric gloss with a species or a product."),
            "sense_reported_at": relation("Sense", "Place", "The source explicitly locates the attested sense at this place. "
                                          "Do not substitute a language's representative coordinates."),
            "reported_at": relation(observations, "Place", "The source explicitly locates the observation; retain the original role of the locality."),
            "trade_from": relation("TradeObservation", "Place", "This place is explicitly documented as an origin of the exchange."),
            "trade_to": relation("TradeObservation", "Place", "This place is explicitly documented as a destination of the exchange."),
            "observes_referent": relation(observations, "Referent", "The source explicitly associates this observation with this referent."),
            "dated_to": relation(["Sense", *observations], "TimeExpression", "The source explicitly dates the attestation or observation. "
                                 "Do not copy publication dates or dates from another claim."),
            "reported_cognate_of": relation("WordForm", "WordForm", "An author's explicitly reported cognacy judgment; retain attribution."),
            "reported_borrowed_from": relation("WordForm", "WordForm", "An author's explicit borrowing proposal with stated direction; retain attribution."),
            "reported_sound_correspondence_with": relation("WordForm", "WordForm", "An author's explicit sound correspondence between forms; "
                                                          "do not derive it from matching characters or meanings."),
        },
        "constraints": {
            "every_assertion_has_evidence": True,
            "source_scoped_identity_is_preserved": True,
            "unknown_is_not_absence": True,
            "specialist_review_is_not_automatically_generated": True,
        },
    }
