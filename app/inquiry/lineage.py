"""Researcher-reviewed source genealogy; disjoint citations imply no independence."""
from __future__ import annotations

from copy import deepcopy
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .models import Strict
from .store import NotFound, Transaction, digest, now

STRONG_RELATIONS = {"copied_from", "quotes", "derived_from", "reports_observation"}
HISTORY_LIMIT = 20


class SourceNode(Strict):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=1000)
    kind: Literal["collection_event", "publication", "lexical_entry", "other"] = "publication"
    citation: str = Field(default="", max_length=2000)
    url: str = Field(default="", max_length=2000)
    collector: str = Field(default="", max_length=1000)
    observed_date: str = Field(default="", max_length=1000)
    locality: str = Field(default="", max_length=1000)
    note: str = Field(default="", max_length=8000)

    @field_validator("id", "title")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source id/title must not be blank")
        return value

    @field_validator("url")
    @classmethod
    def web_url(cls, value: str) -> str:
        if value and not value.startswith(("http://", "https://")):
            raise ValueError("source URLs must start with http:// or https://")
        return value


class SourceEdge(Strict):
    id: str = Field(min_length=1, max_length=100)
    from_node: str = Field(min_length=1, max_length=100)
    to_node: str = Field(min_length=1, max_length=100)
    relation: Literal["copied_from", "quotes", "derived_from", "reports_observation", "possible_shared_origin"]
    basis: str = Field(default="", max_length=8000)
    note: str = Field(default="", max_length=8000)


class SourceAssignment(Strict):
    record_id: str = Field(min_length=1, max_length=200)
    node_id: str = Field(min_length=1, max_length=100)


class LineageIn(Strict):
    nodes: list[SourceNode] = Field(default_factory=list, max_length=500)
    edges: list[SourceEdge] = Field(default_factory=list, max_length=1000)
    assignments: list[SourceAssignment] = Field(default_factory=list, max_length=1000)
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default="", max_length=200)

    @field_validator("note")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a source-lineage revision needs a note")
        return value

    @model_validator(mode="after")
    def source_graph(self):
        nodes = {node.id for node in self.nodes}
        if len(nodes) != len(self.nodes) or len({edge.id for edge in self.edges}) != len(self.edges):
            raise ValueError("source node and edge ids must be unique")
        graph = {node: [] for node in nodes}
        for edge in self.edges:
            if not edge.id.strip() or edge.from_node not in nodes or edge.to_node not in nodes:
                raise ValueError("source edges need an id and two existing source nodes")
            if edge.from_node == edge.to_node:
                raise ValueError("a source cannot derive from itself")
            if edge.relation in STRONG_RELATIONS:
                graph[edge.from_node].append(edge.to_node)
        visiting, done = set(), set()
        def visit(node):
            if node in visiting:
                raise ValueError("asserted source derivation must not contain a cycle")
            if node in done:
                return
            visiting.add(node)
            for target in graph[node]:
                visit(target)
            visiting.remove(node)
            done.add(node)
        for node in nodes:
            visit(node)
        pairs = [(assignment.record_id, assignment.node_id) for assignment in self.assignments]
        if len(pairs) != len(set(pairs)) or any(node not in nodes for _, node in pairs):
            raise ValueError("source assignments need distinct record/node pairs and existing source nodes")
        return self


class LineageReviewIn(Strict):
    status: Literal["reviewed", "needs_revision"]
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default="", max_length=200)

    @field_validator("note")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a source relationship review needs a note")
        return value


def source_families(lineage: dict) -> list[dict]:
    nodes = {node["id"]: node for node in lineage.get("nodes", [])}
    parent = {node: node for node in nodes}
    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node
    for edge in lineage.get("edges", []):
        if (edge.get("relation") in STRONG_RELATIONS and edge.get("review", {}).get("status") == "reviewed"
                and edge.get("from_node") in nodes and edge.get("to_node") in nodes):
            left, right = find(edge["from_node"]), find(edge["to_node"])
            parent[left] = right
    groups = {}
    for node in nodes:
        groups.setdefault(find(node), []).append(node)
    result = []
    for members in groups.values():
        members.sort()
        record_ids = sorted({assignment["record_id"] for assignment in lineage.get("assignments", [])
                             if assignment["node_id"] in members})
        title = next((nodes[node]["title"] for node in members if nodes[node].get("kind") == "collection_event"), nodes[members[0]]["title"])
        result.append({"id": "family_" + digest(members)[:12], "label": title,
                       "node_ids": members, "record_ids": record_ids})
    return sorted(result, key=lambda family: (family["label"].casefold(), family["id"]))


