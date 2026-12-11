# Data sources

Every OBSERVED value in this project comes from a source listed here. Raw files in `data/raw/` are saved exactly as downloaded and are never edited.

## 1. FDIC BankFind Suite API (primary)

| Item | Detail |
| --- | --- |
| Endpoint | `https://api.fdic.gov/banks/financials` |
| Query | `filters=REPDTE:20251231`, `limit=10000`, `offset=0`, `sort_by=CERT`, `format=json` (exact URL below) |
| Accessed | First pull 2026-12-11 09:57 UTC (used to build `banks.csv`); raw files saved here downloaded again 2026-12-11 10:47 UTC |
| FDIC index | `risview_20261119164126` (created 2026-11-19), as reported in the response metadata |
| Rows returned | 4,411 institutions with a 2025-12-31 Call Report |
| API key | None required |
| Field definitions | `https://api.fdic.gov/banks/docs/risview_properties.yaml`, saved as `data/raw/fdic_risview_properties_accessed20261211.yaml` |
| Raw file | `data/raw/fdic_financials_20251231_page1_accessed20261211.json` |
| Manifest | `data/raw/fdic_financials_20251231_manifest_accessed20261211.json` (URLs, access times, SHA-256) |

### Exact URLs (accessed 2026-12-11)

Financial data:

```
https://api.fdic.gov/banks/financials?filters=REPDTE%3A20251231&fields=CERT%2CNAME%2CREPDTE%2CBKCLASS%2CSTALP%2CRSSDHCR%2CNAMEHCR%2CASSET%2CLIAB%2CEQ%2CDEP%2CRBCT1J%2CRBC1AAJ%2CRBCRWAJ%2CRWAJ%2CFREPO%2CFREPP&sort_by=CERT&sort_order=ASC&limit=10000&offset=0&format=json
```

Field definitions:

```
https://api.fdic.gov/banks/docs/risview_properties.yaml
```

### Re-download check (2026-12-11)

The raw files from the first pull were not present in this copy of the project, so both FDIC files were downloaded again and saved byte for byte as returned. The response reports the same index (`risview_20261119164126`) and the same 4,411 rows. The table rebuilt from the new download into a temporary file is byte-identical to `data/processed/banks.csv` (25 rows x 23 columns, 575 values, 0 differences). `banks.csv` was not rewritten.

### Fields used

| FDIC code | FDIC title (from the definitions file) | Column in banks.csv | Unit in banks.csv |
| --- | --- | --- | --- |
| CERT | FDIC Certificate # | cert | id |
| NAME | Institution name | name | text |
| REPDTE | Report Date | report_date | YYYYMMDD |
| BKCLASS | Institution class | charter_class | code |
| STALP | FIPS state alpha code | state | code |
| RSSDHCR | RSSDID - High Regulatory Holder | holding_co_rssd | id |
| NAMEHCR | Bank Holding Company (Regulatory Top Holder) | holding_co_name | text |
| ASSET | Total assets | total_assets_bn | USD billions |
| LIAB | Total liabilities | total_liabilities_bn | USD billions |
| EQ | Equity capital | equity_bn | USD billions |
| DEP | Total deposits | deposits_bn | USD billions |
| RBCT1J | Tier 1 RBC adjusted LLR - PCA (Tier 1 capital) | tier1_capital_bn | USD billions |
| RBC1AAJ | Leverage ratio - PCA | tier1_leverage_ratio_pct | percent |
| RBCRWAJ | Total RBC ratio - PCA | total_rbc_ratio_pct | percent |
| RWAJ | RWA - adjust - PCA - T1 & CET1 ratio (risk-weighted assets) | risk_weighted_assets_bn | USD billions |
| FREPO | Fed funds & repos sold | ff_repo_sold_bn | USD billions |
| FREPP | Fed funds & repos purchased | ff_repo_purchased_bn | USD billions |

### Units

FDIC dollar fields are reported in **thousands of US dollars**. The definitions file does not state the unit. It is confirmed by the cross-check below: JPMorgan Chase Bank's ASSET of 3,752,662,000 (thousands) matches the Federal Reserve's 3,752,662 (millions). We divide by 1,000,000 to get USD billions.

## 2. Federal Reserve, Large Commercial Banks release (cross-check)

| Item | Detail |
| --- | --- |
| URL | `https://www.federalreserve.gov/releases/lbr/20251231/default.htm` |
| Data as of | 2025-12-31 (posted 2026-03-27) |
| Accessed | 2026-12-11; page saved here downloaded again 2026-12-11 10:50 UTC |
| Raw file | `data/raw/fed_lbr_20251231.htm` |
| Result | `data/processed/crosscheck_fed_lbr.csv` (unchanged when rerun on the new download) |

All 24 selected commercial banks match the Fed list exactly on consolidated assets (to the USD million). The differences are both explained by our rules:
- **Morgan Stanley Bank NA** (Fed rank 14) is dropped because Morgan Stanley's larger charter, Morgan Stanley Private Bank NA, is kept (one charter per holding company).
- **Charles Schwab Bank SSB** is in our list but not on the Fed's commercial-bank list, because it is a state savings bank. We include all FDIC-insured charters. As a result, Regions Bank (Fed rank 26) falls just outside our top 25.

## Caveats

1. **FREPO and FREPP are an upper-bound proxy for interbank exposure.** They combine federal funds with repurchase agreements. Repo counterparties include non-banks (for example money market funds and dealers), and repos are mostly collateralised, so the loss if a counterparty fails is much smaller than the face value. The ASSUMED share `theta` in `config/default.yaml` sets how much is treated as interbank.
2. **FREPO and FREPP do not identify counterparties.** No public source used here gives bank-to-bank exposures by name. The bilateral matrix E is therefore SYNTHETIC.
3. **The sample is not closed.** Across the 25 banks, FREPO sums to USD 661.3 bn and FREPP to USD 382.8 bn. Nine banks report zero FREPO and three report zero FREPP. Balancing the totals is a modelling step, handled in Module 3.
4. **Leverage exposure is derived, not reported.** It equals Tier 1 / (leverage ratio / 100). The PCA leverage ratio's denominator is average total consolidated assets for the quarter, not the supplementary leverage exposure used for the largest banks.
5. **Bank level, not group level.** Call Reports cover the insured bank only, not its holding company or non-bank affiliates.
6. **Excluded for missing equity.** 17 charters report no equity. All are US offices of foreign banks (9 in FDIC class OI, insured US branches; 8 in class NC). Branches do not hold separate equity capital. None of them would rank in the top 25 by assets.
7. **Point in time.** The FDIC can revise past filings. A rerun with `--refresh` may give slightly different values. The index name above identifies the snapshot used here.
