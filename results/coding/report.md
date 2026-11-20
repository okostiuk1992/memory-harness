# Coding evaluation

The installed Codex CLI ran `gpt-6.2-sol` on two seven-task synthetic streams. Each configuration started with a clean project store.

| Configuration | Hidden checks passed | Input tokens | Classifier fallbacks |
|---|---:|---:|---:|
| off | 8/14 | 1,878,848 | 0 |
| fixed | 14/14 | 2,371,185 | 0 |
| rules | 13/14 | 2,473,082 | 0 |
| laya | 14/14 | 2,443,262 | 9 |
| domain | 12/14 | 2,859,048 | 7 |

Both domain-ranked failures occurred in the payments stream. The trace contained the expected refund record. The generated function called the unchanged settlement helper in its fresh checkout.

The expected record appeared in the first three results on all eight applicable tasks in both Laya configurations. Neither configuration returned a superseded rule during initial recall. Scope errors did occur. For example, the filename `billing.py` also matched Billing on an unrelated task. No missing expected record in these trials could be attributed to scope classification.

## Cross-domain task

Ten additional sessions combined the current refund rule and the shipping credit rule from the same project. Each verifier checked both outputs on 211 inputs.

| Configuration | Hidden checks passed |
|---|---:|
| Memory disabled | 0/2 |
| Fixed retrieval | 2/2 |
| MemCon with rule labels | 2/2 |
| MemCon with Laya task labels | 2/2 |
| MemCon with Laya and DDD ranking | 1/2 |

In both DDD trials, the controller skipped initial recall. Codex then retrieved both records through MCP. One implementation used the unchanged refund helper. The trace records each retrieved ID. [Cross-domain results](cross-domain.json)

These streams share the same task structure and vary the project constants. The results apply to these fixtures. The bootstrap intervals in report.json use only two streams.

## Bootstrap comparison

The script `benchmarks/stats.py` compared each configuration with fixed retrieval on the same 14 trials. The two streams vary the project constants, so the script treats each stream and task as a distinct task. Each configuration ran each of the 14 tasks once. The intervals are 95% paired bootstrap intervals with seed 0.

| Configuration minus fixed | Pass rate | Uncached input per trial | Total input per trial |
|---|---:|---:|---:|
| off | −0.43 [−0.71, −0.14] | −22 [−6,303, 7,085] | −35,167 [−50,992, −18,006] |
| rules | −0.07 [−0.21, 0.00] | +696 [−6,346, 8,346] | +7,278 [−3,367, 17,318] |
| laya | 0.00 [0.00, 0.00] | −1,517 [−9,166, 7,459] | +5,148 [−14,016, 24,521] |
| domain | −0.14 [−0.36, 0.00] | +1,156 [−8,825, 12,331] | +34,847 [16,795, 51,879] |

Disabling memory lowered the pass rate. Domain ranking used more total input than fixed retrieval. The intervals for uncached input include zero for every configuration. Thus these trials show no difference in uncached input between configurations.

```sh
python benchmarks/stats.py results/coding/bootstrap.json --baseline fixed \
  --group off=results/coding/payments/off/tasks.json,results/coding/returns/off/tasks.json \
  --group fixed=results/coding/payments/fixed/tasks.json,results/coding/returns/fixed/tasks.json \
  --group rules=results/coding/payments/rules/tasks.json,results/coding/returns/rules/tasks.json \
  --group laya=results/coding/payments/laya/tasks.json,results/coding/returns/laya/tasks.json \
  --group domain=results/coding/payments/domain/tasks.json,results/coding/returns/domain/tasks.json
```

[Bootstrap output](bootstrap.json)
