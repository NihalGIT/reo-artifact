# Changelog

## REO v1.0.0 — release presented and evaluated in the article

### Changes since the package submitted with the first version of the article (10.5281/zenodo.24207539, withdrawn)

- Name: the article now calls the contract the *acceptance contract*. The descriptions and comments of the package
  (README, `.zenodo.json`, module docstrings, the view criteria) use this name. REO terms keep the name of the
  derivation process (`reo-derivation.ttl`, `reo:DerivationRecord`, the state *not derived*). The ontology and shape
  modules are unchanged (REO v1.0.0), and so are the policy rules and the decisions; the definitions in the
  ontology keep their v1.0.0 wording, which calls the contract the derivation contract. The frozen material of the language-model studies (`evaluation/llm-evaluation/spec/`, `e2/`, `tasks/`,
  `prompts.json`, `raw/`) is unchanged and keeps the wording that the agents saw.
- New experiment: `scripts/shacl_sparql_comparison.py` encodes obligations O1–O9 as 17 SHACL-SPARQL constraints
  (`generated/reo-obligations-shacl.ttl`), runs them on the base example and the 779 mutants, and compares three
  readings of the reports with the contract decisions (`results/shacl_sparql_comparison.json`,
  `generated/tab_shacl_sparql_confusion.tex`; article Section VIII-D4, Table S12 part b). It is step 18 of
  `scripts/run_all.py`, which now has 26 steps; `--skip-corpus` skips it and reuses the recorded results.
- Study E3: `score_e3.py` also reports Cohen's κ on the first-class distinction used by criterion C1
  (`first_class_kappa`), which the article cites.
- Supplementary material: rebuilt for the revised article (section numbers, Table S11 notation, Table S12 part b,
  Table S8).
- The pipeline was run again after these changes (`results/run_all.log`). Compared with the previous run by
  `scripts/compare_results.py`, every earlier result is unchanged; the differences are the new outputs above and the
  added `first_class_kappa` field and macros.

- Ontology: core module (`reo-core.ttl`, 500 triples; 27 classes; seven views, auxiliary classes, OWL axioms,
  validator binding, identity links) and derivation module (`reo-derivation.ttl`, 253 triples; requirements,
  decision states, PROV-O-aligned decision records); version IRIs
  `http://re-environment-onto.org/ontology/release/1.0.0` and
  `http://re-environment-onto.org/ontology/derivation/release/1.0.0`.
- SHACL: `reo-shapes.ttl` and `reo-derivation-shapes.ttl` (495 triples; 14 node shapes, 62 property shapes,
  9 SPARQL-based constraints).
- Contract: reference checker `reo_checker.py` and SPARQL implementation `scripts/sparql_oracle.py`, policy
  `ecre-policy-1.0.0` (obligations O1–O9, six decision states, read-set traces, PROV-O records, trace-based
  reassessment with the vocabulary rule, the premise-removal rule, and one-step identity migration).
- Evaluation: `scripts/run_all.py` (25 steps at release; 26 since the package revision) regenerates every result reported in the article; see
  `EXPERIMENTS.md`.
- Package documentation (2026-11-09): the submission package contains only the material needed to reproduce the
  evaluation of REO v1.0.0; earlier development states are kept in the authors' research archive, not in this
  package, and the evaluation scripts no longer run them. Apart from the descriptive comment of the core ontology,
  no code of the contract, vocabulary term, shape, data, or reported result changed.
