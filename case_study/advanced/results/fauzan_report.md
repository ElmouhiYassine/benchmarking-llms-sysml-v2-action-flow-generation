# Fauzan et al. (2018) — advanced case-study diagnostics

## Case 0 — Golden compared with itself

activitySim = 1.0000 (propSim = 1.0000, flSim = 1.0000)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 1.0000 | 0.2000 |
| frk | 2 / 2 | 1.0000 | 0.2000 |
| join | 2 / 2 | 1.0000 | 0.2000 |
| aa | 1 / 1 | 1.0000 | 0.1000 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 11 — Same structure, different semantics

activitySim = 0.3097 (propSim = 0.1714, flSim = 0.4479)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.0344 | 0.1000 |
| fin | 2 / 2 | 0.1461 | 0.2000 |
| des | 2 / 2 | 0.7029 | 0.2000 |
| frk | 2 / 2 | 0.7757 | 0.2000 |
| join | 2 / 2 | 0.5644 | 0.2000 |
| aa | 1 / 1 | 0.0667 | 0.1000 |

Best matches (reference -> generated):

- receive request -> serve dinner (0.1484)
- validate request -> inspect produce (0.0990)
- reject request -> discard produce (0.1374)
- process payment -> serve dinner (0.1994)
- arrange shipment -> gather ingredients (0.2518)
- notify customer -> serve dinner (0.1548)

Best matches (generated -> reference):

- gather ingredients -> arrange shipment (0.2518)
- inspect produce -> process payment (0.1415)
- discard produce -> arrange shipment (0.2516)
- boil water -> process payment (0.1198)
- chop vegetables -> arrange shipment (0.0860)
- serve dinner -> arrange shipment (0.2158)

## Case 12 — Inverted decision branches

activitySim = 0.9748 (propSim = 1.0000, flSim = 0.9497)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 0.8742 | 0.2000 |
| frk | 2 / 2 | 0.8742 | 0.2000 |
| join | 2 / 2 | 1.0000 | 0.2000 |
| aa | 1 / 1 | 1.0000 | 0.1000 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 13 — Opposite action semantics (cancelPayment)

activitySim = 0.9560 (propSim = 0.9324, flSim = 0.9797)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 1.0000 | 0.2000 |
| frk | 2 / 2 | 0.9493 | 0.2000 |
| join | 2 / 2 | 0.9493 | 0.2000 |
| aa | 1 / 1 | 1.0000 | 0.1000 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> cancel payment (0.5941)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- cancel payment -> process payment (0.5941)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 14 — Extra intermediate action

activitySim = 0.9017 (propSim = 0.8712, flSim = 0.9322)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.0952 |
| fin | 2 / 2 | 1.0000 | 0.1905 |
| des | 2 / 2 | 1.0000 | 0.1905 |
| frk | 2 / 2 | 1.0000 | 0.1905 |
| join | 2 / 2 | 1.0000 | 0.1905 |
| aa | 1 / 2 | 0.5256 | 0.1429 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- save documents -> arrange shipment (0.0984)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 15 — Incorrect execution dependencies

activitySim = 0.9442 (propSim = 1.0000, flSim = 0.8884)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.5535 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 0.8884 | 0.2000 |
| frk | 2 / 2 | 1.0000 | 0.2000 |
| join | 2 / 2 | 1.0000 | 0.2000 |
| aa | 1 / 1 | 0.5535 | 0.1000 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 16 — Notification inside parallel branch

activitySim = 0.8973 (propSim = 1.0000, flSim = 0.7947)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.0952 |
| fin | 2 / 2 | 0.5400 | 0.1905 |
| des | 2 / 2 | 1.0000 | 0.1905 |
| frk | 2 / 2 | 1.0000 | 0.1905 |
| join | 2 / 2 | 0.6511 | 0.1905 |
| aa | 1 / 2 | 0.6412 | 0.1429 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 17 — Incorrect synchronization

activitySim = 0.9581 (propSim = 1.0000, flSim = 0.9162)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.1000 |
| fin | 2 / 3 | 0.7267 | 0.2500 |
| des | 2 / 2 | 1.0000 | 0.2000 |
| frk | 2 / 2 | 1.0000 | 0.2000 |
| join | 2 / 1 | 0.8969 | 0.1500 |
| aa | 1 / 1 | 1.0000 | 0.1000 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 18 — Duplicated payment activity

activitySim = 0.9436 (propSim = 0.9503, flSim = 0.9368)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.0952 |
| fin | 2 / 2 | 1.0000 | 0.1905 |
| des | 2 / 2 | 1.0000 | 0.1905 |
| frk | 2 / 2 | 1.0000 | 0.1905 |
| join | 2 / 2 | 0.9565 | 0.1905 |
| aa | 1 / 2 | 0.6156 | 0.1429 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- reprocess payment -> process payment (0.6523)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 19 — Related but incorrect action (verifyPayment)

activitySim = 0.9686 (propSim = 0.9517, flSim = 0.9855)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 1.0000 | 0.2000 |
| frk | 2 / 2 | 0.9638 | 0.2000 |
| join | 2 / 2 | 0.9638 | 0.2000 |
| aa | 1 / 1 | 1.0000 | 0.1000 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> verify payment (0.7104)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- verify payment -> process payment (0.7104)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 20 — Redundant decision

activitySim = 0.9498 (propSim = 1.0000, flSim = 0.8995)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.0909 |
| fin | 2 / 2 | 1.0000 | 0.1818 |
| des | 2 / 4 | 0.7983 | 0.2727 |
| frk | 2 / 2 | 1.0000 | 0.1818 |
| join | 2 / 2 | 0.7500 | 0.1818 |
| aa | 1 / 1 | 1.0000 | 0.0909 |

Best matches (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)