def lineage_view(tx: Transaction) -> dict:
    lineage = deepcopy(tx.meta.get("source_lineage") or {"version": 0, "nodes": [], "edges": [], "assignments": [],
                                                       "updated_by": None, "updated_at": None, "revision_note": ""})
    assigned = {item["record_id"] for item in lineage.get("assignments", [])}
    return {"revision": tx.meta["revision"] + bool(tx._dirty or tx._meta_dirty), "lineage": lineage,
            "families": source_families(lineage),
            "unassigned_records": [rid for rid, record in tx.items("records").items()
                                   if record.get("type") != "language_ref" and rid not in assigned],
            "independence": "not_established"}


def _persist(tx: Transaction, lineage: dict, previous: dict) -> dict:
    history = deepcopy(tx.meta.get("source_lineage_history") or [])
    if previous:
        history.append(previous)
    tx.set_meta({"source_lineage": lineage, "source_lineage_history": history[-HISTORY_LIMIT:]})
    return lineage_view(tx)


def save_lineage(tx: Transaction, body: LineageIn) -> dict:
    nodes = [node.model_dump() for node in body.nodes]
    assignments = []
    for item in body.assignments:
        assignments.append({"record_id": tx.resolve("records", item.record_id), "node_id": item.node_id})
    if len({(item["record_id"], item["node_id"]) for item in assignments}) != len(assignments):
        raise ValueError("source assignments must resolve to distinct record/node pairs")
    previous = deepcopy(tx.meta.get("source_lineage") or {})
    old_nodes = {node["id"]: node for node in previous.get("nodes", [])}
    old_edges = {edge["id"]: edge for edge in previous.get("edges", [])}
    edges = []
    for supplied in body.edges:
        edge = supplied.model_dump()
        old = old_edges.get(edge["id"], {})
        same_edge = {key: value for key, value in old.items() if key != "review"} == edge
        same_nodes = all(old_nodes.get(node_id) == next(node for node in nodes if node["id"] == node_id)
                         for node_id in (edge["from_node"], edge["to_node"]))
        if same_edge and same_nodes:
            review = deepcopy(old.get("review"))
        else:
            was_reviewed = old.get("review", {}).get("status") in {"reviewed", "needs_revision"}
            review = {"status": "needs_revision" if was_reviewed else "proposed", "by": None,
                      "at": now() if was_reviewed else None,
                      "note": "Automatically reopened after a source relationship or endpoint changed." if was_reviewed else ""}
        edge["review"] = review or {"status": "proposed", "by": None, "at": None, "note": ""}
        edges.append(edge)
    if all(previous.get(key, []) == value for key, value in (("nodes", nodes), ("edges", edges), ("assignments", assignments))):
        return lineage_view(tx)
    lineage = {"version": int(previous.get("version", 0)) + 1, "nodes": nodes, "edges": edges,
               "assignments": assignments, "updated_by": body.by or tx.actor, "updated_at": now(), "revision_note": body.note}
    return _persist(tx, lineage, previous)


def review_edge(tx: Transaction, edge_id: str, body: LineageReviewIn) -> dict:
    previous = deepcopy(tx.meta.get("source_lineage") or {})
    lineage = deepcopy(previous)
    edge = next((edge for edge in lineage.get("edges", []) if edge["id"] == edge_id), None)
    if edge is None:
        raise NotFound("source relationship not found")
    if body.status == "reviewed" and not edge.get("basis", "").strip():
        raise ValueError("record the evidence/basis for this source relationship before reviewing it")
    edge["review"] = {"status": body.status, "by": body.by or tx.actor, "at": now(), "note": body.note}
    lineage.update(version=int(previous.get("version", 0)) + 1, updated_by=body.by or tx.actor,
                   updated_at=now(), revision_note=body.note)
    return _persist(tx, lineage, previous)
