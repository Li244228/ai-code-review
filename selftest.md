# Evaluation report

- cases: 10 (7 buggy / 3 clean), runs: 1
- **Bug recall**: 100%
- **False-positive rate** (unmatched findings / all findings): 0%
- **Clean-case false alarms** (clean diffs with >=1 finding): 0%
- avg tokens / case: 0, avg latency / case: 0.0s

Last run, per case:

| case | bugs | hit | findings | false pos | tokens |
|---|---|---|---|---|---|
| 01_npe_map_get | 1 | 1 | 1 | 0 | 0 |
| 02_npe_optional_profile | 1 | 1 | 1 | 0 | 0 |
| 03_sec_sql_injection | 1 | 1 | 1 | 0 | 0 |
| 04_sec_hardcoded_secret | 1 | 1 | 1 | 0 | 0 |
| 05_sec_path_traversal | 1 | 1 | 1 | 0 | 0 |
| 06_logic_age_boundary | 1 | 1 | 1 | 0 | 0 |
| 07_logic_inverted_condition | 1 | 1 | 1 | 0 | 0 |
| 08_clean_null_checked | 0 | 0 | 0 | 0 | 0 |
| 09_clean_parameterized_sql | 0 | 0 | 0 | 0 | 0 |
| 10_clean_safe_refactor | 0 | 0 | 0 | 0 | 0 |

> Only 10 samples: treat numbers as a preliminary observation, not a benchmark.
