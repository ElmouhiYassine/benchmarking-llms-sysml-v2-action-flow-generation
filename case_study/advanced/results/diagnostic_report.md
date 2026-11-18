# Advanced case study — diagnostic report (our metrics)

## Summary

| Case | Modification | ActionSim | WorkflowSim | StructuralSim |
|---|---|---|---|---|
| 0 | Golden compared with itself | 1.0000 | 1.0000 | 1.0000 |
| 11 | Same structure, different semantics | 0.1324 | 0.5000 | 1.0000 |
| 12 | Inverted decision branches | 0.8518 | 0.8333 | 1.0000 |
| 13 | Opposite action semantics (cancelPayment) | 0.8171 | 1.0000 | 1.0000 |
| 14 | Extra intermediate action | 0.7862 | 1.0000 | 0.9310 |
| 15 | Incorrect execution dependencies | 0.8518 | 0.7222 | 1.0000 |
| 16 | Notification inside parallel branch | 0.8518 | 0.7765 | 0.7955 |
| 17 | Incorrect synchronization | 0.8518 | 0.9237 | 0.8813 |
| 18 | Duplicated payment activity | 0.7862 | 1.0000 | 0.9020 |
| 19 | Related but incorrect action (verifyPayment) | 0.8365 | 1.0000 | 1.0000 |
| 20 | Redundant decision | 0.8518 | 0.8611 | 0.8730 |

