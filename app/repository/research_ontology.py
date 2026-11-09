"""Opt-in scholarly vocabulary outside the pinned legacy pipeline sources."""
from copy import deepcopy

from .knowledge_pipeline.ontologies import ONTOLOGY_TEMPLATES, ontology_template as legacy_template
from .turmeric_pilot.extraction import turmeric_ontology


def ontology_templates():
    return [*deepcopy(ONTOLOGY_TEMPLATES), {
        "id": "research", "label": "Scientific research",
        "description": "Questions, methods, datasets, metrics, hypotheses, authors and attributed results."}, {
        "id": "turmeric", "label": "Micronesian turmeric",
        "description": "Original word forms, attested senses, places and documented cultivation or trade."}]


def ontology_template(template_id):
    if template_id == "turmeric":
        return turmeric_ontology()
    if template_id != "research":
        return legacy_template(template_id)
    ontology = deepcopy(legacy_template("general"))
    ontology.update(ontology_id="urn:workbench:ontology:scientific-research", version="1.0.0",
                    design="Source-scoped research claims; evidence and interpretation remain attributed.")
    ontology["entity_types"].update({
        "ResearchQuestion": "An explicit research question, including its scope; not a result.",
        "Method": "A named or described research procedure, model, analysis or experimental method.",
        "Dataset": "An identified dataset, corpus or sample collection; similar names do not establish identity.",
        "Metric": "A named evaluation measure; not its observed numerical value.",
        "Hypothesis": "An attributed proposition being proposed or tested, not an established fact.",
        "Author": "A person or group explicitly credited with authorship; names alone are not global identities.",
        "Result": "A source-attributed finding with its stated conditions and uncertainty; not an independent fact.",
    })
    ontology["predicates"].update({
        "investigates": {"definition": "A source explicitly investigates a question or hypothesis.",
                         "object_types": ["ResearchQuestion", "Hypothesis"], "requires_object": True},
        "uses_method": {"definition": "An explicit use of a research method in the reported work.",
                        "object_types": ["Method"], "requires_object": True},
        "evaluates_on": {"definition": "A method or reported result is explicitly evaluated on the named dataset.",
                         "object_types": ["Dataset"], "requires_object": True},
        "measured_by": {"definition": "An explicitly reported use of an evaluation metric; does not invent a score.",
                        "object_types": ["Metric"], "requires_object": True},
        "reports_result": {"definition": "A source attributes a finding to an author, method or dataset.",
                           "object_types": ["Result"], "requires_object": True},
        "supports_hypothesis": {"definition": "The source interprets a result as supporting a hypothesis; not causal proof.",
                                "subject_types": ["Result"], "object_types": ["Hypothesis"], "requires_object": True},
        "challenges_hypothesis": {"definition": "The source interprets a result as challenging a hypothesis.",
                                  "subject_types": ["Result"], "object_types": ["Hypothesis"], "requires_object": True},
        "reported_value": {"definition": "An attributed result/metric value with original conditions retained.",
                           "subject_types": ["Result", "Metric"]},
    })
    return ontology
