# Case study — sensitivity analysis

Part A analyses our metrics (Action, Workflow and Structural Similarity). Part B analyses the Fauzan et al. (2018)
metric on the same corrected workflows. Part C compares the two. Fauzan numbers come from
`case_study/run_fauzan_case_study.py` (`fauzan_metrics.csv`, `fauzan_details.json`, `fauzan_report.md`).

# Part A — Our metrics

All numbers come from `eval.metrics.evaluate_sysml_similarity` with its defaults
(MiniLM `all-MiniLM-L6-v2`, threshold 0.8, continuous scoring, `direct_boundaries=True`,
`semantic_flow_weights=False`). Nothing in `eval/` was modified. Full per-case matrices, Hungarian pairs,
matched edges and component P/R/F1 are in `diagnostic_report.md`, `details.json` and `metrics.csv`.

## Syntax corrections (Step 1)

Ten of the 11 workflows are rejected by the SysML kernel as given (case 2 is accepted).
Cause: the inline forms `first X then decide D;` and `first X then join J;` are not valid in this grammar
(the project parser also silently drops those edges). Minimum correction, applied mechanically:

- `first S then decide D;` -> `decide D; first S then D; first D;`
- `first S then join J;`   -> `join J; first S then J;`

Action names, control-flow relationships and the intended variation are unchanged. All 11 corrected files
pass the kernel, and each parsed graph equals the independently encoded intended graph.
As-given and corrected validity are both reported in the CSV; no score was zeroed.

## Results

| Case | Modification | ActionSim | WorkflowSim | StructuralSim |
|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 |
| 1 | Same workflow, different wording | 0.7687 | 0.9953 | 1.0000 |
| 2 | Completely unrelated workflow | 0.0923 | 0.0000 | 0.4444 |
| 3 | Extra action at beginning | 0.9231 | 0.8333 | 0.9310 |
| 4 | Extra action at end | 0.9231 | 0.9167 | 0.9020 |
| 5 | Missing validity decision | 1.0000 | 0.6389 | 0.7504 |
| 6 | Parallel activities sequentialized | 1.0000 | 0.5379 | 0.6571 |
| 7 | Missing action | 0.9091 | 0.9167 | 0.8613 |
| 8 | Extra decision | 1.0000 | 0.8278 | 0.8328 |
| 9 | Extra fork/join | 1.0000 | 0.6746 | 0.7222 |
| 10 | Reversed execution order | 1.0000 | 0.3333 | 0.7652 |

## Per-case analysis

**Case 1 (paraphrase).** Action F1 0.7687: Hungarian pairs the six renamed actions correctly, but MiniLM gives
0.70-0.81 for them (e.g. receive/collect 0.698, reject/decline 0.722). With `continuous` scoring the
similarity itself is the credit, so synonyms are capped below 1. Workflow 0.9953: every flow component is 1.0 except
decision (0.9717), whose branch targets contribute their similarity (0.72). Structural 1.0 as intended.
Consistent. Note the asymmetry: actions are scored continuously, flows (with default `semantic_flow_weights=False`)
only through the mapping.

**Case 2 (unrelated).** Action 0.0923 (best pairs 0.06-0.20). Workflow 0.0 (nothing maps). Structural 0.4444 is
nonzero: node F1 0.7778 (type counts + profiles of a pure chain match: start, done, and the first
chain action have identical profiles) and the one `x -> done` / `start -> x` boundary edge pairs. Expected, but it
shows structural similarity has a floor for any linear process.

**Case 3 (extra start action).** Action 0.9231 (P 6/7, R 1). Start F1 = 0 because start->recordSession points to an
unmapped action, while the reference start->receiveRequest is unmatched. Action-to-action F1 = 1.0 because the edge
recordSession->receiveRequest is dropped by the projection. Workflow 0.8333. Penalty is concentrated in start flow.

**Case 4 (extra end action).** Mirror of case 3: end F1 0.5 (saveDocuments is unmapped, so the notifyCustomer end is
lost), action-to-action 1.0 (notifyCustomer->saveDocuments dropped). Workflow 0.9167. Structural 0.9020, slightly lower
than case 3 mainly through local-topology.

