"""Connect saved document graphs to the turmeric findings (TM, KU, AL, CY).

Inputs: a folder of downloaded graph_input/validated_preview JSON files (+ index.json)
and the findings package. Output: connections.json (all hits) and a printed summary.
Read-only analysis; nothing is written to the Workbench.
"""
import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

GRAPHS, FINDINGS, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])

# The three Kikusawa papers are the narrative itself; every other document is outside support.
KIKUSAWA = {"cd9a8abe": "K2010", "9105363a": "K2009s", "2d2118da": "KR2007"}


def norm_form(value):
    value = unicodedata.normalize("NFKD", value or "").casefold()
    value = value.replace("ŋ", "ng").replace("ʷ", "w").replace("ː", "").replace("ɛ", "e").replace("ɔ", "o")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[*ʔ'’`ʻ\-\s\.\(\)\[\]/,;:!?\"“”]", "", value)
    return value


LANG_ALIASES = {
    "trukese": "chuukese", "truk": "chuukese", "chuuk": "chuukese", "lagoon chuukese": "chuukese",
    "ponapean": "pohnpeian", "ponape": "pohnpeian", "pohnpei": "pohnpeian",
    "belauan": "palauan", "palau": "palauan", "yap": "yapese", "woleai": "woleaian",
    "ulithi": "ulithian", "fais": "ulithian", "mokil": "mokilese", "satawal": "satawalese",
    "gilbertese": "kiribati", "kosrae": "kosraean", "kusaiean": "kosraean", "marshall": "marshallese",
    "puluwat": "puluwatese", "mortlocks": "mortlockese", "sonsorol": "sonsorolese", "tobi": "tobian",
    "malagasy (hova)": "malagasy", "hova": "malagasy", "merina": "malagasy", "betsimisaraka": "malagasy",
    "ilocano": "ilokano", "iloko": "ilokano", "chamoru": "chamorro", "guam": "chamorro",
}


def norm_lang(value):
    value = unicodedata.normalize("NFKD", value or "").casefold()
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).strip()
    value = re.sub(r"^(proto[- ]?|p)(?=[a-z])", "proto-", value) if value.startswith("proto") else value
    base = re.sub(r"\s*\(.*?\)\s*", " ", value).strip()
    return LANG_ALIASES.get(value) or LANG_ALIASES.get(base) or base


