# Reconciliation and data quality rules

PremiumIQ separates three kinds of finding:

* **Record-level rule violations** (DQ001–DQ027) on a single source row, detected in
  `int_financial_data_quality_violations` and the validated intermediate models.
* **Reconciliation checks** (REC001–REC006, CONTROL, COMMISSION) that compare two
  independently produced totals, in `int_reconciliation_checks`.
* **Legitimate business exceptions** that need no correction but must be visible (DQ023,
  late postings moved to the first open period).

All three land in `mart_financial_quality_exceptions` with rule metadata, the source record
locator, the expected condition, the observed value, the signed variance and a recommended
action. Rule metadata lives in the `dq_rule_catalog` seed, so severity and blocking
behaviour are data, not code.

## Quarantine, not deletion

A record that fails a **blocking** rule is kept in its fact table with `is_trusted = false`
and a `quarantine_reason`. Trusted reporting (premium marts, schedules, billing balances)
reads only trusted rows; the exception marts read everything. Nothing is silently dropped:
REC005 proves that every first-delivered source transaction reaches the fact table.

Term-level failures cascade: when a term fails DQ005 or DQ006, every transaction on it is
quarantined with `PARENT_TERM_INVALID`, because its earning interval is unknown.

## Rule catalog

| rule | name | category | severity | class | blocks trusted | system |
|---|---|---|---|---|:-:|---|
| DQ001 | Duplicate policy transaction delivery | UNIQUENESS | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ002 | Duplicate payment delivery | UNIQUENESS | CRITICAL | DATA_QUALITY_VIOLATION | yes | PMT |
| DQ003 | Policy transaction missing or mismatched policy reference | REFERENTIAL_INTEGRITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ004 | Policy transaction references unknown policy term | REFERENTIAL_INTEGRITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ005 | Invalid policy term effective date | VALIDITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ006 | Policy term expiration on or before effective date | TEMPORAL_CONSISTENCY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ007 | Transaction effective date outside policy term | TEMPORAL_CONSISTENCY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ008 | Cancellation return premium does not match pro-rata calculation | FINANCIAL_INTEGRITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ009 | Reversal missing or unknown original transaction reference | REFERENTIAL_INTEGRITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ010 | Reversal amount does not offset original transaction | FINANCIAL_INTEGRITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ011 | Duplicate billing transaction delivery | UNIQUENESS | HIGH | DATA_QUALITY_VIOLATION | yes | BIL |
| DQ012 | Billing transaction missing or unknown billing account | REFERENTIAL_INTEGRITY | HIGH | DATA_QUALITY_VIOLATION | yes | BIL |
| DQ013 | Payment for unknown billing account | RECONCILIATION | HIGH | ANOMALY_FOR_REVIEW | no | PMT |
| DQ014 | Commission rate differs from rate schedule | FINANCIAL_INTEGRITY | HIGH | RECONCILIATION_DISCREPANCY | no | CMS |
| DQ015 | Commission amount differs from basis times rate | FINANCIAL_INTEGRITY | HIGH | RECONCILIATION_DISCREPANCY | no | CMS |
| DQ016 | Missing commission for commissionable transaction | COMPLETENESS | HIGH | RECONCILIATION_DISCREPANCY | no | CMS |
| DQ017 | Duplicate commission delivery | UNIQUENESS | HIGH | DATA_QUALITY_VIOLATION | yes | CMS |
| DQ018 | Orphaned commission transaction | REFERENTIAL_INTEGRITY | HIGH | RECONCILIATION_DISCREPANCY | no | CMS |
| DQ019 | Invalid payment status | VALIDITY | HIGH | DATA_QUALITY_VIOLATION | yes | PMT |
| DQ020 | Accounting control total variance not explained by known exceptions | RECONCILIATION | CRITICAL | RECONCILIATION_DISCREPANCY | no | GL |
| DQ021 | Invalid written premium amount | VALIDITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ022 | Transaction type inconsistent with sign or term | VALIDITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ023 | Transaction posted to a closed accounting period | PROCESSING_TIMELINESS | LOW | LEGITIMATE_BUSINESS_EXCEPTION | no | PAS |
| DQ024 | Reinstatement premium inconsistent with cancellation | FINANCIAL_INTEGRITY | CRITICAL | DATA_QUALITY_VIOLATION | yes | PAS |
| DQ025 | Payment reversal without a known original payment | REFERENTIAL_INTEGRITY | MEDIUM | ANOMALY_FOR_REVIEW | no | PMT |
| DQ026 | Coverage premiums do not sum to term premium | FINANCIAL_INTEGRITY | MEDIUM | ANOMALY_FOR_REVIEW | no | PAS |
| DQ027 | Commission basis differs from written premium | FINANCIAL_INTEGRITY | HIGH | RECONCILIATION_DISCREPANCY | no | CMS |
| REC001 | Reporting mart written premium differs from transaction fact | RECONCILIATION | CRITICAL | RECONCILIATION_DISCREPANCY | no | WAREHOUSE |
| REC002 | Written premium not equal to earned plus unearned for policy term | RECONCILIATION | CRITICAL | RECONCILIATION_DISCREPANCY | no | WAREHOUSE |
| REC003 | Unearned premium rollforward does not balance | RECONCILIATION | CRITICAL | RECONCILIATION_DISCREPANCY | no | WAREHOUSE |
| REC004 | Billed premium does not equal written premium for completed term | RECONCILIATION | HIGH | RECONCILIATION_DISCREPANCY | no | BIL |
| REC005 | Source to warehouse written premium completeness | RECONCILIATION | CRITICAL | RECONCILIATION_DISCREPANCY | no | WAREHOUSE |
| REC006 | Control total variance explained by quarantined records | RECONCILIATION | MEDIUM | RECONCILIATION_DISCREPANCY | no | GL |