**Case 5 (decision removed).** Action 1.0 (action sets are identical). Decision F1 0.0 (nothing to match),
fork 0.5, end 0.6667, action->action 0.6667. The behavioural change (rejection became unconditional, so the
success path now passes through `rejectRequest`) is detected through the missing decision and altered edges.
Note the end flow also loses `rejectRequest` as an end. Structural 0.7504, node F1 0.9524 (one node fewer), edge 0.7273.

**Case 6 (parallel -> sequential).** Action 1.0. Fork F1 = join F1 = 0.0, decision 0.5 (its successor is now
processPayment instead of the fork), action->action 0.7273. Both metrics detect it (Workflow 0.5379, Structural 0.6571),
and it is penalized more than any single-element insertion/removal. Consistent.

**Case 7 (missing action).** Action 0.9091 (P 1.0, R 5/6). Workflow 0.9167: only end F1 0.5 changes (the
join->done end is not the reference's notifyCustomer end). Action->action is 1.0, since the edges to/from the missing
action are dropped, and decision, fork and join all stay 1.0 even though the join now ends the workflow.
The missing activity is therefore mainly penalized by Action Similarity; the flow part under-penalizes it.

**Case 8 (extra decision).** Action 1.0. Decision P 0.5 / R 1.0 (F1 0.6667) as the second decision is unmatched, join 0.5
(its successor is a decision, not notifyCustomer), end 0.8 (the extra decision appears as an end through its `else done`
branch). Structural 0.8328. Detected, moderately penalized, and consistent.

**Case 9 (extra fork/join).** Action 1.0. Start F1 0 (start now goes to a fork), fork and join P 0.5 / R 1.0, action->action
0.7143. Workflow 0.6746, structural 0.7222. The extra concurrency is detected through precision loss; the
changed receive/validate ordering is detected through start and action-flow loss.

**Case 10 (reversed order).** Action 1.0 by construction. Workflow 0.3333: start 0, action->action 0, end/decision/fork/join
0.5 each. Structural 0.7652 stays high because node F1 = 1.0 (same node multiset) and edge F1 = 0.75: the
control-node-to-action edges (fork->payment/shipment, payment->join, etc.) are identical, and only local-topology
(0.5455) drops. Workflow Similarity is the more order-sensitive of the two, as designed.

## Limitations (metric properties, not bugs)

1. **Structural similarity ignores meaning.** Case 2 scores 0.4444; case 10, a meaningless process, scores 0.7652
   and node F1 1.0. Nodes are matched within a type by profile, so a reference node can pair with a different action
   (case 10: receiveRequest <-> notifyCustomer). This is the documented design, but it means node F1 reflects only the
   multiset of node types and profiles.
2. **Action Similarity is order-blind** (cases 5, 6, 8, 9, 10 all 1.0). Intended, but it must be read together with the flow metrics.
3. **Projection hides unmatched intermediates.** Cases 3, 4 and 7 keep action->action F1 at 1.0 although an action
   was inserted or removed. The cost appears only in start/end flow and in Action Similarity.
4. **End-flow sensitivity is high.** A single added/removed final action costs 0.5 in end F1, which dominates
   cases 4 and 7 (about 0.083 of Workflow Similarity each).
5. **Averaging of six equal components.** Components that are empty in both workflows are skipped, so a case with
   no forks can score by fewer components; one-sided empties score 0 (case 5/6 decision, fork, join).
6. **Semantic ceiling.** Paraphrases score about 0.70-0.81 under MiniLM, so a perfect paraphrase cannot reach 1.0 in Action
   Similarity (case 1), while the flow metrics are almost unaffected. Verbs such as receive/validate/reject have a mutual
   similarity of 0.55-0.63, which is high enough to cause confusions if actions were not exact matches.
7. **Decision/join semantics are shallow.** Case 8's extra decision after the join changes the join's successor to a
   decision, which shows up as join F1 0.5 rather than as a decision-structure difference.

## Implementation bugs

None found in the existing metrics during this case study. All behaviours above follow the documented algorithm.
The only defect encountered is in the inputs: the `then decide` / `then join` inline forms are not valid for this kernel
(see Step 1), and they would be silently dropped by the parser if left uncorrected.

# Part B — Fauzan et al. (2018) metric

Implementation: `eval/different_approach_metrics.py`, unchanged. Same corrected workflows, MiniLM, paper weights
w_prop = w_fl = 0.5. ActivitySim = 0.5 · PropertySim (action names, best-match) + 0.5 · FlowSim. FlowSim is a
weighted mean of six category similarities (init, fin, des, frk, join, aa). Weights are proportional to the element
counts and only categories present in both diagrams count. Matching is best-match, not one-to-one.

| Case | Modification | ActivitySim | PropertySim | FlowSim |
|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 |
| 1 | Same workflow, different wording | 0.8068 | 0.7687 | 0.8448 |
| 2 | Completely unrelated workflow | 0.1040 | 0.1482 | 0.0598 |
| 3 | Extra action at beginning | 0.8810 | 0.8841 | 0.8778 |
| 4 | Extra action at end | 0.8664 | 0.8712 | 0.8616 |
| 5 | Missing validity decision | 0.8998 | 1.0000 | 0.7996 |
| 6 | Parallel activities sequentialized | 0.9124 | 1.0000 | 0.8248 |
| 7 | Missing action | 0.8769 | 0.8958 | 0.8580 |
| 8 | Extra decision | 0.9149 | 1.0000 | 0.8297 |
| 9 | Extra fork/join | 0.8679 | 1.0000 | 0.7359 |
| 10 | Reversed execution order | 0.8275 | 1.0000 | 0.6550 |

Category similarities (`-` = category absent from one diagram, so it is excluded with no penalty):

| Case | init | fin | des | frk | join | aa |
|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 0.6977 | 0.7509 | 0.9203 | 0.9317 | 0.8952 | 0.7544 |
| 2 | 0.0000 | 0.1203 | - | - | - | 0.0474 |
| 3 | 0.1888 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.6856 |
| 4 | 1.0000 | 0.5608 | 1.0000 | 1.0000 | 1.0000 | 0.6166 |
| 5 | 1.0000 | 0.5800 | - | 0.6667 | 1.0000 | 0.7955 |
| 6 | 1.0000 | 1.0000 | 0.9167 | - | - | 0.4700 |
| 7 | 1.0000 | 0.5400 | 1.0000 | 1.0000 | 0.7500 | 1.0000 |
| 8 | 1.0000 | 0.6667 | 0.7917 | 1.0000 | 0.7500 | 1.0000 |
| 9 | 0.0000 | 1.0000 | 0.7500 | 0.7450 | 0.7866 | - |
| 10 | 0.3746 | 0.5400 | 0.8050 | 0.6667 | 0.7991 | 0.5535 |

## Per-case analysis (Fauzan metric)

**Case 1.** PropertySim 0.7687, identical to our Action F1, since both use the same name similarity. Unlike our Workflow
Similarity (0.9953), flow similarity also uses name similarity inside every flow, so it drops to 0.8448 (init 0.6977 =
receive/collect). A correct paraphrase is penalized twice. Consistent with a purely text-driven metric, but it
conflates wording with structure.

**Case 2.** 0.1040 overall, flow 0.0598. Correctly low. Decision, fork and join are absent from the generated diagram, so
they are dropped, and the remaining three categories (init, fin, aa) carry the whole score.

**Case 3 / Case 4.** 0.8810 / 0.8664. The extra action is caught at its boundary (init 0.1888 in case 3, fin 0.5608 in
case 4) and the action-to-action category drops to 0.69 / 0.62. PropertySim loses the same 1/7 as ours (the extra action's
best match counts as 0.19 instead of 0). Behaves like ours, in softer form.

**Case 5 (no decision).** 0.8998. PropertySim stays 1.0. The decision category is absent from the generated diagram, so it
gets no weight and no penalty. The loss comes only from other categories (fin 0.58, frk 0.6667). Ours explicitly scored
decision F1 = 0. The removal of the decision is therefore not penalized by this metric itself.

**Case 6 (sequential).** 0.9124, almost the highest score of all modified cases. The fork and join categories are absent from the
generated diagram and are dropped. The remaining categories are still scored (init and fin 1.0, des 0.9167), and only aa (0.47)
signals the change. Parallelism being replaced by a sequence costs almost nothing, which is the clearest failure mode.

**Case 7 (missing action).** 0.8769. PropertySim 0.8958, because notifyCustomer's best match is receiveRequest
(0.3746), so the missing action is given partial credit. Fin 0.54 and join 0.75 show the change at the end. Comparable to ours.

**Case 8 (extra decision).** 0.9149. PropertySim 1.0, des 0.7917, join 0.75, fin 0.6667. The extra decision is penalized less than an extra action (case 4: 0.8664). Ours: 0.8278.

**Case 9 (extra fork/join).** 0.8679. frk 0.745, join 0.7866, des 0.75. The aa category disappears from the generated
diagram (all action-to-action edges now go through fork/join) and is dropped. Init 0.0 (start now goes to a fork). Detected
moderately.

**Case 10 (reversed).** 0.8275. PropertySim 1.0 and FlowSim 0.655. Direction is handled inside each flow, but partial
credit remains: init 0.3746 and aa 0.5535 are just the name similarity of the swapped actions (receive vs notify, receive
vs validate), so the reversed flow keeps half credit. Ours gives start 0 and aa 0.

## Limitations of the Fauzan metric (design, not bugs)

1. **Missing categories are not penalized** (cases 2, 5, 6, 9). Removing a decision, or parallelism entirely, can leave the
   score nearly unchanged. Case 6 scores 0.9124 and case 5 scores 0.8998.
2. **Best-match gives credit to unmatched elements** (case 7: missing action receives 0.3746) and can reuse one
   element many times.
3. **Order sensitivity is weak.** Case 10, a meaningless reversed process, scores 0.8275, higher than the correct paraphrase
   in case 1 (0.8068).
4. **Weights change with each pair** (counts of the categories present in both diagrams), so scores of different
   cases are not computed on the same scale.
5. **Control nodes are compared by type only**, so a fork in the wrong place is indistinguishable from the right one
   except through the neighbouring action names.
6. **Wording leaks into flow scores** (case 1), unlike our Workflow Similarity.

No implementation bugs found; the behaviour follows the paper's formulas as implemented.

# Part C — Side by side

| Case | Action F1 (ours) | PropertySim (Fauzan) | WorkflowSim (ours) | FlowSim (Fauzan) | StructuralSim (ours) | ActivitySim (Fauzan) |
|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 0.7687 | 0.7687 | 0.9953 | 0.8448 | 1.0000 | 0.8068 |
| 2 | 0.0923 | 0.1482 | 0.0000 | 0.0598 | 0.4444 | 0.1040 |
| 3 | 0.9231 | 0.8841 | 0.8333 | 0.8778 | 0.9310 | 0.8810 |
| 4 | 0.9231 | 0.8712 | 0.9167 | 0.8616 | 0.9020 | 0.8664 |
| 5 | 1.0000 | 1.0000 | 0.6389 | 0.7996 | 0.7504 | 0.8998 |
| 6 | 1.0000 | 1.0000 | 0.5379 | 0.8248 | 0.6571 | 0.9124 |
| 7 | 0.9091 | 0.8958 | 0.9167 | 0.8580 | 0.8613 | 0.8769 |
| 8 | 1.0000 | 1.0000 | 0.8278 | 0.8297 | 0.8328 | 0.9149 |
| 9 | 1.0000 | 1.0000 | 0.6746 | 0.7359 | 0.7222 | 0.8679 |
| 10 | 1.0000 | 1.0000 | 0.3333 | 0.6550 | 0.7652 | 0.8275 |

- **Dynamic range.** Ours spans 0.33–0.92 for Workflow Similarity on the modified cases 3–10; Fauzan's FlowSim spans 0.66–0.88
  and its ActivitySim 0.83–0.91, so the modified cases are hard to distinguish from one another.
- **Most severe structural cases.** Ours ranks 10 < 6 < 5 < 9 < 8 (Workflow Similarity). Fauzan's ActivitySim ranks 10 < 9 < 5 < 6 < 8 and
  ranks case 6 above cases 3, 4 and 7, where only a single action changes.
- **Paraphrase.** Ours separates wording from structure (Workflow 0.9953, Structural 1.0000). Fauzan merges the two and gives a correct
  paraphrase a lower ActivitySim than a reversed process.
- **Missing structure.** Ours scores a one-sided empty component as 0 (decision in case 5, fork/join in case 6). Fauzan drops it.
- **Unrelated process.** Both give low action and flow scores. Our Structural Similarity (0.4444) is the only one that
  rewards shared graph shape.
- **Direction.** Ours gives 0 for reversed start and action-to-action flow; Fauzan gives about 0.55 because the swapped
  verbs are semantically close. Fauzan does use direction inside a flow, but only in the form of name similarity.

# Part D — New metric: nine-component Workflow Similarity

<!-- PART D TABLES START -->
## Results (cases 0–10)

Action Similarity and Structural Similarity are the existing metrics, unchanged. Workflow Similarity (new) is the mean of the defined components of `eval/new_metrics.py`; "n/a" means the component is empty in both workflows and is excluded.

| Case | Modification | Action Similarity | Workflow Similarity (new, 9 components) | Workflow Similarity (previous, 6 components) | Structural Similarity |
|---|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 1 | Same workflow, different wording | 0.7687 | 0.9074 | 0.9953 | 1.0000 |
| 2 | Completely unrelated workflow | 0.0923 | 0.0000 | 0.0000 | 0.4444 |
| 3 | Extra action at beginning | 0.9231 | 0.8519 | 0.8333 | 0.9310 |
| 4 | Extra action at end | 0.9231 | 0.9074 | 0.9167 | 0.9020 |
| 5 | Missing validity decision | 1.0000 | 0.5794 | 0.6389 | 0.7504 |
| 6 | Parallel activities sequentialized | 1.0000 | 0.4144 | 0.5379 | 0.6571 |
| 7 | Missing action | 0.9091 | 0.9101 | 0.9167 | 0.8613 |
| 8 | Extra decision | 1.0000 | 0.8019 | 0.8278 | 0.8328 |
| 9 | Extra fork/join | 1.0000 | 0.5728 | 0.6746 | 0.7222 |
| 10 | Reversed execution order | 1.0000 | 0.3289 | 0.3333 | 0.7652 |

### Workflow Similarity components (new)

| Case | Start | End | Decision | Fork | Join | a→a | a→o | o→a | o→o |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 1.0000 | 1.0000 | 0.9717 | 1.0000 | 1.0000 | 0.7544 | 0.8049 | 0.8164 | 0.8191 |
| 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 3 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.6667 | 1.0000 | 1.0000 | 1.0000 |
| 4 | 1.0000 | 0.5000 | 1.0000 | 1.0000 | 1.0000 | 0.6667 | 1.0000 | 1.0000 | 1.0000 |
| 5 | 1.0000 | 0.6667 | 0.0000 | 0.5000 | 1.0000 | 0.6667 | 0.6667 | 0.7143 | 0.0000 |
| 6 | 1.0000 | 1.0000 | 0.5000 | 0.0000 | 0.0000 | 0.5000 | 0.4375 | 0.2917 | 0.0000 |
| 7 | 1.0000 | 0.5000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.8333 | 0.8571 | 1.0000 |
| 8 | 1.0000 | 0.8000 | 0.6667 | 1.0000 | 0.5000 | 1.0000 | 0.8333 | 0.7500 | 0.6667 |
| 9 | 0.0000 | 1.0000 | 1.0000 | 0.6667 | 0.6667 | 0.0000 | 0.5714 | 0.7500 | 0.5000 |
| 10 | 0.0000 | 0.5000 | 0.5000 | 0.5000 | 0.5000 | 0.0000 | 0.4286 | 0.5312 | 0.0000 |

### All 20 cases

Cases 1–10 are scored against the study-1 reference and cases 11–20 against the study-2 reference.

| Case | Modification | Action Similarity | Workflow Similarity (new, 9 components) | Workflow Similarity (previous, 6 components) | Structural Similarity |
|---|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 1 | Same workflow, different wording | 0.7687 | 0.9074 | 0.9953 | 1.0000 |
| 2 | Completely unrelated workflow | 0.0923 | 0.0000 | 0.0000 | 0.4444 |
| 3 | Extra action at beginning | 0.9231 | 0.8519 | 0.8333 | 0.9310 |
| 4 | Extra action at end | 0.9231 | 0.9074 | 0.9167 | 0.9020 |
| 5 | Missing validity decision | 1.0000 | 0.5794 | 0.6389 | 0.7504 |
| 6 | Parallel activities sequentialized | 1.0000 | 0.4144 | 0.5379 | 0.6571 |
| 7 | Missing action | 0.9091 | 0.9101 | 0.9167 | 0.8613 |
| 8 | Extra decision | 1.0000 | 0.8019 | 0.8278 | 0.8328 |
| 9 | Extra fork/join | 1.0000 | 0.5728 | 0.6746 | 0.7222 |
| 10 | Reversed execution order | 1.0000 | 0.3289 | 0.3333 | 0.7652 |
| 11 | Same structure, different semantics | 0.1324 | 0.3860 | 0.5000 | 1.0000 |
| 12 | Inverted decision branches | 1.0000 | 0.7500 | 0.8333 | 1.0000 |
| 13 | Opposite action semantics (cancelPayment) | 0.9324 | 0.9732 | 1.0000 | 1.0000 |
| 14 | Extra intermediate action | 0.9231 | 0.8889 | 1.0000 | 0.9310 |
| 15 | Incorrect execution dependencies | 1.0000 | 0.7060 | 0.7222 | 1.0000 |
| 16 | Notification inside parallel branch | 1.0000 | 0.7573 | 0.7765 | 0.7955 |
| 17 | Incorrect synchronization | 1.0000 | 0.9310 | 0.9237 | 0.8813 |
| 18 | Duplicated payment activity | 0.9231 | 0.9178 | 1.0000 | 0.9020 |
| 19 | Related but incorrect action (verifyPayment) | 0.9517 | 0.9809 | 1.0000 | 1.0000 |
| 20 | Redundant decision | 1.0000 | 0.8148 | 0.8611 | 0.8730 |

### All 20 cases — components

| Case | Start | End | Decision | Fork | Join | a→a | a→o | o→a | o→o |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 1.0000 | 1.0000 | 0.9717 | 1.0000 | 1.0000 | 0.7544 | 0.8049 | 0.8164 | 0.8191 |
| 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 3 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.6667 | 1.0000 | 1.0000 | 1.0000 |
| 4 | 1.0000 | 0.5000 | 1.0000 | 1.0000 | 1.0000 | 0.6667 | 1.0000 | 1.0000 | 1.0000 |
| 5 | 1.0000 | 0.6667 | 0.0000 | 0.5000 | 1.0000 | 0.6667 | 0.6667 | 0.7143 | 0.0000 |
| 6 | 1.0000 | 1.0000 | 0.5000 | 0.0000 | 0.0000 | 0.5000 | 0.4375 | 0.2917 | 0.0000 |
| 7 | 1.0000 | 0.5000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.8333 | 0.8571 | 1.0000 |
| 8 | 1.0000 | 0.8000 | 0.6667 | 1.0000 | 0.5000 | 1.0000 | 0.8333 | 0.7500 | 0.6667 |
| 9 | 0.0000 | 1.0000 | 1.0000 | 0.6667 | 0.6667 | 0.0000 | 0.5714 | 0.7500 | 0.5000 |
| 10 | 0.0000 | 0.5000 | 0.5000 | 0.5000 | 0.5000 | 0.0000 | 0.4286 | 0.5312 | 0.0000 |
| 11 | 0.0000 | 1.0000 | 1.0000 | 0.5000 | 0.5000 | 0.0000 | 0.0000 | 0.0818 | 0.3922 |
| 12 | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.7500 | 0.0000 |
| 13 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.8985 | 0.9112 | 0.9493 |
| 14 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 |
| 15 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.6667 | 0.9375 | 0.7500 |
| 16 | 1.0000 | 0.5000 | 1.0000 | 1.0000 | 0.2500 | 0.6667 | 0.5417 | 0.8571 | 1.0000 |
| 17 | 1.0000 | 0.8000 | 1.0000 | 1.0000 | 0.8333 | 1.0000 | 0.7667 | 0.9792 | 1.0000 |
| 18 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.6667 | 0.6250 | 0.9688 | 1.0000 |
| 19 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9276 | 0.9367 | 0.9638 |
| 20 | 1.0000 | 1.0000 | 0.6667 | 1.0000 | 0.5000 | 1.0000 | 0.8333 | 0.6667 | 0.6667 |

<!-- PART D TABLES END -->
