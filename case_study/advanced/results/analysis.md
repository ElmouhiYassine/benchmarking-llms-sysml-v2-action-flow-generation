# Advanced case study (cases 11–20) — sensitivity analysis

Part A analyses our metrics (Action, Workflow, Structural Similarity), Part B the Fauzan et al. (2018) metric on the same
workflows, Part C compares them. All numbers are produced by `case_study/advanced/run_advanced_case_study.py`
(`results/metrics.csv`, `details.json`, `diagnostic_report.md`, `fauzan_metrics.csv`, `fauzan_details.json`,
`fauzan_report.md`). `eval.metrics.evaluate_sysml_similarity` ran with its defaults (MiniLM `all-MiniLM-L6-v2`,
threshold 0.8, continuous scoring, `semantic_flow_weights=False`); `eval/` was not modified; the reference file is not changed.

## Step 1 — Parsing and syntax corrections

- All 11 files (reference + 10 cases) are **rejected by the SysML kernel as given** and accepted after correction.
  The cause is the same as in the first case study: the inline forms `first X then decide D;` and `first X then join J;`.
  (The kernel accepts the new plain `action x;` declarations and `attribute isValid : Boolean;` without MOSAICO types.)
- Minimum mechanical correction (same rule as before, applied to every line that matches it):
  - `first S then decide D;` → `decide D; first S then D; first D;`
  - `first S then join J;` → `join J; first S then J;`
- 11 files corrected. Action names, edges, branch targets/conditions and the intended modification are untouched.
  Every rewritten line is listed per case in `diagnostic_report.md`.
- Every parsed graph — edges, decisions, forks, joins and `if`/`else` branch targets — equals an independently encoded
  intended graph (no graph problems). Without the correction the parser silently drops the decision and join edges.
- Case 12 note: its **edge set is identical to the reference**; only the `if`/`else` labels of the two branches swap.
- Case 20 note: both branches of `notificationDecision` target `notifyCustomer`, so the decision contributes one distinct edge
  (`notificationDecision→notifyCustomer`) but two branches.

# Part A — Our metrics

| Case | Modification | ActionSim | WorkflowSim | StructuralSim |
|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 |
| 11 | Same structure, different semantics | 0.1324 | 0.5000 | 1.0000 |
| 12 | Inverted decision branches | 1.0000 | 0.8333 | 1.0000 |
| 13 | Opposite action semantics (cancelPayment) | 0.9324 | 1.0000 | 1.0000 |
| 14 | Extra intermediate action | 0.9231 | 1.0000 | 0.9310 |
| 15 | Incorrect execution dependencies | 1.0000 | 0.7222 | 1.0000 |
| 16 | Notification inside parallel branch | 1.0000 | 0.7765 | 0.7955 |
| 17 | Incorrect synchronization | 1.0000 | 0.9237 | 0.8813 |
| 18 | Duplicated payment activity | 0.9231 | 1.0000 | 0.9020 |
| 19 | Related but incorrect action (verifyPayment) | 0.9517 | 1.0000 | 1.0000 |
| 20 | Redundant decision | 1.0000 | 0.8611 | 0.8730 |

Components:

| Case | Action P | Action R | Matched sum | Start | End | Act→Act | Decision | Fork | Join | Node F1 | Edge F1 | Local F1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 11 | 0.1324 | 0.1324 | 0.7945 | 0.0000 | 1.0000 | 0.0000 | 1.0000 | 0.5000 | 0.5000 | 1.0000 | 1.0000 | 1.0000 |
| 12 | 1.0000 | 1.0000 | 6.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 13 | 0.9324 | 0.9324 | 5.5941 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 14 | 0.8571 | 1.0000 | 6.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9565 | 0.8800 | 0.9565 |
| 15 | 1.0000 | 1.0000 | 6.0000 | 0.0000 | 1.0000 | 0.3333 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 16 | 1.0000 | 1.0000 | 6.0000 | 1.0000 | 0.5000 | 0.9091 | 1.0000 | 1.0000 | 0.2500 | 1.0000 | 0.7500 | 0.6364 |
| 17 | 1.0000 | 1.0000 | 6.0000 | 1.0000 | 0.8000 | 0.9091 | 1.0000 | 1.0000 | 0.8333 | 1.0000 | 0.9167 | 0.7273 |
| 18 | 0.8571 | 1.0000 | 6.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9565 | 0.8800 | 0.8696 |
| 19 | 0.9517 | 0.9517 | 5.7104 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 20 | 1.0000 | 1.0000 | 6.0000 | 1.0000 | 1.0000 | 1.0000 | 0.6667 | 1.0000 | 0.5000 | 0.9565 | 0.8800 | 0.7826 |