DQ020 and REC001–REC006 are raised by reconciliation checks; the rest are record-level.

## Reconciliation checks

| Family | Compares | Grain | Tolerance |
|---|---|---|---|
| REC005 | first-delivered source written premium vs `fct_policy_transactions` (trusted + quarantined) | accounting period | $0.01 |
| REC001 | trusted fact written premium vs `mart_premium_monthly` | accounting period | $0.01 |
| REC002 | written = earned to date + closing unearned | policy term | $0.01 |
| REC003 | opening UPR + written − earned = closing UPR | perspective × month × product × state | $0.01 |
| REC004 | billed = written premium | policy term whose billing is complete | $0.01 |
| CONTROL | independent control total vs warehouse total | control cell (period × product × state × category) | $0.01 |
| COMMISSION | expected vs recorded commission | policy transaction | $0.01 |

Each check stores expected, actual, variance, explained variance and status:

* **PASS**: `abs(actual − expected) <= tolerance`.
* **EXPLAINED**: the variance is accounted for by records the warehouse already flagged
  (REC006, MEDIUM). The period still shows exceptions outstanding until those records are fixed.
* **FAIL**: an unexplained variance (DQ020 for controls; DQ014–DQ018 / DQ027 for
  commissions). A failure blocks the period from `READY_FOR_REVIEW`.

### How control variances are explained

The independent control totals (`scripts/generate_accounting_controls.py`) are computed in
Python from the **clean** extract, before defects are injected, with a recognition engine
(`premiumiq.premium`) that shares no code with the SQL. They stand in for a general-ledger
premium subledger, a billing subledger, a bank statement and the commission system.

| Category | Explained amount | Basis |
|---|---|---|
| WRITTEN_PREMIUM | −(quarantined transaction amounts), using the commission system's basis when the booked amount is the corrupted value | QUANTIFIED |
| BILLED_PREMIUM | −(quarantined billing amounts) | QUANTIFIED |
| NET_CASH_RECEIPTS | −(settled payments with an invalid status) | QUANTIFIED |
| COMMISSION_EXPENSE | Σ commission reconciliation variances | QUANTIFIED |
| EARNED_PREMIUM, UNEARNED_PREMIUM_RESERVE | whole variance, when the product × state cell has quarantined premium in or before the period | ATTRIBUTED_TO_QUARANTINE |

The last row is a deliberate limitation. A quarantined transaction cannot be scheduled
(its dates or amounts are the defect), so its earned and unearned effect cannot be
quantified. Such cells are marked `explanation_basis = ATTRIBUTED_TO_QUARANTINE` in
`int_accounting_period_controls`. An unrelated earned-premium error in the same cell would
be masked until the quarantined records are corrected. A control cell with **no**
quarantined premium and any variance fails.

