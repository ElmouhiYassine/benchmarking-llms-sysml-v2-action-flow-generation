# Advanced case study — diagnostic report (our metrics)

## Summary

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

## Case 0 — Golden compared with itself

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 28: `first processPayment then join parallelJoin;` → `join parallelJoin; first processPayment then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/6 = 1.0000, R = sum/6 = 1.0000, F1 = 1.0000

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 1.0000** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 11 — Same structure, different semantics

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first inspectProduce then decide qualityDecision;` → `decide qualityDecision; first inspectProduce then qualityDecision; first qualityDecision;`
- line 28: `first boilWater then join cookingJoin;` → `join cookingJoin; first boilWater then cookingJoin;`

Graph: 6 actions; decisions ['qualityDecision']; forks ['cookingFork']; joins ['cookingJoin'].

Edges: `boilWater→cookingJoin`, `chopVegetables→cookingJoin`, `cookingFork→boilWater`, `cookingFork→chopVegetables`, `cookingJoin→serveDinner`, `discardProduce→done`, `gatherIngredients→inspectProduce`, `inspectProduce→qualityDecision`, `qualityDecision→cookingFork`, `qualityDecision→discardProduce`, `serveDinner→done`, `start→gatherIngredients`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | gatherIngredients | inspectProduce | discardProduce | boilWater | chopVegetables | serveDinner |
|---|---|---|---|---|---|---|
| receiveRequest | 0.0344 | 0.0653 | 0.0000 | 0.0638 | **0.0260** | 0.1484 |
| validateRequest | 0.0182 | 0.0990 | 0.0000 | **0.0831** | 0.0000 | 0.0396 |
| rejectRequest | 0.0000 | 0.0794 | **0.1374** | 0.0719 | 0.0340 | 0.0830 |
| processPayment | 0.0461 | **0.1415** | 0.0843 | 0.1198 | 0.0821 | 0.1994 |
| arrangeShipment | **0.2518** | 0.1387 | 0.2516 | 0.0034 | 0.0860 | 0.2158 |
| notifyCustomer | 0.0000 | 0.0533 | 0.0217 | 0.0575 | 0.0085 | **0.1548** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔chopVegetables = 0.0260; validateRequest↔boilWater = 0.0831; rejectRequest↔discardProduce = 0.1374; processPayment↔inspectProduce = 0.1415; arrangeShipment↔gatherIngredients = 0.2518; notifyCustomer↔serveDinner = 0.1548

Matched similarity sum = 0.7945; P = sum/6 = 0.1324, R = sum/6 = 0.1324, F1 = 0.1324

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 0.0000 | 0.0000 | 0.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 0.0000 | 0.0000 | 0.0000 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 0.5000 | 0.5000 | 0.5000 |
| join | 0.5000 | 0.5000 | 0.5000 |

**Workflow Similarity = 0.5000** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['gatherIngredients']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['discardProduce', 'serveDinner']
- action→action: reference edges [('boilWater', 'discardProduce'), ('boilWater', 'gatherIngredients'), ('boilWater', 'inspectProduce'), ('chopVegetables', 'boilWater'), ('gatherIngredients', 'serveDinner'), ('inspectProduce', 'serveDinner')]
  generated edges [('boilWater', 'serveDinner'), ('chopVegetables', 'serveDinner'), ('gatherIngredients', 'inspectProduce'), ('inspectProduce', 'boilWater'), ('inspectProduce', 'chopVegetables'), ('inspectProduce', 'discardProduce')]
- decision matches: validityDecision↔qualityDecision = 1.0000
- fork matches: parallelFork↔cookingFork = 0.5000
- join matches: parallelJoin↔cookingJoin = 0.5000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | cookingFork | __FORK__ | 1.0000 | True |
| validityDecision | qualityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | gatherIngredients | ACTION | 1.0000 | True |
| validateRequest | inspectProduce | ACTION | 1.0000 | True |
| rejectRequest | discardProduce | ACTION | 1.0000 | True |
| processPayment | boilWater | ACTION | 1.0000 | True |
| arrangeShipment | chopVegetables | ACTION | 1.0000 | True |
| notifyCustomer | serveDinner | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | cookingJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `boilWater→cookingJoin`, `chopVegetables→cookingJoin`, `cookingFork→boilWater`, `cookingFork→chopVegetables`, `cookingJoin→serveDinner`, `discardProduce→done`, `gatherIngredients→inspectProduce`, `inspectProduce→qualityDecision`, `qualityDecision→cookingFork`, `qualityDecision→discardProduce`, `serveDinner→done`, `start→gatherIngredients`

