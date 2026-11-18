# Fauzan et al. (2018) — case-study diagnostics

Syntax-corrected workflows; `eval/different_approach_metrics.py` unchanged (MiniLM, w_prop = w_fl = 0.5).

## Case 0 — Golden compared with itself

activitySim = 1.0000  (propSim = 1.0000, flSim = 1.0000)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 1.0000 | 0.1000 |
| fin | 2 / 2 | 1.0000 | 0.2000 |
| des | 2 / 2 | 1.0000 | 0.2000 |
| frk | 2 / 2 | 1.0000 | 0.2000 |
| join | 2 / 2 | 1.0000 | 0.2000 |
| aa | 1 / 1 | 1.0000 | 0.1000 |

Best-match actions (reference -> generated):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- receive request -> receive request (1.0000)
- validate request -> validate request (1.0000)
- reject request -> reject request (1.0000)
- process payment -> process payment (1.0000)
- arrange shipment -> arrange shipment (1.0000)
- notify customer -> notify customer (1.0000)

## Case 1 — Same workflow, different wording

activitySim = 0.8462  (propSim = 0.8151, flSim = 0.8773)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1000 |
| fin | 2 / 2 | 0.8899 | 0.2000 |
| des | 2 / 2 | 0.9435 | 0.2000 |
| frk | 2 / 2 | 0.9317 | 0.2000 |
| join | 2 / 2 | 0.8952 | 0.2000 |
| aa | 1 / 1 | 0.7544 | 0.1000 |

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> inform customer (0.7798)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- inform customer -> notify customer (0.7798)

## Case 2 — Completely unrelated workflow

activitySim = 0.1040  (propSim = 0.1482, flSim = 0.0598)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.0000 | 0.2000 |
| fin | 2 / 1 | 0.1203 | 0.3000 |
| des | 2 / 0 | - | - |
| frk | 2 / 0 | - | - |
| join | 2 / 0 | - | - |
| aa | 1 / 4 | 0.0474 | 0.5000 |

Categories present in only one diagram (no weight, not penalized): des, frk, join

Best-match actions (reference -> generated):

- receive request -> serve meal (0.1785)
- validate request -> heat oven (0.0842)
- reject request -> serve meal (0.1022)
- process payment -> serve meal (0.2033)
- arrange shipment -> serve meal (0.1828)
- notify customer -> serve meal (0.1385)

Best-match actions (generated -> reference):

- wash vegetables -> notify customer (0.0647)
- chop vegetables -> arrange shipment (0.0860)
- heat oven -> notify customer (0.1253)
- bake dish -> notify customer (0.0893)
- serve meal -> process payment (0.2033)

## Case 3 — Extra action at beginning

activitySim = 0.7901  (propSim = 0.7571, flSim = 0.8231)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.1888 | 0.0952 |
| fin | 2 / 2 | 1.0000 | 0.1905 |
| des | 2 / 2 | 0.9435 | 0.1905 |
| frk | 2 / 2 | 0.9317 | 0.1905 |
| join | 2 / 2 | 0.9502 | 0.1905 |
| aa | 1 / 2 | 0.5356 | 0.1429 |

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)
- record session -> receive request (0.1888)

## Case 4 — Extra action at end

activitySim = 0.7631  (propSim = 0.7441, flSim = 0.7820)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.0952 |
| fin | 2 / 2 | 0.5608 | 0.1905 |
| des | 2 / 2 | 0.9435 | 0.1905 |
| frk | 2 / 2 | 0.9317 | 0.1905 |
| join | 2 / 2 | 0.9502 | 0.1905 |
| aa | 1 / 2 | 0.4938 | 0.1429 |

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)
- save documents -> arrange shipment (0.0984)

## Case 5 — Missing validity decision

activitySim = 0.7855  (propSim = 0.8518, flSim = 0.7193)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1250 |
| fin | 2 / 1 | 0.5800 | 0.1875 |
| des | 2 / 0 | - | - |
| frk | 2 / 2 | 0.6169 | 0.2500 |
| join | 2 / 2 | 0.9502 | 0.2500 |
| aa | 1 / 2 | 0.7014 | 0.1875 |

Categories present in only one diagram (no weight, not penalized): des

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 6 — Parallel activities sequentialized

activitySim = 0.7946  (propSim = 0.8518, flSim = 0.7375)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1429 |
| fin | 2 / 2 | 1.0000 | 0.2857 |
| des | 2 / 2 | 0.8602 | 0.2857 |
| frk | 2 / 0 | - | - |
| join | 2 / 0 | - | - |
| aa | 1 / 3 | 0.3723 | 0.2857 |

Categories present in only one diagram (no weight, not penalized): frk, join

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 7 — Missing action

activitySim = 0.8100  (propSim = 0.8518, flSim = 0.7683)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.1000 |
| fin | 2 / 2 | 0.5400 | 0.2000 |
| des | 2 / 2 | 0.9435 | 0.2000 |
| frk | 2 / 2 | 0.9317 | 0.2000 |
| join | 2 / 2 | 0.7002 | 0.2000 |
| aa | 1 / 1 | 0.7544 | 0.1000 |

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 8 — Extra decision

activitySim = 0.8024  (propSim = 0.8518, flSim = 0.7530)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.6977 | 0.0870 |
| fin | 2 / 3 | 0.6667 | 0.2174 |
| des | 2 / 4 | 0.7588 | 0.2609 |
| frk | 2 / 2 | 0.9317 | 0.1739 |
| join | 2 / 2 | 0.7002 | 0.1739 |
| aa | 1 / 1 | 0.7544 | 0.0870 |

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 9 — Extra fork/join

activitySim = 0.7862  (propSim = 0.8518, flSim = 0.7206)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.0000 | 0.0909 |
| fin | 2 / 2 | 1.0000 | 0.1818 |
| des | 2 / 2 | 0.7407 | 0.1818 |
| frk | 2 / 4 | 0.7154 | 0.2727 |
| join | 2 / 4 | 0.7663 | 0.2727 |
| aa | 1 / 0 | - | - |

Categories present in only one diagram (no weight, not penalized): aa

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)

## Case 10 — Reversed execution order

activitySim = 0.7416  (propSim = 0.8518, flSim = 0.6314)

| category | ref / gen elements | similarity | weight |
|---|---|---|---|
| init | 1 / 1 | 0.3746 | 0.1000 |
| fin | 2 / 2 | 0.5400 | 0.2000 |
| des | 2 / 2 | 0.7686 | 0.2000 |
| frk | 2 / 2 | 0.6169 | 0.2000 |
| join | 2 / 2 | 0.7660 | 0.2000 |
| aa | 1 / 1 | 0.5565 | 0.1000 |

Best-match actions (reference -> generated):

- receive request -> collect request (0.6977)
- validate request -> verify request (0.8110)
- reject request -> reject request (1.0000)
- process payment -> handle payment (0.8020)
- arrange shipment -> schedule shipment (0.7998)
- notify customer -> notify customer (1.0000)

Best-match actions (generated -> reference):

- collect request -> receive request (0.6977)
- verify request -> validate request (0.8110)
- reject request -> reject request (1.0000)
- handle payment -> process payment (0.8020)
- schedule shipment -> arrange shipment (0.7998)
- notify customer -> notify customer (1.0000)
