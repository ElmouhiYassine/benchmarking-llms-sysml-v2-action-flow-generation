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

activitySim = 0.8587 (propSim = 0.8518, flSim = 0.8656)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 0.8270 | 0.2000 |
| frk | 2 / 2 | 0.8245 | 0.2000 |
| join | 2 / 2 | 0.9502 | 0.2000 |
| aa | 1 / 1 | 0.7544 | 0.1000 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 13 — Opposite action semantics (cancelPayment)

activitySim = 0.8613 (propSim = 0.8171, flSim = 0.9055)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 0.9528 | 0.2000 |
| frk | 2 / 2 | 0.9242 | 0.2000 |
| join | 2 / 2 | 0.9242 | 0.2000 |
| aa | 1 / 1 | 0.7544 | 0.1000 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> cancel payment (0.5941)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- cancel payment -> process payment (0.5941)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 14 — Extra intermediate action

activitySim = 0.8010 (propSim = 0.7441, flSim = 0.8579)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.0952 |
| fin | 2 / 2 | 1.0000 | 0.1905 |
| des | 2 / 2 | 0.9528 | 0.1905 |
| frk | 2 / 2 | 0.9502 | 0.1905 |
| join | 2 / 2 | 0.9502 | 0.1905 |
| aa | 1 / 2 | 0.4028 | 0.1429 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)
- save documents -> arrange shipment (0.0984)

## Case 15 — Incorrect execution dependencies

activitySim = 0.8633 (propSim = 0.8518, flSim = 0.8748)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6684 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 0.8612 | 0.2000 |
| frk | 2 / 2 | 0.9502 | 0.2000 |
| join | 2 / 2 | 0.9502 | 0.2000 |
| aa | 1 / 1 | 0.5565 | 0.1000 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 16 — Notification inside parallel branch

activitySim = 0.7862 (propSim = 0.8518, flSim = 0.7207)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.0952 |
| fin | 2 / 2 | 0.5400 | 0.1905 |
| des | 2 / 2 | 0.9528 | 0.1905 |
| frk | 2 / 2 | 0.9502 | 0.1905 |
| join | 2 / 2 | 0.6260 | 0.1905 |
| aa | 1 / 2 | 0.4877 | 0.1429 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 17 — Incorrect synchronization

activitySim = 0.8460 (propSim = 0.8518, flSim = 0.8403)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1000 |
| fin | 2 / 3 | 0.7348 | 0.2500 |
| des | 2 / 2 | 0.9528 | 0.2000 |
| frk | 2 / 2 | 0.9502 | 0.2000 |
| join | 2 / 1 | 0.8719 | 0.1500 |
| aa | 1 / 1 | 0.7544 | 0.1000 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 18 — Duplicated payment activity

activitySim = 0.8431 (propSim = 0.8233, flSim = 0.8628)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.0952 |
| fin | 2 / 2 | 1.0000 | 0.1905 |
| des | 2 / 2 | 0.9528 | 0.1905 |
| frk | 2 / 2 | 0.9502 | 0.1905 |
| join | 2 / 2 | 0.9315 | 0.1905 |
| aa | 1 / 2 | 0.4621 | 0.1429 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)
- reprocess payment -> process payment (0.6523)

## Case 19 — Related but incorrect action (verifyPayment)

activitySim = 0.8739 (propSim = 0.8365, flSim = 0.9113)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 0.9528 | 0.2000 |
| frk | 2 / 2 | 0.9388 | 0.2000 |
| join | 2 / 2 | 0.9388 | 0.2000 |
| aa | 1 / 1 | 0.7544 | 0.1000 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> verify payment (0.7104)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- verify payment -> process payment (0.7104)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 20 — Redundant decision

activitySim = 0.8385 (propSim = 0.8518, flSim = 0.8252)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.0909 |
| fin | 2 / 2 | 1.0000 | 0.1818 |
| des | 2 / 4 | 0.7747 | 0.2727 |
| frk | 2 / 2 | 0.9502 | 0.1818 |
| join | 2 / 2 | 0.7002 | 0.1818 |
| aa | 1 / 1 | 0.7544 | 0.0909 |

Best matches (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best matches (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)