Hungarian pairs (full 6×N matrices are in `diagnostic_report.md`): cases 12, 14–18 and 20 pair every reference action with the
identical action (1.0). Case 13: processPayment↔cancelPayment = 0.594. Case 19: processPayment↔verifyPayment = 0.710. Case 11:
receiveRequest↔chopVegetables 0.026, validateRequest↔boilWater 0.083, rejectRequest↔discardProduce 0.137,
processPayment↔inspectProduce 0.141, arrangeShipment↔gatherIngredients 0.252, notifyCustomer↔serveDinner 0.155.

## Per-case analysis (our metrics)

**Case 11 — same structure, different semantics.** Action F1 0.1324 is correct (pairs are 0.03–0.25). Structural 1.0000 is the
expected behaviour of a meaning-independent metric. **Workflow 0.5000 is the surprising part.** In the default continuous mode
the 0.8 threshold only labels pairs; *every* Hungarian pair becomes a correspondence, however low its similarity
(`eval/matching.py`, `compare_semantic_similarity_matrix`), and with `semantic_flow_weights=False` the similarity weight is
then dropped. The flows are projected through this meaningless mapping, e.g. receiveRequest↔chopVegetables.
Because the pairing was chosen by text alone and is therefore partly random, decision (1.0), end (1.0) and half of the
fork/join score hold by coincidence of the mapping, while start and action→action (0.0) do not. Two workflows with no
shared meaning get 0.5000, versus 0.0000 for the unrelated cooking workflow of the first case study, which had a different topology.

**Case 12 — inverted decision branches.** Detected only by the decision component (F1 0.0); Workflow 0.8333. Action 1.0, and
Structural **1.0** because the edge set is identical and the structural graph has no branch labels. The inverted business
logic (valid requests are rejected) is invisible to structural similarity and costs one sixth of Workflow Similarity.

**Case 13 — opposite semantics (cancelPayment).** Action 0.9324 (MiniLM similarity 0.594 between process/cancel payment),
Workflow 1.0 and Structural 1.0. The opposite activity is penalized only through its similarity score, once (about 0.07 of
Action Similarity), and not at all in the flows, since the mapping is kept without weight.

**Case 14 — extra intermediate action.** Action 0.9231 (P 6/7). **Workflow 1.0000:** the unmatched `saveDocuments` is bridged by
the projection, so the projected edge receiveRequest→validateRequest equals the reference. Structural 0.9310 is the only
flow-side signal (node F1 0.9565, edge F1 0.88, local 0.9565). An inserted activity on the main path is invisible to Workflow Similarity.

**Case 15 — incorrect dependencies (receive/validate swapped).** Action 1.0, **Structural 1.0000**: the swapped actions have
identical graph profiles, and the matcher pairs receiveRequest↔validateRequest (profile 1.0). Workflow 0.7222 is the only
detector: start 0 and action→action 0.3333 (end, decision, fork and join stay 1.0). Order errors between two actions of the same
node type are therefore detected by only one of the three metrics.

**Case 16 — notification inside a parallel branch.** Action 1.0. Workflow 0.7765 (end 0.5 because `parallelJoin` is now an end,
join 0.25, action→action 0.9091). Structural 0.7955 (edge 0.75, local 0.6364). Both flow-type metrics see it, with a
moderate penalty. The notification now occurs before synchronization and does not wait for the shipment, which is a behavioural
break, but the score is higher than the one for case 15's swap of two adjacent actions.

