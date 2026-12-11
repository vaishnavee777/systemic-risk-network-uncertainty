# Assumptions register

Parameters live in `config/default.yaml`. Every assumption is listed with its reason and how it is tested, separating what has been done from what is only planned.

| ID | Assumption | Value | Why | Test |
| --- | --- | --- | --- | --- |
| A1 | One reporting date for all banks | 2025-12-31 | One consistent year-end | Banks without that date are excluded, not filled from another date |
| A2 | Unit of analysis is the FDIC-insured charter (Call Report) | n/a | Consistent public bank-level source | Stated limitation |
| A3 | Selection: top 25 charters by total assets, largest charter per holding company (RSSDHCR), charters with no equity dropped | N = 25 | Transparent, reproducible, size-based | Full log in `data/processed/selection_log.csv`; robustness runs with N = 20 and N = 30 are planned, not done |
| A4 | Main buffer = Tier 1 - leverage_minimum x leverage exposure (distress = falling below the regulatory minimum) | leverage_minimum = 0.04 | Ties distress to the regulatory threshold, not to insolvency | Done: total equity as the buffer in the calibration check. Planned, not done: E1 and E2 with that buffer |
| A5 | Share of FREPO / FREPP treated as interbank | theta = 0.5 | FREPO / FREPP include non-bank repo and are mostly collateralised | Done: theta = 0.25, 0.5 and 1.0 in the calibration check (how often and how far shocks spread). Planned, not done: sensitivity of DI, rankings and centrality (E1) to theta |
| A6 | Recovery rate on claims of a distressed bank | R = 0.4 | No public data on recovery for these claims | Done: R = 0, 0.4 and 0.8 in the calibration check (how often and how far shocks spread). Planned, not done: sensitivity of DI, rankings and centrality (E1) to R |
| A7 | Matrix convention | E[i, j] = amount bank i is owed by bank j | Fixed for the whole project | Done: unit tests exist in `tests/test_core.py` |
| A8 | Link density of the random, hub and community networks | density = 0.2 | Bilateral links are not observed | Planned, not done: sensitivity sweep over density |
| A9 | Community structure | n_communities = 3, within/between ratio = 8, random balanced groups | Stylised segmented market | Planned, not done: sensitivity runs over the number of communities, the within/between ratio and the seed |
| A10 | Rest-of-system node that never fails; size = external_base x mean of total interbank lending and borrowing, plus the lending/borrowing gap on the short side | external_base = 0.05 | The 25-bank sample is not closed | Done: extra growth needed to fit sparse networks is reported, and E1 was rerun with the same external growth in all topologies. Planned, not done: sweep over external_base |