## Detection evaluation

`scripts/evaluate_reconciliation.py` compares the exceptions the warehouse reported with
the defect manifest written by the injector. A manifest entry is detected when an exception
has the expected rule, table and source record. Precision is measured per detector rule;
DQ023 and REC006 are excluded because they do not claim a defect.

Result on the default profile (seed 20240101, defect seed 7), from the run that produced
`reports/evaluation_defects.md`:

| category | rule | injected | detected | recall |
|---|---|---:|---:|---:|
| category | rule | injected | detected | recall |
|---|---|---:|---:|---:|
| CONTROL_TOTAL_MISMATCH | DQ020 | 4 | 4 | 1.0 |
| DUPLICATE_BILLING_TRANSACTION | DQ011 | 1243 | 1243 | 1.0 |
| DUPLICATE_COMMISSION | DQ017 | 374 | 374 | 1.0 |
| DUPLICATE_PAYMENT | DQ002 | 1142 | 1142 | 1.0 |
| DUPLICATE_POLICY_TRANSACTION | DQ001 | 388 | 388 | 1.0 |
| ENDORSEMENT_OUTSIDE_TERM | DQ007 | 212 | 212 | 1.0 |
| EXPIRATION_BEFORE_EFFECTIVE | DQ006 | 188 | 188 | 1.0 |
| INCORRECT_CANCELLATION_DATE | DQ008 | 38 | 38 | 1.0 |
| INCORRECT_COMMISSION_AMOUNT | DQ015 | 381 | 381 | 1.0 |
| INCORRECT_COMMISSION_RATE | DQ014 | 385 | 385 | 1.0 |
| INCORRECT_TRANSACTION_CLASSIFICATION | DQ022 | 171 | 171 | 1.0 |
| INVALID_MONETARY_VALUE | DQ021 | 313 | 313 | 1.0 |
| INVALID_PAYMENT_STATUS | DQ019 | 1130 | 1130 | 1.0 |
| INVALID_REVERSAL_AMOUNT | DQ010 | 22 | 22 | 1.0 |
| INVALID_TERM_EFFECTIVE_DATE | DQ005 | 191 | 191 | 1.0 |
| MISSING_BILLING_ACCOUNT | DQ012 | 1110 | 1110 | 1.0 |
| MISSING_COMMISSION | DQ016 | 377 | 377 | 1.0 |
| MISSING_POLICY_REFERENCE | DQ003 | 333 | 333 | 1.0 |
| MISSING_REVERSAL_REFERENCE | DQ009 | 24 | 24 | 1.0 |
| NONEXISTENT_POLICY_TERM | DQ004 | 325 | 325 | 1.0 |
| ORPHANED_COMMISSION | DQ018 | 377 | 377 | 1.0 |
| UNMATCHED_PAYMENT | DQ013 | 1142 | 1142 | 1.0 |

Overall: 9,870 manifest entries, 9,870 detected (recall 1.0); 9,870 detector-rule
exceptions, all true positives (precision 1.0). The same evaluation was rerun with defect
seed 8 (9,879 entries) and with generator seed 99 (10,018 entries), each with recall and
precision of 1.0, and on the small profile (582 entries, 1.0 / 1.0).

**Read these numbers for what they are.** The defects and the rules were written together,
so perfect recall shows the rules are implemented as specified and that injected defects do
not collide with each other. It is not evidence of performance on real data, where defects
are not drawn from a known list. Two collisions found during development were fixed in the
injector rather than tuned away in the rules:

* A renewal term's moved effective date was missed when the neighbouring term of the same
  policy was also corrupted: the renewal-continuity check skips an invalid neighbour. The
  injector now corrupts at most one term per policy, and the limitation is listed in
  [ticket PI-003](tickets/PI-003.md).
* A commission defect was once recorded against a duplicate (`#R2`) delivery instead of the
  original transaction; the manifest now always names the first delivery.

On the clean baseline the same pipeline reports zero detector-rule exceptions, every check
PASS, and 403 DQ023 late postings (LOW, legitimate).