**Case 17 — incorrect synchronization.** Action 1.0. Workflow 0.9237 (end 0.8, join 0.8333, action→action 0.9091); Structural
0.8813. A join that no longer synchronizes one branch (it has one input, and the other branch ends the workflow) costs
less than a wrongly ordered pair of actions (case 15) and is the highest-scoring behavioural error of the set.

**Case 18 — duplicated payment.** Action 0.9231 (P 6/7). **Workflow 1.0000:** reprocessPayment is unmatched and bridged
by the projection. Structural 0.9020. Same mechanism as case 14, and the extra activity is seen only by Action and Structural.

**Case 19 — related but incorrect action (verifyPayment).** Action 0.9517 (similarity 0.710), Workflow 1.0, Structural 1.0.
A semantically wrong substitution is penalized by about 0.05, less than the opposite-meaning case 13 (0.0676), but the
difference is small and both are visible only through Action Similarity. The metric cannot tell "related" from "opposite"
by more than 0.12 in similarity.

**Case 20 — redundant decision.** Action 1.0. Workflow 0.8611 (decision 0.6667 as the extra decision is unmatched, join
0.5 because its successor is now a decision). Structural 0.8730. The decision is penalized although both branches
lead to the same activity, so its presence changes nothing about behaviour. The metric does not recognize redundancy.

## Limitations of our metrics (design, not bugs)

1. **Low-similarity pairs are used as correspondences** (case 11). The threshold does not filter in continuous mode, so
   Workflow Similarity can be non-zero (0.5) for workflows with no shared meaning. This is documented in the code, but it
   inflates flow scores for poor generations and is worth reporting in the paper.
2. **Projection hides unmatched intermediates** (cases 14, 18). Workflow Similarity stays at 1.0 when a single action is
   inserted or duplicated along a path.
3. **Structural similarity is blind to labels and to swapping nodes with identical profiles** (cases 12, 15), and to meaning
   (cases 11, 13, 19), all at 1.0.
4. **Action Similarity does not see structure** (cases 12, 15, 16, 17, 20 at 1.0).
5. **Only one component detects most behavioural errors** (case 12: decision only; case 15: workflow only).
6. **Semantic precision:** "cancel" vs "process" payment scores 0.594 and "verify" vs "process" 0.710 under MiniLM, so semantic opposites are
   only mildly penalized.

## Implementation bugs

None found. All numbers follow from the documented algorithms. The only defect is in the inputs (inline `then decide` and
`then join` forms, corrected as above).

# Part B — Fauzan et al. (2018)

`eval/different_approach_metrics.py` unchanged (MiniLM, w_prop = w_fl = 0.5).

| Case | Modification | ActivitySim | PropertySim | FlowSim |
|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 |
| 11 | Same structure, different semantics | 0.3097 | 0.1714 | 0.4479 |
| 12 | Inverted decision branches | 0.9748 | 1.0000 | 0.9497 |
| 13 | Opposite action semantics (cancelPayment) | 0.9560 | 0.9324 | 0.9797 |
| 14 | Extra intermediate action | 0.9017 | 0.8712 | 0.9322 |
| 15 | Incorrect execution dependencies | 0.9442 | 1.0000 | 0.8884 |
| 16 | Notification inside parallel branch | 0.8973 | 1.0000 | 0.7947 |
| 17 | Incorrect synchronization | 0.9581 | 1.0000 | 0.9162 |
| 18 | Duplicated payment activity | 0.9436 | 0.9503 | 0.9368 |
| 19 | Related but incorrect action (verifyPayment) | 0.9686 | 0.9517 | 0.9855 |
| 20 | Redundant decision | 0.9498 | 1.0000 | 0.8995 |

Category similarities:

