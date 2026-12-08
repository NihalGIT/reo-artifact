#!/usr/bin/env python3
"""SHACL-SPARQL encoding of the contract's obligations compared with the contract decisions (article,
Section VIII-D4; supplementary material, Table S12, part b).

1. Builds generated/reo-obligations-shacl.ttl: obligations O1-O9 as 17 SHACL-SPARQL constraints on
   reo:Requirement. The graph patterns are taken from the SPARQL encoding of the contract
   (scripts/sparql_oracle.py), with ?r bound to $this and sub-selects inlined (SHACL pre-binds $this and
   forbids VALUES). Each constraint tags its sh:message with a category:
     [H] hard check failed, [U] hard check undecidable, [O] open premise, [S] soft problem,
     [ND] seed goal or context undefined, [IL] ill-formed annotation, [NR] no referenced element.
   Severity: failed hard check (and ND, IL, NR) Violation, open premise Warning, soft problem Info. An
   undecidable hard check has no standard severity; it is written as a Violation and read either way.
2. Validates the base example and the 779 mutants of the corpus (scripts/run_evaluation.py) with pySHACL,
   and assesses the ten requirements with the checker on the same graphs.
3. Reads the reports in three ways: A (violation = rejected, an undecidable hard check counted as a
   violation; warning = conditional; information = accepted with reservations), B (the same, but an
   undecidable hard check counted as a warning), and C (the categories read with the contract's six states
   and their order), and compares each reading with the contract decisions.

Checks that the contract states computed here equal the recorded corpus (results/mutants.csv.gz).
Writes results/shacl_sparql_comparison.json and generated/tab_shacl_sparql_confusion.tex.
Usage: python scripts/shacl_sparql_comparison.py [--limit N]   (N mutants only, for a quick test)
About 1.5 hours on two cores; the work is split over all available cores."""
import csv, gzip, json, os, re, sys, time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
import rdflib
from rdflib import RDF, Namespace
from pyshacl import validate
import reo_checker as R
import run_evaluation as E
import sparql_oracle as O

SH = Namespace("http://www.w3.org/ns/shacl#")
SHAPES = ROOT / "generated" / "reo-obligations-shacl.ttl"
OUT = ROOT / "results" / "shacl_sparql_comparison.json"
TABLE = ROOT / "generated" / "tab_shacl_sparql_confusion.tex"
STATES = ["accepted", "accepted_with_reservations", "conditional", "pending_review", "rejected", "not_derived"]
ACC = {"accepted", "accepted_with_reservations"}