def rows(path):
    with open(path, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# ---------- anchors from the findings package ----------
anchors = []  # (normalized form, language, finding/set, anchor id, printed form)
cognates = {row["Form_ID"]: row["Cognateset_ID"] for row in rows(FINDINGS / "table5_dataset/cldf/cognates.csv")}
languages = {row["ID"]: row["Name"] for row in rows(FINDINGS / "table5_dataset/cldf/languages.csv")}
for row in rows(FINDINGS / "table5_dataset/cldf/forms.csv"):
    anchors.append((norm_form(row["Form"]), norm_lang(languages.get(row["Language_ID"], row["Language_Printed"])),
                    "TM set " + cognates.get(row["ID"], row.get("Set") or "?"), row["ID"], row["Form"], row["Comment"]))
for row in rows(FINDINGS / "kr2007/forms.csv"):
    anchors.append((norm_form(row["Form"]), norm_lang(row["Language_Printed"]), "KU *" + (row["Etymon"] or "?"),
                    row["ID"], row["Form"], row["Gloss_Printed"]))
for row in rows(FINDINGS / "k2010/forms.csv"):
    anchors.append((norm_form(row["Form"]), norm_lang(row["Language_Printed"]), "AL *" + (row["Etymon"] or "?"),
                    row["ID"], row["Form"], row["Gloss_Printed"]))
for row in rows(FINDINGS / "k2010/cy_protoforms.csv"):
    anchors.append((norm_form(row["Form"]), norm_lang(row["Protolanguage"]), "CY", row["ID"], row["Form"], row["Meaning"]))
by_form = defaultdict(list)
for anchor in anchors:
    if len(anchor[0]) >= 3:
        by_form[anchor[0]].append(anchor)

# Shape patterns for sets/etyma whose reflexes vary more than exact forms allow.
PATTERNS = [
    ("TM set A (kesol/guchol)", re.compile(r"^(kesol+|kesoll|ke?sol|guc?hol|gocol|ochol|kosol|gutsol)$")),
    ("TM set B (jafan)", re.compile(r"^(j|s|h|y)afan$|^(j|s|h)aafan$")),
    ("TM set C (teik)", re.compile(r"^(te?ik|taik|tike|teyik|tayik)$")),
    ("TM set D (*yaŋo)", re.compile(r"^(y?ango|yang|ango|yanga)$")),
    ("TM set E (*deŋwa/lenga)", re.compile(r"^(lenga|renga|reng|leng|rena|rengi|lengi|dengwa|denga|ren|rang)$")),
    ("KU *kúnij", re.compile(r"^(kunyit|kunig|kunir|kunit|kuning|kunyi[dt]|kunis|hunitra|unig|kunij|kunid|kuniq|kuneg)$")),
    ("KU *temu", re.compile(r"^(temu|tamu|tamutamu|damudamu|temulawak|temmu)$")),
    ("AL *kape", re.compile(r"^(kape|kapi|kabe|ape)$")),
    ("CY *pulaka", re.compile(r"^(p|pw|b|f)?w?u(l|r)aka?$|^(pula|pulak|pwula|pwuna|puraka|bulaka|babai)$")),
]
SENSE_TOPICS = {
    "turmeric": re.compile(r"turmeric|curcuma|kunyit|saffron", re.I),
    "dye/colour": re.compile(r"\bdye|yellow|\bred\b|orange|colou?r|paint|pigment", re.I),
    "ritual/body": re.compile(r"ritual|ceremon|cosmetic|skin|rub|body|medicin|magic|dance", re.I),
    "powder": re.compile(r"powder|pounded|grated", re.I),
    "alocasia/taro": re.compile(r"alocasia|giant taro|colocasia|\btaro\b|cyrtosperma|swamp taro|typhonodorum", re.I),
    "ginger": re.compile(r"ginger|zingiber", re.I),
    "exchange/trade": re.compile(r"trade|tribute|exchange|sawei|gift", re.I),
}


def doc_key(index_row):
    for document in index_row.get("documents") or []:
        locator = document.get("locator", "")
        match = re.search(r"material/([0-9a-f-]{8})", locator)
        if match:
            return match.group(1)
    return None


index = json.loads((GRAPHS / "index.json").read_text())
hits, topics, relations, place_hits = [], defaultdict(list), [], []
docs_seen = {}
for row in index:
    data = json.loads((GRAPHS / f"{row['run_id']}.json").read_text())
    material = doc_key(row)
    short = KIKUSAWA.get(material) or re.sub(r"^GPU graph — ", "", row["title"] or "")[:60]
    docs_seen[row["run_id"]] = {"doc": short, "material": material, "status": row["status"],
                                "kikusawa": material in KIKUSAWA, "entities": row["entities"]}
    entities = {e["entity_id"]: e for e in data.get("entities", [])}
    evidence = {e["evidence_id"]: e.get("text", "") for e in data.get("evidence", [])}
    language_of, senses_of, referent_of = defaultdict(set), defaultdict(set), defaultdict(set)
    for a in data.get("assertions", []):
        subject, obj = entities.get(a.get("subject_id")), entities.get(a.get("object_id"))
        if not subject or not obj:
            continue
        predicate = a.get("predicate")
        if predicate == "attested_in_variety":
            language_of[subject["entity_id"]].add(obj["label_original"])
        elif predicate == "has_sense":
            senses_of[subject["entity_id"]].add(obj["label_original"])
        elif predicate == "sense_refers_to":
            referent_of[subject["entity_id"]].add(obj["label_original"])
        if predicate in {"reported_borrowed_from", "reported_cognate_of", "reported_sound_correspondence_with",
                         "trade_from", "trade_to", "related_to"}:
            relations.append({"doc": short, "run": row["run_id"], "subject": subject["label_original"],
                              "subject_type": subject["entity_type"], "predicate": predicate,
                              "object": obj["label_original"], "object_type": obj["entity_type"],
                              "quote": " | ".join(evidence.get(i, "")[:220] for i in a.get("evidence_ids", [])[:1])})
    for entity in entities.values():
        quote = " | ".join(evidence.get(i, "")[:220] for i in entity.get("evidence_ids", [])[:1])
        if entity["entity_type"] == "Place":
            place_hits.append({"doc": short, "place": entity["label_original"], "quote": quote})
        if entity["entity_type"] != "WordForm":
            continue
        form = entity["label_original"]
        nf = norm_form(form)
        langs = sorted(language_of[entity["entity_id"]])
        senses = sorted(senses_of[entity["entity_id"]])
        sense_text = " ; ".join(senses) + " " + quote
        record = {"doc": short, "run": row["run_id"], "kikusawa": material in KIKUSAWA, "form": form,
                  "languages": langs, "senses": senses, "quote": quote}
        matched = False
        for anchor in by_form.get(nf, []):
            same_lang = any(norm_lang(lang) == anchor[1] for lang in langs)
            hits.append({**record, "link": anchor[2], "anchor": anchor[3], "anchor_form": anchor[4],
                         "anchor_language": anchor[1], "same_language": same_lang, "kind": "exact_form"})
            matched = True
        for name, pattern in PATTERNS:
            if pattern.match(nf) and not matched:
                hits.append({**record, "link": name, "anchor": None, "anchor_form": None,
                             "anchor_language": None, "same_language": None, "kind": "pattern"})
        for topic, pattern in SENSE_TOPICS.items():
            if pattern.search(sense_text):
                topics[topic].append(record)

OUT.write_text(json.dumps({"documents": docs_seen, "hits": hits, "topics": topics,
                           "relations": relations, "places": place_hits}, ensure_ascii=False, indent=1))
outside = [h for h in hits if not h["kikusawa"]]
print(f"{len(docs_seen)} graphs; {len(hits)} form links ({len(outside)} from outside the Kikusawa papers)")
by_link = defaultdict(list)
for h in outside:
    by_link[h["link"]].append(h)
for link, items in sorted(by_link.items()):
    docs = sorted({h["doc"][:28] for h in items})
    print(f"\n== {link}: {len(items)} hits in {len(docs)} docs: {docs}")
    for h in items[:12]:
        print(f"   {h['form']!r:18} {','.join(h['languages'])[:22]:22} anchor={h['anchor']} {h['anchor_language'] or ''} same_lang={h['same_language']} "
              f"senses={'; '.join(h['senses'])[:60]!r} [{h['doc'][:22]}]")
print("\nTopic counts (outside Kikusawa):", {t: sum(not r["kikusawa"] for r in v) for t, v in topics.items()})
print("Relations:", len(relations))