| Case | init | fin | des | frk | join | aa |
|---|---|---|---|---|---|---|
| 11 | 0.0344 | 0.1461 | 0.7029 | 0.7757 | 0.5644 | 0.0667 |
| 12 | 1.0000 | 1.0000 | 0.8742 | 0.8742 | 1.0000 | 1.0000 |
| 13 | 1.0000 | 1.0000 | 1.0000 | 0.9493 | 0.9493 | 1.0000 |
| 14 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.5256 |
| 15 | 0.5535 | 1.0000 | 0.8884 | 1.0000 | 1.0000 | 0.5535 |
| 16 | 1.0000 | 0.5400 | 1.0000 | 1.0000 | 0.6511 | 0.6412 |
| 17 | 1.0000 | 0.7267 | 1.0000 | 1.0000 | 0.8969 | 1.0000 |
| 18 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9565 | 0.6156 |
| 19 | 1.0000 | 1.0000 | 1.0000 | 0.9638 | 0.9638 | 1.0000 |
| 20 | 1.0000 | 1.0000 | 0.7983 | 1.0000 | 0.7500 | 1.0000 |

All six categories exist in both diagrams in every case, so no category was dropped here (unlike cases 2, 5, 6 and 9 of the first study).

## Per-case analysis (Fauzan)

**Case 11.** ActivitySim 0.3097: PropertySim 0.1714 (best-match, so a single action can serve several matches, e.g.
three reference actions all matched to `serveDinner`) and FlowSim 0.4479. The control categories stay at 0.56–0.78 although nothing is
shared, because control flows are compared via the neighbouring action names and by type. Higher than our Action
Similarity (0.1324).

**Case 12.** 0.9748. des and frk fall to 0.8742, because the flow name (the branch condition `isValid`, or none for `else`) is part of the flow comparison,
so swapping the destinations changes it. Detected, but the loss is only 0.025. Ours: Workflow 0.8333 (Structural blind at 1.0).

**Case 13.** 0.9560 / flow 0.9797; **Case 19.** 0.9686 / flow 0.9855. Both are penalized by well under 0.05, and the flow side is
barely affected. "Opposite" (13) scores slightly lower than "related" (19), by 0.013.

**Case 14.** 0.9017. aa drops to 0.5256, while init, fin and the control categories are 1.0. The inserted intermediate action is
visible in the action-to-action category (unlike our Workflow Similarity, which scores 1.0) and in PropertySim (0.8712).

**Case 15.** 0.9442. init 0.5535 and aa 0.5535 (swapped actions receive the name similarity of receive vs. validate, so reversal keeps
half credit). Detected only partially; ours: Workflow 0.7222.

**Case 16.** 0.8973, the lowest of the behavioural cases. fin 0.54, join 0.6511, aa 0.6412. Same ordering as ours (Workflow 0.7765),
with a smaller range.

**Case 17.** 0.9581. fin 0.7267, join 0.8969. Mild, like ours.

**Case 18.** 0.9436. aa 0.6156 and join 0.9565 reveal the added step; PropertySim 0.9503. Detected, in contrast to our Workflow 1.0.

**Case 20.** 0.9498. des 0.7983, join 0.75; PropertySim 1.0. Detected like ours, softer.

## Limitations of the Fauzan metric (design, not bugs)

1. **Narrow range.** Outside case 11, every case lies in 0.897–0.975, so behavioural errors (cases 12, 15, 17, 20) are hard
   to separate from harmless ones (cases 13, 19).
2. **Best-match many-to-one** (case 11): the same generated action serves several reference actions.
3. **Condition labels and neighbours leak into control-node similarity**, which is why unrelated semantics still receive 0.56–0.78 on control categories (case 11).
4. **Direction as name similarity** (case 15): a reversed order keeps about half credit.
5. **Weights vary per pair** (category counts), so scores are not on one scale across cases.

No implementation bugs found.

# Part C — Side by side