## Case 12 — Inverted decision branches

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 28: `first processPayment then join parallelJoin;` → `join parallelJoin; first processPayment then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/6 = 1.0000, R = sum/6 = 1.0000, F1 = 1.0000

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 0.0000 | 0.0000 | 0.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 0.8333** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: none
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 13 — Opposite action semantics (cancelPayment)

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 28: `first cancelPayment then join parallelJoin;` → `join parallelJoin; first cancelPayment then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `cancelPayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→cancelPayment`, `parallelJoin→notifyCustomer`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | cancelPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.1793 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.0672 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2943 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **0.5941** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.0979 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2891 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔cancelPayment = 0.5941; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.5941; P = sum/6 = 0.9324, R = sum/6 = 0.9324, F1 = 0.9324

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 1.0000** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('cancelPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'cancelPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('cancelPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'cancelPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | cancelPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `cancelPayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→cancelPayment`, `parallelJoin→notifyCustomer`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 14 — Extra intermediate action

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 20: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 30: `first processPayment then join parallelJoin;` → `join parallelJoin; first processPayment then parallelJoin;`

Graph: 7 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→saveDocuments`, `rejectRequest→done`, `saveDocuments→validateRequest`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 7 actions

| reference \ generated | receiveRequest | saveDocuments | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.0107 | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | 0.0917 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.0000 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.0869 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0984 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.0832 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/7 = 0.8571, R = sum/6 = 1.0000, F1 = 0.9231

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 1.0000** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 12, edges 12 vs 13. Node F1 = 0.9565, Edge F1 = 0.8800, Local-topology F1 = 0.9565 → **Structural Similarity = 0.9310**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 15 — Incorrect execution dependencies

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first receiveRequest then decide validityDecision;` → `decide validityDecision; first receiveRequest then validityDecision; first validityDecision;`
- line 28: `first processPayment then join parallelJoin;` → `join parallelJoin; first processPayment then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validityDecision`, `rejectRequest→done`, `start→validateRequest`, `validateRequest→receiveRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/6 = 1.0000, R = sum/6 = 1.0000, F1 = 1.0000

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 0.0000 | 0.0000 | 0.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 0.3333 | 0.3333 | 0.3333 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 0.7222** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['validateRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'arrangeShipment'), ('receiveRequest', 'processPayment'), ('receiveRequest', 'rejectRequest'), ('validateRequest', 'receiveRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | validateRequest | ACTION | 1.0000 | True |
| validateRequest | receiveRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validityDecision`, `rejectRequest→done`, `start→validateRequest`, `validateRequest→receiveRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 16 — Notification inside parallel branch

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 29: `first notifyCustomer then join parallelJoin;` → `join parallelJoin; first notifyCustomer then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→parallelJoin`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→done`, `processPayment→notifyCustomer`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/6 = 1.0000, R = sum/6 = 1.0000, F1 = 1.0000

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 0.5000 | 0.5000 | 0.5000 |
| action→action | 1.0000 | 0.8333 | 0.9091 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 0.2500 | 0.2500 | 0.2500 |

**Workflow Similarity = 0.7765** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['parallelJoin', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 0.2500

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 0.7500, Local-topology F1 = 0.6364 → **Structural Similarity = 0.7955**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 0.8000 | False |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | arrangeShipment | ACTION | 1.0000 | True |
| arrangeShipment | processPayment | ACTION | 0.8000 | False |
| notifyCustomer | notifyCustomer | ACTION | 0.6000 | False |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 0.8000 | False |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 17 — Incorrect synchronization

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 28: `first processPayment then join parallelJoin;` → `join parallelJoin; first processPayment then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→done`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/6 = 1.0000, R = sum/6 = 1.0000, F1 = 1.0000

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 0.6667 | 1.0000 | 0.8000 |
| action→action | 1.0000 | 0.8333 | 0.9091 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 0.8333 | 0.8333 | 0.8333 |

**Workflow Similarity = 0.9237** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['arrangeShipment', 'notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 0.8333

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 0.9167, Local-topology F1 = 0.7273 → **Structural Similarity = 0.8813**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 0.6000 | False |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 0.8000 | False |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 0.6000 | False |

Matched edges (reference side): `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 18 — Duplicated payment activity

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 19: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 30: `first reprocessPayment then join parallelJoin;` → `join parallelJoin; first reprocessPayment then parallelJoin;`

Graph: 7 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→reprocessPayment`, `receiveRequest→validateRequest`, `rejectRequest→done`, `reprocessPayment→parallelJoin`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 7 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | reprocessPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.2051 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0938 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.1678 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.6523 | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | 0.0943 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1112 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/7 = 0.8571, R = sum/6 = 1.0000, F1 = 0.9231

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 1.0000** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 12, edges 12 vs 13. Node F1 = 0.9565, Edge F1 = 0.8800, Local-topology F1 = 0.8696 → **Structural Similarity = 0.9020**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | arrangeShipment | ACTION | 1.0000 | True |
| arrangeShipment | processPayment | ACTION | 0.8000 | False |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 19 — Related but incorrect action (verifyPayment)

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 28: `first verifyPayment then join parallelJoin;` → `join parallelJoin; first verifyPayment then parallelJoin;`

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→verifyPayment`, `parallelJoin→notifyCustomer`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyPayment→parallelJoin`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | verifyPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3352 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.4229 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.3014 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **0.7104** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.0979 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2960 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔verifyPayment = 0.7104; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.7104; P = sum/6 = 0.9517, R = sum/6 = 0.9517, F1 = 0.9517

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 1.0000 | 1.0000 | 1.0000 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 1.0000 | 1.0000 | 1.0000 |

**Workflow Similarity = 1.0000** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'rejectRequest'), ('validateRequest', 'verifyPayment'), ('verifyPayment', 'notifyCustomer')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'rejectRequest'), ('validateRequest', 'verifyPayment'), ('verifyPayment', 'notifyCustomer')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | verifyPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→verifyPayment`, `parallelJoin→notifyCustomer`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyPayment→parallelJoin`

## Case 20 — Redundant decision

Kernel validity: as given = **False**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Syntax corrections applied:

- line 18: `first validateRequest then decide validityDecision;` → `decide validityDecision; first validateRequest then validityDecision; first validityDecision;`
- line 28: `first processPayment then join parallelJoin;` → `join parallelJoin; first processPayment then parallelJoin;`
- line 31: `first parallelJoin then decide notificationDecision;` → `decide notificationDecision; first parallelJoin then notificationDecision; first notificationDecision;`

Graph: 6 actions; decisions ['notificationDecision', 'validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `arrangeShipment→parallelJoin`, `notificationDecision→notifyCustomer`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notificationDecision`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | receiveRequest | validateRequest | rejectRequest | processPayment | arrangeShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **1.0000** | 0.5535 | 0.5985 | 0.3687 | 0.1972 | 0.3746 |
| validateRequest | 0.5535 | **1.0000** | 0.6286 | 0.2173 | 0.0578 | 0.1963 |
| rejectRequest | 0.5985 | 0.6286 | **1.0000** | 0.2075 | 0.0561 | 0.1600 |
| processPayment | 0.3687 | 0.2173 | 0.2075 | **1.0000** | 0.1752 | 0.2084 |
| arrangeShipment | 0.1972 | 0.0578 | 0.0561 | 0.1752 | **1.0000** | 0.1801 |
| notifyCustomer | 0.3746 | 0.1963 | 0.1600 | 0.2084 | 0.1801 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔receiveRequest = 1.0000; validateRequest↔validateRequest = 1.0000; rejectRequest↔rejectRequest = 1.0000; processPayment↔processPayment = 1.0000; arrangeShipment↔arrangeShipment = 1.0000; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 6.0000; P = sum/6 = 1.0000, R = sum/6 = 1.0000, F1 = 1.0000

### Workflow Similarity

| component | precision | recall | F1 |
|---|---|---|---|
| start flow | 1.0000 | 1.0000 | 1.0000 |
| end flow | 1.0000 | 1.0000 | 1.0000 |
| action→action | 1.0000 | 1.0000 | 1.0000 |
| decision | 0.5000 | 1.0000 | 0.6667 |
| fork | 1.0000 | 1.0000 | 1.0000 |
| join | 0.5000 | 0.5000 | 0.5000 |

**Workflow Similarity = 0.8611** (mean of the defined components; undefined = both sides empty)

- start: reference ['receiveRequest'] vs generated ['receiveRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
  generated edges [('arrangeShipment', 'notifyCustomer'), ('processPayment', 'notifyCustomer'), ('receiveRequest', 'validateRequest'), ('validateRequest', 'arrangeShipment'), ('validateRequest', 'processPayment'), ('validateRequest', 'rejectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 0.5000

### Structural Similarity

Nodes 11 vs 12, edges 12 vs 13. Node F1 = 0.9565, Edge F1 = 0.8800, Local-topology F1 = 0.7826 → **Structural Similarity = 0.8730**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 0.8000 | False |
| start | start | __START__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 0.8000 | False |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`
