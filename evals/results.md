# Eval results

| run | prompt | model | accuracy overall | accuracy by category | partial | confident_wrong | avg latency (s) | p95 latency (s) | avg cost per question (paid-tier est.) | avg tokens in/out | sentence_faithful % | wrong-path count |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 | v1 | openai/gpt-oss-20b | 23/37 (62.2%) | allocation: 4/4 (100%); bond_funds: 3/4 (75%); cash: 2/2 (100%); fees: 0/3 (0%); flows: 0/3 (0%); income: 3/5 (60%); realized_gain: 2/2 (100%); returns: 1/4 (25%); unrealized_gain: 0/1 (0%); valuation: 8/9 (89%) | 1 | 0 | 12.001 | 22.340 | $0.000437 | 768.6/851.6 | 13.5% | 1 |
| v2 | v2 | openai/gpt-oss-20b | 32/37 (86.5%) | allocation: 4/4 (100%); bond_funds: 2/4 (50%); cash: 2/2 (100%); fees: 1/3 (33%); flows: 3/3 (100%); income: 5/5 (100%); realized_gain: 2/2 (100%); returns: 3/4 (75%); unrealized_gain: 1/1 (100%); valuation: 9/9 (100%) | 2 | 0 | 11.950 | 22.023 | $0.000529 | 1128.8/936.5 | 8.1% | 0 |

Cost is a paid-tier estimate from configs.yaml prices; blank prices show n/a.