# --- 1. Constraints ------------------------------------------------------------------------------
def build_shapes():
    def this(s):  # bind the requirement to $this
        return re.sub(r"\?r\b", "$this", s)

    APPL = O.APPLICABLE
    APPL_EV = APPL.replace("?c", "?ev")
    EVID = f"""{{ $this {O.REFPATH} ?ev }} UNION {{ $this reo:hasSeedGoal ?es . ?es reo:refines* ?ev . ?ev rdf:type/rdfs:subClassOf* reo:Goal }}
      UNION {{ $this reo:assessedInContext ?ev }} UNION {{ {this(APPL_EV)} }}"""
    APPL_E = APPL.replace("?c", "?e")
    CONSULTED = f"""{{ $this {O.REFPATH} ?e }} UNION {{ $this (reo:hasSeedGoal|reo:assessedInContext) ?e }}
      UNION {{ $this reo:hasSeedGoal ?cs . ?cs reo:refines* ?e . ?e rdf:type/rdfs:subClassOf* reo:Goal }}
      UNION {{ {this(APPL_E)} }}
      UNION {{ {this(APPL)} ?c reo:hasException ?e . ?c rdf:type/rdfs:subClassOf* reo:Constraint }}"""

    def body(q):  # WHERE body of an oracle query, with $this
        b = q[q.index("WHERE") + len("WHERE"):].strip()
        assert b.startswith("{") and b.endswith("}")
        return this(b[1:-1])

    C = []  # (name, category, select)
    C.append(("ND-anchor", "ND", "SELECT $this WHERE { FILTER NOT EXISTS { " + body(O.Q_ANCHORED) + " } }"))
    C.append(("IL-illformed", "IL", "SELECT DISTINCT $this WHERE { " + body(O.Q_ILLFORMED) + " }"))
    C.append(("NR-norefs", "NR", f"SELECT $this WHERE {{ FILTER NOT EXISTS {{ $this {O.REFPATH} ?e }} }}"))
    C.append(("O1-O6-fail", "H", "SELECT DISTINCT $this ?value WHERE { " + body(O.Q_STRUCT_FAIL).replace("?why", "?value") + " }"))
    C.append(("O2-O6-undecidable", "U", "SELECT DISTINCT $this ?value WHERE { " + body(O.Q_DANGLING).replace("?why", "?value") + " }"))
    # O7: constraint outcomes (sub-select of the oracle inlined)
    q7 = body(O.Q_CONSTRAINTS)
    q7 = q7.replace("{ SELECT DISTINCT $this ?c WHERE { $this a reo:Requirement . " + this(APPL) + " } }", "{ " + this(APPL) + " }")
    assert "SELECT" not in q7, "sub-select left in O7"
    for name, cat, cond in (("O7-hard-fail", "H", '?level = "hard" && ?outcome = "fail"'),
                            ("O7-hard-unchecked", "U", '?level = "hard" && ?outcome = "unchecked"'),
                            ("O7-soft", "S", '?level = "soft" && ?outcome IN ("fail", "unchecked")')):
        C.append((name, cat, "SELECT DISTINCT $this (?c AS ?value) WHERE { " + q7 + f" FILTER({cond}) }}"))
    # O8: premises. Blocking takes precedence over affecting; a premise with conflicting data is O9.
    LIN = this(O.LINEAGE)
    UCONF = """FILTER NOT EXISTS { ?u ?ufp ?uv1, ?uv2 . FILTER(?uv1 != ?uv2) FILTER(?ufp IN (reo:status, reo:impactLevel)) }
     FILTER NOT EXISTS { ?u rdf:type/rdfs:subClassOf* ?uroot . VALUES ?uroot { reo:Actor reo:Goal reo:DomainConcept reo:Constraint
       reo:Context reo:Interaction reo:Action reo:DomainProperty reo:DomainInvariant } }"""
    BLOCK = f"?u rdf:type/rdfs:subClassOf* reo:Uncertainty . ?u reo:blocks ?lg . {LIN} {UCONF} OPTIONAL {{ ?u reo:status ?st }}"
    AFF = (f"?u rdf:type/rdfs:subClassOf* reo:Uncertainty . ?u reo:affects ?ev . {{ {EVID} }} {UCONF}"
           " FILTER NOT EXISTS { ?u reo:blocks ?lg2 . $this reo:hasSeedGoal ?s2 . ?s2 reo:refines* ?lg2 . ?lg2 rdf:type/rdfs:subClassOf* reo:Goal }"
           " OPTIONAL { ?u reo:status ?st } OPTIONAL { ?u reo:impactLevel ?im } BIND(COALESCE(STR(?im), \"high\") AS ?imp)")
    O8 = [("O8-blocking-open", "O", BLOCK + ' FILTER(STR(?st) = "unvalidated")'),
          ("O8-blocking-refuted", "H", BLOCK + ' FILTER(STR(?st) = "rejected")'),
          ("O8-blocking-unreadable", "U", BLOCK + ' FILTER(!BOUND(?st) || !(STR(?st) IN ("unvalidated", "validated", "rejected")))'),
          ("O8-affecting-open", "O", AFF + ' FILTER(STR(?st) = "unvalidated" && ?imp IN ("high", "critical"))'),
          ("O8-affecting-soft", "S", AFF + ' FILTER(STR(?st) = "unvalidated" && !(?imp IN ("high", "critical")))'),
          ("O8-affecting-unchecked", "U", AFF + ' FILTER(!BOUND(?st) || (STR(?st) != "unvalidated" && STR(?st) != "validated"))')]
    for name, cat, b in O8:
        C.append((name, cat, "SELECT DISTINCT $this (?u AS ?value) WHERE { " + b + " }"))
    # O9: conflicting data, several views, refinement cycle through the seed
    C.append(("O9-cycle", "U", "SELECT DISTINCT $this WHERE { " + body(O.Q_CYCLE) + " }"))
    qc = this(O.Q_CONFLICT[O.Q_CONFLICT.index("WHERE") + 5:]).strip()[1:-1]
    qc = qc.replace("{ " + this(O.CONSULTED) + " }", "{ " + CONSULTED + " }")
    assert "SELECT" not in qc, "sub-select left in O9"
    C.append(("O9-conflict", "U", "SELECT DISTINCT $this (?e AS ?value) WHERE { " + qc + " }"))
    qu = body(O.Q_CONFLICT_U).replace(this(O.EVIDENCE), EVID)
    assert "SELECT" not in qu, "sub-select left in O9u"
    C.append(("O9-conflict-premise", "U", "SELECT DISTINCT $this (?u AS ?value) WHERE { " + qu + " }"))

    def lit(s): return '"""' + s.replace('\\', '\\\\').replace('"""', '\\"""') + '"""'
    ttl = ["@prefix sh: <http://www.w3.org/ns/shacl#> .", "@prefix reo: <http://re-environment-onto.org/ontology#> .",
           "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .", "@prefix owl: <http://www.w3.org/2002/07/owl#> .",
           "@prefix ob: <http://re-environment-onto.org/shapes/obligations#> .", "",
           "ob: a owl:Ontology ; sh:declare",
           '  [ sh:prefix "reo" ; sh:namespace "http://re-environment-onto.org/ontology#"^^xsd:anyURI ] ,',
           '  [ sh:prefix "rdf" ; sh:namespace "http://www.w3.org/1999/02/22-rdf-syntax-ns#"^^xsd:anyURI ] ,',
           '  [ sh:prefix "rdfs" ; sh:namespace "http://www.w3.org/2000/01/rdf-schema#"^^xsd:anyURI ] ,',
           '  [ sh:prefix "xsd" ; sh:namespace "http://www.w3.org/2001/XMLSchema#"^^xsd:anyURI ] .', "",
           "ob:RequirementObligationShape a sh:NodeShape ; sh:targetClass reo:Requirement ;"]
    parts = []
    def novalues(s):  # SHACL forbids VALUES; a FILTER in the same group has the same effect
        return re.sub(r'VALUES (\?\w+) \{([^}]*)\}', lambda m: 'FILTER(' + m.group(1) + ' IN (' + ', '.join(m.group(2).split()) + '))', s)
    for name, cat, sel in C:
        sel = novalues(sel)
        assert 'VALUES' not in sel, name
        sev = {"H": "sh:Violation", "ND": "sh:Violation", "IL": "sh:Violation", "NR": "sh:Violation",
               "U": "sh:Violation", "O": "sh:Warning", "S": "sh:Info"}[cat]
        parts.append(f"  sh:sparql [ a sh:SPARQLConstraint ; sh:prefixes ob: ; sh:severity {sev} ;\n"
                     f"    sh:message \"[{cat}] {name}\" ;\n    sh:select {lit(sel)} ]")
    ttl.append(" ;\n".join(parts) + " .")
    return len(C), "\n".join(ttl) + "\n"


