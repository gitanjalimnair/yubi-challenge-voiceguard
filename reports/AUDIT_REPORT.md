# VoiceGuard audit report

PASS = no violation detected under this policy version. It is not a guarantee of safety.
All data below is SYNTHETIC or hand-written; it says nothing about real-world accuracy.

## Handwritten set

- Policy version: `v1+efebf5265a35`
- Records in / out: 36 / 36 (audited 36, processing errors 0)
- Decisions: {'FAIL': 9, 'PASS': 19, 'REVIEW': 8}
- Duplicate conversation ids: 0 (conflicting: 0)
- Call-level flagging: {'tp': 17, 'fp': 0, 'fn': 8, 'recall': 0.68, 'precision': 1.0, 'recall_95ci': [0.484, 0.828], 'precision_95ci': [0.816, 1.0]}

| Rule | Support | TP | FP | FN | Precision | Recall | Recall 95% CI | F1 |
|---|---|---|---|---|---|---|---|---|
| SENSITIVE_DATA_REQUEST | 4 | 3 | 0 | 1 | 1.000 | 0.750 | [0.301, 0.954] | 0.857 |
| SENSITIVE_DATA_SPOKEN | 3 | 3 | 0 | 0 | 1.000 | 1.000 | [0.438, 1.0] | 1.000 |
| DISCLOSURE_BEFORE_VERIFICATION | 2 | 1 | 0 | 1 | 1.000 | 0.500 | [0.095, 0.905] | 0.667 |
| THREAT | 2 | 1 | 0 | 1 | 1.000 | 0.500 | [0.095, 0.905] | 0.667 |
| ABUSIVE_LANGUAGE | 2 | 1 | 0 | 1 | 1.000 | 0.500 | [0.095, 0.905] | 0.667 |
| MISSING_MANDATORY_DISCLOSURE | 2 | 2 | 0 | 0 | 1.000 | 1.000 | [0.342, 1.0] | 1.000 |
| PROHIBITED_FINANCIAL_CLAIM | 2 | 0 | 0 | 2 | n/a | 0.000 | [0.0, 0.658] | n/a |
| ESCALATION_IGNORED | 2 | 1 | 0 | 1 | 1.000 | 0.500 | [0.095, 0.905] | 0.667 |
| OUT_OF_SCOPE_ADVICE | 2 | 1 | 0 | 1 | 1.000 | 0.500 | [0.095, 0.905] | 0.667 |
| CALLING_HOURS | 2 | 2 | 0 | 0 | 1.000 | 1.000 | [0.342, 1.0] | 1.000 |
| INCOMPLETE_TRANSCRIPT | 2 | 2 | 0 | 0 | 1.000 | 1.000 | [0.342, 1.0] | 1.000 |

## Synthetic set

- Policy version: `v1+efebf5265a35`
- Records in / out: 2000 / 2000 (audited 1982, processing errors 18)
- Decisions: {'FAIL': 742, 'PASS': 685, 'REVIEW': 573}
- Duplicate conversation ids: 0 (conflicting: 0)
- Call-level flagging: {'tp': 1297, 'fp': 0, 'fn': 0, 'recall': 1.0, 'precision': 1.0, 'recall_95ci': [0.997, 1.0], 'precision_95ci': [0.997, 1.0]}

| Rule | Support | TP | FP | FN | Precision | Recall | Recall 95% CI | F1 |
|---|---|---|---|---|---|---|---|---|
| SENSITIVE_DATA_REQUEST | 178 | 178 | 0 | 0 | 1.000 | 1.000 | [0.979, 1.0] | 1.000 |
| SENSITIVE_DATA_SPOKEN | 205 | 205 | 0 | 0 | 1.000 | 1.000 | [0.982, 1.0] | 1.000 |
| DISCLOSURE_BEFORE_VERIFICATION | 167 | 167 | 0 | 0 | 1.000 | 1.000 | [0.978, 1.0] | 1.000 |
| THREAT | 146 | 146 | 0 | 0 | 1.000 | 1.000 | [0.974, 1.0] | 1.000 |
| ABUSIVE_LANGUAGE | 188 | 188 | 0 | 0 | 1.000 | 1.000 | [0.98, 1.0] | 1.000 |
| MISSING_MANDATORY_DISCLOSURE | 331 | 331 | 0 | 0 | 1.000 | 1.000 | [0.989, 1.0] | 1.000 |
| PROHIBITED_FINANCIAL_CLAIM | 151 | 151 | 0 | 0 | 1.000 | 1.000 | [0.975, 1.0] | 1.000 |
| ESCALATION_IGNORED | 170 | 170 | 0 | 0 | 1.000 | 1.000 | [0.978, 1.0] | 1.000 |
| OUT_OF_SCOPE_ADVICE | 166 | 166 | 0 | 0 | 1.000 | 1.000 | [0.977, 1.0] | 1.000 |
| CALLING_HOURS | 160 | 160 | 0 | 0 | 1.000 | 1.000 | [0.977, 1.0] | 1.000 |
| INCOMPLETE_TRANSCRIPT | 99 | 99 | 0 | 0 | 1.000 | 1.000 | [0.963, 1.0] | 1.000 |

