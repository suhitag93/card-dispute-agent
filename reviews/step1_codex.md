| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [sql/01_schema.sql](/Users/suhitagoswami/Card%20Dispute%20agent/sql/01_schema.sql:7), [step1_load_snowflake.py](/Users/suhitagoswami/Card%20Dispute%20agent/step1_load_snowflake.py:35) | Running the loader recreates all seven data tables, including `DISPUTES` and `GOLDEN_LABELS`, and erases their existing contents. The schema comment says this is intentional, but the loader’s usage text does not warn that rerunning it replaces data. | Add a clear overwrite warning to the loader’s usage/output, or make table replacement an explicit opt-in. |

### Looks good

- The CSVs have the required 50 cardholders, 81 merchants, 3,176 transactions, 60 disputes, and 6 policy documents. Scenario counts match the spec exactly; the split is 45 dev and 15 holdout.
- All expected transaction IDs I checked exist and belong to the disputing cardholder. The scenario construction supports the stated labels: duplicate pairs are same-merchant, same-amount charges; incorrect-amount messages include receipt and charge amounts; fraud cases are explicitly seeded; and refunded cases include matching credits.
- Auto-resolve labels stay within the $200 limit. Late cases route to an analyst, fraud cases route to fraud, and suspicious messages are labeled for analyst or fraud handling.
- The data generator seeds both random sources, and the merchant names are fictional. Generated card numbers use the 411111 test range; I found no embedded credentials or model-controlled SQL in the Step 1 loader.