## Case 0 — Golden compared with itself

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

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
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | receiveRequest | ACTION | 1.0000 | True |
| validateRequest | validateRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | processPayment | ACTION | 1.0000 | True |
| arrangeShipment | arrangeShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `arrangeShipment→parallelJoin`, `notifyCustomer→done`, `parallelFork→arrangeShipment`, `parallelFork→processPayment`, `parallelJoin→notifyCustomer`, `processPayment→parallelJoin`, `receiveRequest→validateRequest`, `rejectRequest→done`, `start→receiveRequest`, `validateRequest→validityDecision`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`

## Case 11 — Same structure, different semantics

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `boilWater→parallelJoin`, `chopVegetables→parallelJoin`, `discardProduce→done`, `gatherIngredients→inspectProduce`, `inspectProduce→validityDecision`, `parallelFork→boilWater`, `parallelFork→chopVegetables`, `parallelJoin→serveDinner`, `serveDinner→done`, `start→gatherIngredients`, `validityDecision→discardProduce`, `validityDecision→parallelFork`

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
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 0.5000
- join matches: parallelJoin↔parallelJoin = 0.5000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | gatherIngredients | ACTION | 1.0000 | True |
| validateRequest | inspectProduce | ACTION | 1.0000 | True |
| rejectRequest | discardProduce | ACTION | 1.0000 | True |
| processPayment | boilWater | ACTION | 1.0000 | True |
| arrangeShipment | chopVegetables | ACTION | 1.0000 | True |
| notifyCustomer | serveDinner | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `boilWater→parallelJoin`, `chopVegetables→parallelJoin`, `discardProduce→done`, `gatherIngredients→inspectProduce`, `inspectProduce→validityDecision`, `parallelFork→boilWater`, `parallelFork→chopVegetables`, `parallelJoin→serveDinner`, `serveDinner→done`, `start→gatherIngredients`, `validityDecision→discardProduce`, `validityDecision→parallelFork`

## Case 12 — Inverted decision branches

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→verifyRequest`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/6 = 0.8518, R = sum/6 = 0.8518, F1 = 0.8518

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: none
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | handlePayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→verifyRequest`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

## Case 13 — Opposite action semantics (cancelPayment)

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `cancelPayment→parallelJoin`, `collectRequest→verifyRequest`, `notifyCustomer→done`, `parallelFork→cancelPayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | cancelPayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.1793 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.0672 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2943 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.5941** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.0979 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2891 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔cancelPayment = 0.5941; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 4.9027; P = sum/6 = 0.8171, R = sum/6 = 0.8171, F1 = 0.8171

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('cancelPayment', 'notifyCustomer'), ('collectRequest', 'verifyRequest'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'cancelPayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('cancelPayment', 'notifyCustomer'), ('collectRequest', 'verifyRequest'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'cancelPayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | cancelPayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `cancelPayment→parallelJoin`, `collectRequest→verifyRequest`, `notifyCustomer→done`, `parallelFork→cancelPayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

## Case 14 — Extra intermediate action

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 7 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→saveDocuments`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `saveDocuments→verifyRequest`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 7 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer | saveDocuments |
|---|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 | 0.0107 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 | 0.0917 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 | 0.0000 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 | 0.0869 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 | 0.0984 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** | 0.0832 |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/7 = 0.7301, R = sum/6 = 0.8518, F1 = 0.7862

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 12, edges 12 vs 13. Node F1 = 0.9565, Edge F1 = 0.8800, Local-topology F1 = 0.9565 → **Structural Similarity = 0.9310**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | handlePayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

## Case 15 — Incorrect execution dependencies

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→validityDecision`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→verifyRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→collectRequest`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/6 = 0.8518, R = sum/6 = 0.8518, F1 = 0.8518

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

- start: reference ['receiveRequest'] vs generated ['verifyRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'handlePayment'), ('collectRequest', 'rejectRequest'), ('collectRequest', 'scheduleShipment'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'collectRequest')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | verifyRequest | ACTION | 1.0000 | True |
| validateRequest | collectRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | handlePayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→validityDecision`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→verifyRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→collectRequest`

## Case 16 — Notification inside parallel branch

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→verifyRequest`, `handlePayment→notifyCustomer`, `notifyCustomer→parallelJoin`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→done`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/6 = 0.8518, R = sum/6 = 0.8518, F1 = 0.8518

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['parallelJoin', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 0.2500

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 0.7500, Local-topology F1 = 0.6364 → **Structural Similarity = 0.7955**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 0.8000 | False |
| done | done | __END__ | 0.8000 | False |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | scheduleShipment | ACTION | 1.0000 | True |
| arrangeShipment | handlePayment | ACTION | 0.8000 | False |
| notifyCustomer | notifyCustomer | ACTION | 0.6000 | False |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→verifyRequest`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

## Case 17 — Incorrect synchronization

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→verifyRequest`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→done`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/6 = 0.8518, R = sum/6 = 0.8518, F1 = 0.8518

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest', 'scheduleShipment']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 0.8333

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 0.9167, Local-topology F1 = 0.7273 → **Structural Similarity = 0.8813**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 0.6000 | False |
| done | done | __END__ | 0.6000 | False |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | handlePayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 0.8000 | False |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→verifyRequest`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

## Case 18 — Duplicated payment activity

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 7 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→verifyRequest`, `handlePayment→reprocessPayment`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `reprocessPayment→parallelJoin`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 7 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer | reprocessPayment |
|---|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 | 0.2051 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 | 0.0938 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 | 0.1678 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 | 0.6523 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 | 0.0943 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** | 0.1112 |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/7 = 0.7301, R = sum/6 = 0.8518, F1 = 0.7862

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 12, edges 12 vs 13. Node F1 = 0.9565, Edge F1 = 0.8800, Local-topology F1 = 0.8696 → **Structural Similarity = 0.9020**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | scheduleShipment | ACTION | 1.0000 | True |
| arrangeShipment | handlePayment | ACTION | 0.8000 | False |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→verifyRequest`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

## Case 19 — Related but incorrect action (verifyPayment)

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→verifyRequest`, `notifyCustomer→done`, `parallelFork→scheduleShipment`, `parallelFork→verifyPayment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyPayment→parallelJoin`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | verifyPayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.3352 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.4229 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.3014 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.7104** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.0979 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2960 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔verifyPayment = 0.7104; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.0190; P = sum/6 = 0.8365, R = sum/6 = 0.8365, F1 = 0.8365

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('scheduleShipment', 'notifyCustomer'), ('verifyPayment', 'notifyCustomer'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment'), ('verifyRequest', 'verifyPayment')]
  generated edges [('collectRequest', 'verifyRequest'), ('scheduleShipment', 'notifyCustomer'), ('verifyPayment', 'notifyCustomer'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment'), ('verifyRequest', 'verifyPayment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 1.0000

### Structural Similarity

Nodes 11 vs 11, edges 12 vs 12. Node F1 = 1.0000, Edge F1 = 1.0000, Local-topology F1 = 1.0000 → **Structural Similarity = 1.0000**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 1.0000 | True |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | verifyPayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 1.0000 | True |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→verifyRequest`, `notifyCustomer→done`, `parallelFork→scheduleShipment`, `parallelFork→verifyPayment`, `parallelJoin→notifyCustomer`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyPayment→parallelJoin`, `verifyRequest→validityDecision`

## Case 20 — Redundant decision

Kernel validity: as given = **True**, after syntax correction = **True**. Graph check against intended structure: **OK**.

Graph: 6 actions; decisions ['notificationDecision', 'validityDecision']; forks ['parallelFork']; joins ['parallelJoin'].

Edges: `collectRequest→verifyRequest`, `handlePayment→parallelJoin`, `notificationDecision→notifyCustomer`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `parallelJoin→notificationDecision`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`

### Action Similarity — reference 6 / generated 6 actions

| reference \ generated | collectRequest | verifyRequest | rejectRequest | handlePayment | scheduleShipment | notifyCustomer |
|---|---|---|---|---|---|---|
| receiveRequest | **0.6977** | 0.6684 | 0.5985 | 0.2459 | 0.1943 | 0.3746 |
| validateRequest | 0.4446 | **0.8110** | 0.6286 | 0.1086 | 0.0884 | 0.1963 |
| rejectRequest | 0.4822 | 0.6264 | **1.0000** | 0.2095 | 0.0394 | 0.1600 |
| processPayment | 0.3690 | 0.2907 | 0.2075 | **0.8020** | 0.1393 | 0.2084 |
| arrangeShipment | 0.2135 | 0.0737 | 0.0561 | 0.1736 | **0.7998** | 0.1801 |
| notifyCustomer | 0.2405 | 0.2631 | 0.1600 | 0.2502 | 0.2045 | **1.0000** |

(bold = optimal Hungarian pair)

Hungarian pairs: receiveRequest↔collectRequest = 0.6977; validateRequest↔verifyRequest = 0.8110; rejectRequest↔rejectRequest = 1.0000; processPayment↔handlePayment = 0.8020; arrangeShipment↔scheduleShipment = 0.7998; notifyCustomer↔notifyCustomer = 1.0000

Matched similarity sum = 5.1106; P = sum/6 = 0.8518, R = sum/6 = 0.8518, F1 = 0.8518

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

- start: reference ['receiveRequest'] vs generated ['collectRequest']
- end: reference ['notifyCustomer', 'rejectRequest'] vs generated ['notifyCustomer', 'rejectRequest']
- action→action: reference edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
  generated edges [('collectRequest', 'verifyRequest'), ('handlePayment', 'notifyCustomer'), ('scheduleShipment', 'notifyCustomer'), ('verifyRequest', 'handlePayment'), ('verifyRequest', 'rejectRequest'), ('verifyRequest', 'scheduleShipment')]
- decision matches: validityDecision↔validityDecision = 1.0000
- fork matches: parallelFork↔parallelFork = 1.0000
- join matches: parallelJoin↔parallelJoin = 0.5000

### Structural Similarity

Nodes 11 vs 12, edges 12 vs 13. Node F1 = 0.9565, Edge F1 = 0.8800, Local-topology F1 = 0.7826 → **Structural Similarity = 0.8730**

| reference node | ↔ generated node | type | profile similarity | identical profile |
|---|---|---|---|---|
| validityDecision | validityDecision | __DECISION__ | 1.0000 | True |
| parallelJoin | parallelJoin | __JOIN__ | 0.8000 | False |
| done | done | __END__ | 1.0000 | True |
| parallelFork | parallelFork | __FORK__ | 1.0000 | True |
| receiveRequest | collectRequest | ACTION | 1.0000 | True |
| validateRequest | verifyRequest | ACTION | 1.0000 | True |
| rejectRequest | rejectRequest | ACTION | 1.0000 | True |
| processPayment | handlePayment | ACTION | 1.0000 | True |
| arrangeShipment | scheduleShipment | ACTION | 1.0000 | True |
| notifyCustomer | notifyCustomer | ACTION | 0.8000 | False |
| start | start | __START__ | 1.0000 | True |

Matched edges (reference side): `collectRequest→verifyRequest`, `handlePayment→parallelJoin`, `notifyCustomer→done`, `parallelFork→handlePayment`, `parallelFork→scheduleShipment`, `rejectRequest→done`, `scheduleShipment→parallelJoin`, `start→collectRequest`, `validityDecision→parallelFork`, `validityDecision→rejectRequest`, `verifyRequest→validityDecision`