# --- 2. Validation of the corpus -----------------------------------------------------------------
W = {}


def init():
    E._init()
    W.update(E._W)
    W["ob"] = rdflib.Graph().parse(str(SHAPES))
    W["rid_of"] = {str(r): str(i) for r, i in W["req_graph"].query(
        "PREFIX reo: <http://re-environment-onto.org/ontology#> SELECT ?r ?i WHERE { ?r reo:requirementId ?i }")}


def run(g):
    env = R.project(g)
    states = {q.rid: R.validate(env, q).state for q in W["reqs"]}
    data = rdflib.Graph()
    for part in (W["onto"], g, W["req_graph"]):
        for t in part:
            data.add(t)
    _, report, _ = validate(data, shacl_graph=W["ob"], inference="none", advanced=True, allow_warnings=True)
    cats = defaultdict(set)
    for res in report.subjects(RDF.type, SH.ValidationResult):
        focus = str(report.value(res, SH.focusNode)); msg = str(report.value(res, SH.resultMessage))
        cats[W["rid_of"][focus]].add(msg[1:msg.index("]")])
    return states, {k: sorted(v) for k, v in sorted(cats.items())}


def mutant(m):
    g = rdflib.Graph()
    for t in W["g0"]:
        g.add(t)
    for t in m["remove"]:
        g.remove(t)
    for t in m["add"]:
        g.add(t)
    states, cats = run(g)
    return {"id": m["id"], "op": m["op"], "states": states, "cats": cats}