| Case | Action F1 (ours) | PropertySim (F) | WorkflowSim (ours) | FlowSim (F) | StructuralSim (ours) | ActivitySim (F) |
|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 11 | 0.1324 | 0.1714 | 0.5000 | 0.4479 | 1.0000 | 0.3097 |
| 12 | 1.0000 | 1.0000 | 0.8333 | 0.9497 | 1.0000 | 0.9748 |
| 13 | 0.9324 | 0.9324 | 1.0000 | 0.9797 | 1.0000 | 0.9560 |
| 14 | 0.9231 | 0.8712 | 1.0000 | 0.9322 | 0.9310 | 0.9017 |
| 15 | 1.0000 | 1.0000 | 0.7222 | 0.8884 | 1.0000 | 0.9442 |
| 16 | 1.0000 | 1.0000 | 0.7765 | 0.7947 | 0.7955 | 0.8973 |
| 17 | 1.0000 | 1.0000 | 0.9237 | 0.9162 | 0.8813 | 0.9581 |
| 18 | 0.9231 | 0.9503 | 1.0000 | 0.9368 | 0.9020 | 0.9436 |
| 19 | 0.9517 | 0.9517 | 1.0000 | 0.9855 | 1.0000 | 0.9686 |
| 20 | 1.0000 | 1.0000 | 0.8611 | 0.8995 | 0.8730 | 0.9498 |

- **Cases 14 and 18 (extra activity):** our Workflow Similarity is blind (1.0); Fauzan's aa category sees them (0.5256 / 0.6156).
  Our Structural Similarity and Action Similarity do see them.
- **Case 11 (same structure, different meaning):** ours puts 0.1324 / 0.5 / 1.0 on the three metrics. Fauzan's 0.3097 mixes
  both effects into one score. Our workflow component of 0.5 is an artefact of the low-similarity mapping, and Fauzan's control
  categories (0.56–0.78) are an artefact of best-match, so neither is clean.
- **Case 12 (inverted branches):** the only metric component that responds is our decision F1 (0.0) and Fauzan's des/frk (0.8742).
- **Case 15 (order error):** ours detects it through Workflow only (0.7222); Fauzan gives 0.9442.
- **Most severe behavioural error:** Fauzan ranks case 16 lowest among cases 12–20 (0.8973). Ours depends on the metric: Workflow ranks case 15 lowest (0.7222), Structural ranks case 16 lowest (0.7955).
- **Semantic substitutions (13, 19):** both rate the two nearly the same, with differences of 0.02 and 0.01, so neither
  separates opposite from related meaning.
- **Dynamic range:** ours 0.72–1.0 on Workflow (cases 12–20), Fauzan 0.89–0.98 on ActivitySim. Ours separates behavioural
  errors from harmless ones better, but has its own blind spots (cases 14, 18 on Workflow; 12, 15 on Structural).

# Part D — New metric: nine-component Workflow Similarity

<!-- PART D TABLES START -->
## Results (cases 11–20)

Action Similarity and Structural Similarity are the existing metrics, unchanged. Workflow Similarity (new) is the mean of the defined components of `eval/new_metrics.py`; "n/a" means the component is empty in both workflows and is excluded.

| Case | Modification | Action Similarity | Workflow Similarity (new, 9 components) | Workflow Similarity (previous, 6 components) | Structural Similarity |
|---|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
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

### Workflow Similarity components (new)

| Case | Start | End | Decision | Fork | Join | a→a | a→o | o→a | o→o |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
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
### Reading the new results

- **Extra activities (14, 18):** the new Workflow Similarity is below 1 (0.8889, 0.9178). Only a→a drops (0.0000, 0.6667), because direct edges no longer skip the unmatched action.
- **Inverted branches (12):** decision (0.0), o→o (0.0) and o→a (0.75) all respond, so the inversion is visible in three components.
- **Same structure, different meaning (11):** 0.3860 instead of 0.5000. The cosine weights now flow through the edge components, so unrelated actions no longer receive full credit.
- **Wording (case 1):** 0.9074 instead of 0.9953. This is a trade-off: paraphrases now cost Workflow Similarity through the cosine weights on edges, whereas the previous version was insensitive to wording.
- **Substitutions (13, 19):** 0.9732 and 0.9809, driven by the cosine of `cancelPayment` and `verifyPayment`. The metric does not separate opposite from related meaning.
- **Overlap:** decision, fork and join flow overlap with the object-edge components, so control-structure errors weigh more in the mean (see the formula discussion).
- Cases 1–10 use the study-1 reference and cases 11–20 the study-2 reference. These tables were computed with the unchanged Action and Structural Similarity; the benchmark runs were not re-scored.
