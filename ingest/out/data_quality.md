# Data quality report

Synthetic data for Contoh Hartanah Sdn Bhd.

## Rows by source

| Source | Rows | Clean | Quarantined | Labels normalised | Dates reformatted | Duplicate groups | Duplicate rows |
|---|---|---|---|---|---|---|---|
| units.csv | 620 | 620 | 0 | 0 | 0 | 0 | 0 |
| residents.csv | 763 | 763 | 0 | 112 | 0 | 0 | 0 |
| ledger_CEM.csv | 4625 | 4389 | 236 | 314 | 34 | 90 | 180 |
| ledger_MER.csv | 7067 | 6706 | 361 | 480 | 51 | 137 | 274 |
| ledger_SER.csv | 1971 | 1871 | 100 | 134 | 14 | 38 | 76 |

## Quarantine reasons

| Source | Reason | Rows |
|---|---|---|
| ledger_CEM.csv | invalid date | 68 |
| ledger_CEM.csv | missing amount | 45 |
| ledger_CEM.csv | missing date | 33 |
| ledger_CEM.csv | negative amount | 45 |
| ledger_CEM.csv | unknown unit | 45 |
| ledger_MER.csv | invalid date | 104 |
| ledger_MER.csv | missing amount | 69 |
| ledger_MER.csv | missing date | 51 |
| ledger_MER.csv | negative amount | 68 |
| ledger_MER.csv | unknown unit | 69 |
| ledger_SER.csv | invalid date | 29 |
| ledger_SER.csv | missing amount | 19 |
| ledger_SER.csv | missing date | 14 |
| ledger_SER.csv | negative amount | 19 |
| ledger_SER.csv | unknown unit | 19 |

## Residents linked to more than one building

- R0030
- R0138
- R0344