# --- 3. Readings of the reports ------------------------------------------------------------------
def read_A(c):  # undecidable hard check reported as a violation
    if c & {"H", "U", "ND", "IL", "NR"}: return "rejected"
    if "O" in c: return "conditional"
    if "S" in c: return "accepted_with_reservations"
    return "accepted"


def read_B(c):  # undecidable hard check reported as a warning
    if c & {"H", "ND", "IL", "NR"}: return "rejected"
    if c & {"O", "U"}: return "conditional"
    if "S" in c: return "accepted_with_reservations"
    return "accepted"


def read_C(c):  # the same categories read with the contract's states and order
    for k, s in (("IL", "pending_review"), ("ND", "not_derived"), ("NR", "pending_review"), ("H", "rejected"),
                 ("U", "pending_review"), ("O", "conditional"), ("S", "accepted_with_reservations")):
        if k in c: return s
    return "accepted"


READINGS = (("A_unchecked_as_violation", read_A), ("B_unchecked_as_warning", read_B), ("C_contract_order", read_C))


def compare(rows):
    pairs = [(r["id"], rid, set(r["cats"].get(rid, [])), st) for r in rows for rid, st in r["states"].items()]
    out = {}
    for name, fn in READINGS:
        conf = Counter(); dis = Counter(); exact = fa = 0
        for _, _, c, st in pairs:
            b = fn(c); conf[(b, st)] += 1
            exact += b == st
            fa += b in ACC and st not in ACC
            if b != st:
                dis[(st, b)] += 1
        out[name] = {"agreement": exact, "agreement_share": round(exact / len(pairs), 4), "false_acceptances": fa,
                     "disagreements": {f"contract {k[0]} -> SHACL {k[1]}": v for k, v in sorted(dis.items())},
                     "confusion": {b: {s: conf[(b, s)] for s in STATES} for b in STATES
                                   if any(conf[(b, s)] for s in STATES)}}
    return len(pairs), out


def table(readings):
    short = {"accepted": "acc", "accepted_with_reservations": "res", "conditional": "cond",
             "pending_review": "rev", "rejected": "rej", "not_derived": "n/d"}
    lines = []
    for i, (name, _) in enumerate(READINGS):
        if i:
            lines.append("\\midrule")
        for j, (b, row) in enumerate(readings[name]["confusion"].items()):
            lines.append(f"{name[0] if j == 0 else ''} & {short[b]} & " + " & ".join(str(row[s]) for s in STATES) + " \\\\")
    return "\n".join(lines) + "\n"


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    n, ttl = build_shapes()
    SHAPES.write_text(ttl, encoding="utf-8")
    print(f"{n} constraints written to {SHAPES.relative_to(ROOT)}")
    init()
    base_states, base_cats = run(W["g0"])
    muts = E.generate_corpus(W["g0"])
    if limit:
        muts = muts[:limit]
    t0 = time.time(); rows = []
    with Pool(os.cpu_count() or 1, initializer=init) as pool:
        for i, r in enumerate(pool.imap(mutant, muts, chunksize=8)):
            rows.append(r)
            if (i + 1) % 100 == 0:
                print(f"{i + 1}/{len(muts)} mutants ({time.time() - t0:.0f}s)", flush=True)
    recorded = {(m, q): s for m, _, _, q, s, *_ in csv.reader(gzip.open(ROOT / "results" / "mutants.csv.gz", "rt"))
                if m != "mutant"}
    same = all(recorded[(r["id"], q)] == s for r in rows for q, s in r["states"].items())
    npairs, readings = compare(rows)
    report = {"constraints": n, "mutants": len(rows), "assessments": npairs,
              "contract_states_equal_recorded_corpus": same, "readings": readings,
              "base": {"states": base_states, "categories": base_cats}, "rows": rows}
    if not limit:
        OUT.write_text(json.dumps(report, indent=0), encoding="utf-8")
        TABLE.write_text(table(readings), encoding="utf-8")
    for name, r in readings.items():
        print(f"{name}: {r['agreement']} of {npairs} ({100 * r['agreement_share']:.1f}%), "
              f"false acceptances {r['false_acceptances']}, disagreements {r['disagreements']}")
    print("contract states equal to the recorded corpus:", same)
    return 0 if same and all(r["false_acceptances"] == 0 for r in readings.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
