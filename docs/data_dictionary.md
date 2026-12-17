# Data dictionary

Generated from the dbt manifest by `scripts/generate_data_dictionary.py`; edit the
model YAML, not this file. All data is synthetic.

Contents: [Staging](#staging) · [Intermediate](#intermediate) · [Dimensions](#dimensions) · [Facts](#facts) · [Premium marts](#premium-marts) · [Billing marts](#billing-marts) · [Commission marts](#commission-marts) · [Accounting marts](#accounting-marts)

See [the entity relationship diagram](architecture.md#entity-relationships) for how
the dimensional models join.

## Staging

### `stg_accounting_control_totals`

*view* · `models/staging/stg_accounting_control_totals.sql`

Grain: one row per independent control total (accounting period x product x reporting entity x control category). Produced outside the warehouse.

| column | description | tests |
|---|---|---|
| `control_id` | Control identifier. | not_null |
| `accounting_period` | First day of the accounting month. |  |
| `product_code` | Product or ALL. |  |
| `reporting_entity` | State or ALL. |  |
| `control_category` | WRITTEN_PREMIUM, EARNED_PREMIUM, UNEARNED_PREMIUM_RESERVE, BILLED_PREMIUM, NET_CASH_RECEIPTS or COMMISSION_EXPENSE. | accepted_values |
| `control_amount` | Control amount, NUMERIC(18,2). |  |
| `control_source` | System that produced the control. |  |
| `posting_status` | FINAL for closed periods, PRELIMINARY otherwise. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_agencies`

*view* · `models/staging/stg_agencies.sql`

Grain: one row per delivered agency record. Agency management system.

| column | description | tests |
|---|---|---|
| `agency_id` | Agency identifier. | not_null |
| `agency_name` | Synthetic agency name. |  |
| `state_code` | Two-letter state of the agency. |  |
| `appointment_date` | Date the agency was appointed. |  |
| `agency_status` | ACTIVE or TERMINATED. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_billing_transactions`

*view* · `models/staging/stg_billing_transactions.sql`

Grain: one row per delivered billing transaction. Charges positive, credits negative.

| column | description | tests |
|---|---|---|
| `billing_transaction_id` | Billing transaction identifier. | not_null |
| `policy_term_id` | Term billed. |  |
| `billing_account_id` | Billing account. |  |
| `billing_transaction_type` | PAID_IN_FULL_INVOICE, INSTALLMENT_INVOICE, ENDORSEMENT_ADJUSTMENT, REVERSAL_ADJUSTMENT, CANCELLATION_ADJUSTMENT or REINSTATEMENT_INVOICE. |  |
| `billing_date` | Date billed. |  |
| `due_date` | Payment due date. |  |
| `billing_amount` | Signed billed amount. |  |
| `billing_status` | ISSUED. |  |
| `related_policy_transaction_id` | Policy transaction that generated the billing. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_commission_transactions`

*view* · `models/staging/stg_commission_transactions.sql`

Grain: one row per delivered commission record. Chargebacks are negative.

| column | description | tests |
|---|---|---|
| `commission_transaction_id` | Commission record identifier. | not_null |
| `agency_id` | Agency paid. |  |
| `policy_term_id` | Term. |  |
| `policy_transaction_id` | Policy transaction the commission is based on. |  |
| `commission_rate` | Rate applied, NUMERIC(9,4). |  |
| `commission_basis_amount` | Signed written premium used as the basis. |  |
| `commission_amount` | Signed commission. |  |
| `commission_transaction_type` | Commission type mirroring the policy transaction type. |  |
| `posting_date` | Date booked in the commission system. |  |
| `commission_payment_status` | PAID or UNPAID (UNPAID is commission payable). |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_customers`

*view* · `models/staging/stg_customers.sql`

Grain: one row per delivered customer record. All attributes are synthetic (Faker).

| column | description | tests |
|---|---|---|
| `customer_id` | Customer identifier. | not_null |
| `customer_created_date` | Date the customer record was created. |  |
| `first_name` | Synthetic first name. |  |
| `last_name` | Synthetic last name. |  |
| `birth_date` | Synthetic birth date. |  |
| `postal_code` | Synthetic postal code. |  |
| `state_code` | Two-letter state. |  |
| `customer_status` | ACTIVE when any policy is in force or pending at the extract date. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_payments`

*view* · `models/staging/stg_payments.sql`

Grain: one row per delivered payment processor record. Receipts positive; payment reversals (returned items) and refunds negative.

| column | description | tests |
|---|---|---|
| `payment_id` | Payment identifier. | not_null |
| `billing_account_id` | Account the remittance was applied to. |  |
| `policy_term_id` | Term the payment relates to, when known. |  |
| `payment_transaction_type` | PAYMENT, REVERSAL or REFUND. |  |
| `payment_date` | Date the customer paid or the refund was issued. |  |
| `accounting_posting_date` | Date the cash posted (settlement). |  |
| `payment_amount` | Signed cash amount. |  |
| `payment_method` | ACH, CARD or CHECK. |  |
| `payment_status` | SETTLED, PENDING or FAILED. Only SETTLED is cash. | accepted_values |
| `processor_reference` | Processor transaction reference. |  |
| `reversal_of_payment_id` | For a REVERSAL, the payment returned. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_policies`

*view* · `models/staging/stg_policies.sql`

Grain: one row per delivered policy header. One billing account per policy.

| column | description | tests |
|---|---|---|
| `policy_id` | Policy identifier. | not_null |
| `customer_id` | Policyholder. |  |
| `agency_id` | Writing agency. |  |
| `billing_account_id` | Billing account that invoices the policy. |  |
| `product_code` | PERSONAL_AUTO or HOMEOWNERS. | accepted_values |
| `state_code` | Rating state. |  |
| `original_issue_date` | Effective date of the first term. |  |
| `policy_status` | Status of the latest term at the extract date. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_policy_coverages`

*view* · `models/staging/stg_policy_coverages.sql`

Grain: one row per delivered coverage as rated at term inception.

| column | description | tests |
|---|---|---|
| `coverage_id` | Coverage identifier. | not_null |
| `policy_term_id` | Parent term. |  |
| `coverage_type` | Coverage code. |  |
| `coverage_limit` | Limit of insurance (0 where not applicable). |  |
| `deductible` | Deductible (0 where not applicable). |  |
| `coverage_premium` | Share of the original term premium; sums to the term premium. |  |
| `effective_date` | Coverage start (inclusive). |  |
| `expiration_date` | Coverage end (exclusive). |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_policy_terms`

*view* · `models/staging/stg_policy_terms.sql`

Grain: one row per delivered policy term. A renewal creates a new term; history is never overwritten.

| column | description | tests |
|---|---|---|
| `policy_term_id` | Policy term identifier. | not_null |
| `policy_id` | Parent policy. |  |
| `term_number` | 1 for new business, 2+ for renewals. |  |
| `effective_date` | Coverage start (inclusive). |  |
| `expiration_date` | Coverage end (exclusive). |  |
| `original_term_premium` | Term premium at issue or renewal, before endorsements. |  |
| `billing_plan` | PAID_IN_FULL or MONTHLY_INSTALLMENT. |  |
| `is_renewal` | True when the term is a renewal. |  |
| `term_status` | IN_FORCE, EXPIRED, CANCELLED or PENDING_EFFECTIVE at the extract date. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |

### `stg_policy_transactions`

*view* · `models/staging/stg_policy_transactions.sql`

Grain: one row per delivered policy transaction row. Signed written premium: new business, renewal, reinstatement >= 0; cancellation <= 0; endorsements either sign; reversals carry the negative of the transaction they offset.

| column | description | tests |
|---|---|---|
| `transaction_id` | Policy transaction identifier. | not_null |
| `policy_id` | Policy reference. |  |
| `policy_term_id` | Policy term reference. |  |
| `transaction_type` | NEW_BUSINESS, RENEWAL, ENDORSEMENT, CANCELLATION, REINSTATEMENT or REVERSAL. | accepted_values |
| `transaction_effective_date` | When the coverage change takes effect. |  |
| `processed_at` | When the policy system recorded the transaction. |  |
| `processed_date` | Date part of processed_at. |  |
| `accounting_posting_date` | Posting date supplied by the source; may be back-dated for late transactions. |  |
| `written_premium_amount` | Signed written premium, NUMERIC(18,2). |  |
| `transaction_status` | POSTED. |  |
| `previous_transaction_id` | For a replacement endorsement, the transaction it replaces. |  |
| `reversal_of_transaction_id` | For a REVERSAL, the transaction it offsets. |  |
| `source_system` | Code of the originating system. |  |
| `source_record_id` | Row-level locator from the source extract; unique per delivered row. | not_null, unique |
| `batch_id` | Extract batch identifier. |  |
| `ingested_at` | Load timestamp added by the ingestion pipeline. |  |
| `delivery_sequence` | 1 for the first delivery of the business key; 2+ for re-deliveries (duplicates). |  |


## Intermediate

### `int_accounting_period_controls`

*table* · `models/intermediate/int_accounting_period_controls.sql`

Grain: one row per independent control total. Compares the control to the warehouse total for the same cell, subtracts variance explained by records the warehouse already flagged, and sets PASS / EXPLAINED / FAIL.

| column | description | tests |
|---|---|---|
| `control_id` | Primary key. | not_null, unique |
| `warehouse_amount` | Warehouse total for the control cell. |  |
| `variance_amount` | warehouse - control. |  |
| `explained_variance_amount` | Portion of the variance attributable to already-flagged records. |  |
| `unexplained_variance_amount` | variance - explained (0 when the variance is attributed to quarantine). |  |
| `explanation_basis` | QUANTIFIED when the explained amount is computed from flagged records; ATTRIBUTED_TO_QUARANTINE for earned / unearned cells with quarantined premium, where the effect cannot be quantified and the whole variance is attributed. | accepted_values |
| `control_status` | PASS, EXPLAINED or FAIL. |  |

### `int_billing_account_activity`

*table* · `models/intermediate/int_billing_account_activity.sql`

Grain: one row per billing account per month with trusted billing or allocated cash activity (sparse). Running balance = billed - allocated net cash.

| column | description | tests |
|---|---|---|
| `billing_account_id` | Billing account. | not_null |
| `activity_month` | Month of activity. |  |
| `billed_amount` | Net billed (charges + credits). |  |
| `net_cash_amount` | Receipts + payment reversals + refunds (signed). |  |
| `closing_balance_amount` | Cumulative billed - cumulative net cash through the month. |  |

### `int_commission_expected`

*table* · `models/intermediate/int_commission_expected.sql`

Grain: one row per trusted policy transaction. Expected commission = round(written premium x rate, 2) with the rate in force at the term effective date for the product and business type.

| column | description | tests |
|---|---|---|
| `transaction_id` | Primary key. | not_null, unique |
| `expected_commission_rate` | Historical schedule rate. |  |
| `expected_commission_amount` | Signed expected commission (cancellations are chargebacks). |  |
| `expected_posting_month` | Month the commission system is expected to book it. |  |

### `int_commission_reconciliation`

*table* · `models/intermediate/int_commission_reconciliation.sql`

Grain: one row per policy transaction id appearing in expected or recorded commissions. Recorded commissions are aggregated per transaction before the join, preventing fan-out.

| column | description | tests |
|---|---|---|
| `policy_transaction_id` | Primary key. | not_null, unique |
| `commission_variance_amount` | recorded - expected. |  |
| `reconciliation_status` | MATCHED, RATE_MISMATCH, AMOUNT_MISMATCH, BASIS_MISMATCH, MISSING_COMMISSION, ORPHANED_COMMISSION or RELATED_TRANSACTION_QUARANTINED. | accepted_values |

### `int_coverage_event_checks`

*table* · `models/intermediate/int_coverage_event_checks.sql`

Grain: one row per valid CANCELLATION or REINSTATEMENT transaction. Recomputes the pro-rata return premium (cancellation) or restored premium (reinstatement) from the term's validated premium layers and compares it to the booked amount (DQ008 / DQ024).

| column | description | tests |
|---|---|---|
| `transaction_id` | Primary key. | not_null, unique |
| `booked_amount` | Written premium booked by the policy system. |  |
| `expected_amount` | -sum(layer - cumulative(layer, c)) for cancellations; +sum(layer - cumulative(layer, r)) for reinstatements. |  |
| `variance_amount` | booked - expected. |  |
| `is_premium_mismatch` | abs(variance) above the reconciliation tolerance. |  |

### `int_financial_data_quality_violations`

*table* · `models/intermediate/int_financial_data_quality_violations.sql`

Grain: one row per (rule, source record) violation from record-level rules DQ001-DQ027. Rule metadata comes from the dq_rule_catalog seed.

| column | description | tests |
|---|---|---|
| `violation_id` | Primary key. | not_null, unique |
| `rule_id` | Rule identifier. | relationships |
| `source_record_id` | Source row that violated the rule (traceability). |  |
| `financial_impact` | Signed amount affected, when calculable. |  |

### `int_payment_reconciliation`

*table* · `models/intermediate/int_payment_reconciliation.sql`

Grain: one row per delivered payment row. Classifies each record as MATCHED, UNMATCHED_ACCOUNT, NOT_SETTLED, INVALID_STATUS or DUPLICATE and derives recognized (cash), allocated (applied to an account) and unallocated cash.

| column | description | tests |
|---|---|---|
| `source_record_id` | Primary key (row-level). | not_null, unique |
| `reconciliation_status` | Cash classification. | accepted_values |
| `recognized_cash_amount` | Signed cash for first-delivery SETTLED rows with valid status. |  |
| `allocated_cash_amount` | Recognized cash applied to a known billing account. |  |
| `unallocated_cash_amount` | Recognized cash for an unknown billing account (held in suspense). |  |

### `int_policy_coverage_periods`

*table* · `models/intermediate/int_policy_coverage_periods.sql`

Grain: one row per continuous coverage segment of a valid term. Cancellation ends segment 1; reinstatement opens segment 2. Intervals are [start, end).

| column | description | tests |
|---|---|---|
| `coverage_segment_id` | Primary key. | not_null, unique |
| `policy_term_id` | Term. | relationships |
| `segment_number` | 1 or 2. |  |
| `segment_start` | Inclusive start. |  |
| `segment_end` | Exclusive end. |  |
| `segment_end_reason` | CANCELLATION or EXPIRATION. |  |
| `covered_days` | Days in the segment. |  |

### `int_policy_term_monthly_premium`

*table* · `models/intermediate/int_policy_term_monthly_premium.sql`

Grain: one row per policy term per reporting month (through the as-of month) with activity or a non-zero unearned balance. Written, earned and unearned premium in integer cents for the ACCOUNTING_AS_OF and EFFECTIVE_DATE perspectives. Earned and unearned are both read from the schedule.

| column | description | tests |
|---|---|---|
| `policy_term_id` | Term. | not_null |
| `reporting_month` | Reporting month. |  |
| `written_as_of_cents` | Trusted written premium booked in the accounting period. |  |
| `earned_as_of_cents` | Allocations recognized in greatest(accounting period, allocation month). |  |
| `unearned_as_of_cents` | Allocations booked by the month whose allocation month is later. |  |
| `written_effective_cents` | Trusted written premium by effective month. |  |
| `earned_effective_cents` | Allocations by allocation month. |  |
| `unearned_effective_cents` | Allocations effective by the month whose allocation month is later. |  |

### `int_policy_terms_validated`

*table* · `models/intermediate/int_policy_terms_validated.sql`

Grain: one row per policy term (first delivery). Resolves product, state, agency and billing account from the policy and validates term dates (effective date before issue date, non-contiguous renewal, expiration on or before effective) and coverage premium totals.

| column | description | tests |
|---|---|---|
| `policy_term_id` | Primary key. | not_null, unique |
| `policy_id` | Parent policy. |  |
| `business_type` | NEW_BUSINESS for term 1, RENEWAL otherwise; drives commission rates. |  |
| `term_days` | Days in [effective_date, expiration_date). |  |
| `is_invalid_effective_date` | Rule DQ005. Blocks all transactions on the term. |  |
| `is_invalid_term_period` | Rule DQ006. Blocks all transactions on the term. |  |
| `is_coverage_premium_mismatch` | Rule DQ026 (review only). |  |

### `int_policy_transaction_reversals`

*table* · `models/intermediate/int_policy_transaction_reversals.sql`

Grain: one row per REVERSAL transaction (first delivery), paired with the transaction it offsets. A valid reversal references an existing transaction on the same term and effective date, for exactly the negative amount, once.

| column | description | tests |
|---|---|---|
| `reversal_transaction_id` | Primary key. | not_null, unique |
| `original_transaction_id` | Transaction being reversed. |  |
| `is_missing_reference` | Reversal has no reference (DQ009). |  |
| `is_unknown_original` | Referenced transaction does not exist (DQ009). |  |
| `is_amount_mismatch` | Reversal amount is not the negative of the original (DQ010). |  |
| `is_attribute_mismatch` | Different term or effective date than the original (DQ010). |  |
| `is_multiple_reversal` | Original reversed more than once (DQ010). |  |

### `int_policy_transactions_validated`

*table* · `models/intermediate/int_policy_transactions_validated.sql`

Grain: one row per delivered policy transaction row, duplicates included. Applies record-level rules, sets quarantine_reason for failing rows (nothing is dropped) and assigns the accounting period: the posting month, moved forward to the first period still open on the processing date.

| column | description | tests |
|---|---|---|
| `source_record_id` | Primary key (row-level). | not_null, unique |
| `transaction_id` | Business key; repeated for duplicate deliveries. |  |
| `accounting_period` | greatest(posting month, first period open on the processing date). |  |
| `posting_month` | Month of the source accounting_posting_date. |  |
| `effective_month` | Month of the transaction effective date. |  |
| `is_posted_to_closed_period` | Posting month was closed when processed (DQ023, legitimate, not quarantined). |  |
| `quarantine_reason` | First failing blocking rule; null when the record passed. | accepted_values |

### `int_premium_allocation_components`

*table* · `models/intermediate/int_premium_allocation_components.sql`

Grain: one row per (booking transaction, premium layer). Layers are trusted NEW_BUSINESS, RENEWAL, ENDORSEMENT and REVERSAL transactions earned over [effective date, term expiration). A cancellation adds a sign -1 component over [cancellation date, layer end) for each earlier layer; a reinstatement adds a sign +1 component over [reinstatement date, layer end).

| column | description | tests |
|---|---|---|
| `allocation_component_id` | Primary key (hash of source and layer transaction). | not_null, unique |
| `source_transaction_id` | Transaction that books the component. |  |
| `layer_transaction_id` | Premium layer whose allocation is used. |  |
| `layer_amount_cents` | Layer premium in integer cents. |  |
| `layer_total_days` | Days in the layer interval (denominator of the daily pro-rata rate). |  |
| `allocation_sign` | +1 or -1. |  |
| `component_start` | Inclusive start of the component. |  |
| `component_end` | Exclusive end of the component. |  |
| `known_month_as_of` | Accounting period of the booking transaction. |  |
| `known_month_effective` | Effective month of the booking transaction. |  |

### `int_premium_recognition_schedule`

*table* · `models/intermediate/int_premium_recognition_schedule.sql`

Grain: one row per allocation component per overlapping calendar month. allocated_cents = sign * (cumulative(slice_end) - cumulative(slice_start)) with cumulative() the layer's daily pro-rata allocation in integer cents, rounded half away from zero. Monthly interval overlap, not daily expansion.

| column | description | tests |
|---|---|---|
| `allocation_component_id` | Component. | not_null |
| `allocation_month` | Calendar month of the slice. |  |
| `slice_start` | Inclusive start of the slice within the month. |  |
| `slice_end` | Exclusive end of the slice within the month. |  |
| `covered_days` | Days in the slice. |  |
| `allocated_cents` | Signed premium allocated to the slice, integer cents. |  |

### `int_reconciliation_checks`

*table* · `models/intermediate/int_reconciliation_checks.sql`

Grain: one row per executed reconciliation check (families REC001-REC005, CONTROL, COMMISSION) with expected, actual, variance, tolerance and status.

| column | description | tests |
|---|---|---|
| `check_id` | Primary key. | not_null, unique |
| `check_family` | Check family. |  |
| `check_status` | PASS, EXPLAINED or FAIL. | accepted_values |


## Dimensions

### `dim_accounting_period`

*table* · `models/marts/dimensions/dim_accounting_period.sql`

Grain: one row per accounting month. Month M closes at the end of day `period_close_day` of month M+1 (simulated close calendar).

| column | description | tests |
|---|---|---|
| `accounting_period` | Primary key (first day of the month). | not_null, unique |
| `period_end_date` | Last day of the month. |  |
| `close_date` | Simulated close date. |  |
| `days_in_period` | Days in the month. |  |
| `is_period_ended` | Month ended on or before the data as-of date. |  |
| `is_close_date_passed` | Close date on or before the data as-of date. |  |
| `is_reportable` | Month on or before the as-of month. |  |

### `dim_agency`

*table* · `models/marts/dimensions/dim_agency.sql`

Grain: one row per agency.

| column | description | tests |
|---|---|---|
| `agency_id` | Primary key. | not_null, unique |
| `agency_name` | Synthetic agency name. |  |
| `state_code` | State. |  |
| `appointment_date` | Appointment date. |  |
| `agency_status` | ACTIVE or TERMINATED. |  |

### `dim_customer`

*table* · `models/marts/dimensions/dim_customer.sql`

Grain: one row per customer. Synthetic attributes only.

| column | description | tests |
|---|---|---|
| `customer_id` | Primary key. | not_null, unique |
| `first_name` | Synthetic first name. |  |
| `last_name` | Synthetic last name. |  |
| `birth_date` | Synthetic birth date. |  |
| `postal_code` | Synthetic postal code. |  |
| `state_code` | State. |  |
| `customer_created_date` | Customer creation date. |  |
| `customer_status` | ACTIVE or INACTIVE. |  |
| `policy_count` | Policies held. |  |
| `is_bundled` | Holds both auto and homeowners. |  |

### `dim_date`

*table* · `models/marts/dimensions/dim_date.sql`

Grain: one row per calendar day in the configured spine.

| column | description | tests |
|---|---|---|
| `date_day` | Primary key. | not_null, unique |
| `month_start` | First day of the month. |  |
| `calendar_year` | Year. |  |
| `calendar_month` | Month number. |  |
| `day_of_month` | Day number. |  |
| `days_in_month` | Days in the month (29 for February in leap years). |  |
| `is_leap_year` | Gregorian leap year flag. |  |

### `dim_insurance_product`

*table* · `models/marts/dimensions/dim_insurance_product.sql`

Grain: one row per product (seed).

| column | description | tests |
|---|---|---|
| `product_code` | Primary key. | not_null, unique |
| `product_name` | Display name. |  |
| `line_of_business` | Line of business. |  |
| `allowed_term_months` | Pipe-separated allowed term lengths. |  |

### `dim_policy`

*table* · `models/marts/dimensions/dim_policy.sql`

Grain: one row per policy.

| column | description | tests |
|---|---|---|
| `policy_id` | Primary key. | not_null, unique |
| `customer_id` | Policyholder. | relationships |
| `agency_id` | Writing agency. | relationships |
| `billing_account_id` | Billing account (one per policy). | unique |
| `product_code` | Product. | relationships |
| `state_code` | State. |  |
| `original_issue_date` | First term effective date. |  |
| `policy_status` | Status of the latest term. |  |
| `term_count` | Number of terms. |  |
| `first_term_effective_date` | Earliest term effective date. |  |
| `last_term_expiration_date` | Latest term expiration date. |  |

### `dim_policy_term`

*table* · `models/marts/dimensions/dim_policy_term.sql`

Grain: one row per policy term, including invalid terms (is_valid_term = false). Coverage segments summarize cancellation and reinstatement gaps.

| column | description | tests |
|---|---|---|
| `policy_term_id` | Primary key. | not_null, unique |
| `policy_id` | Policy. | relationships |
| `customer_id` | Policyholder. |  |
| `agency_id` | Agency. |  |
| `billing_account_id` | Billing account. |  |
| `product_code` | Product. |  |
| `state_code` | State. |  |
| `term_number` | 1 = new business. |  |
| `business_type` | NEW_BUSINESS or RENEWAL. |  |
| `effective_date` | Inclusive start. |  |
| `expiration_date` | Exclusive end. |  |
| `term_days` | Days in the term. |  |
| `original_term_premium` | Premium at issue/renewal. |  |
| `billing_plan` | PAID_IN_FULL or MONTHLY_INSTALLMENT. |  |
| `term_status` | Source term status. |  |
| `coverage_count` | Coverages rated. |  |
| `covered_days` | Days actually covered (excludes cancellation and gap days). |  |
| `coverage_segment_count` | 1, or 2 after a reinstatement. |  |
| `cancellation_date` | Trusted cancellation effective date, if any. |  |
| `reinstatement_date` | Trusted reinstatement effective date, if any. |  |
| `coverage_gap_days` | Uncovered days between cancellation and reinstatement. |  |
| `is_valid_term` | Term passed DQ005 / DQ006 and has a known policy. |  |


## Facts

### `fct_billing_transactions`

*table* · `models/marts/facts/fct_billing_transactions.sql`

Grain: one row per billing_transaction_id (first delivery).

| column | description | tests |
|---|---|---|
| `billing_transaction_id` | Primary key. | not_null, unique |
| `billing_account_id` | Billing account. | relationships |
| `billing_month` | Month of billing_date. |  |
| `billing_amount` | Signed billed amount. |  |
| `quarantine_reason` | Null when trusted. |  |
| `is_trusted` | Passed billing rules. |  |

### `fct_commissions`

*table* · `models/marts/facts/fct_commissions.sql`

Grain: one row per commission_transaction_id (first delivery).

| column | description | tests |
|---|---|---|
| `commission_transaction_id` | Primary key. | not_null, unique |
| `commission_rate` | Recorded rate. |  |
| `commission_amount` | Recorded signed commission. |  |
| `recalculated_commission_amount` | round(basis x recorded rate, 2). |  |
| `is_payable` | UNPAID commission (commission payable). |  |
| `commission_payable_amount` | Commission amount when unpaid. |  |
| `is_orphaned` | Related policy transaction does not exist. |  |
| `posting_month` | Month booked. |  |

### `fct_monthly_earned_premium`

*table* · `models/marts/facts/fct_monthly_earned_premium.sql`

Grain: one row per policy term per reporting month (sparse). Written, earned and unearned premium for the ACCOUNTING_AS_OF and EFFECTIVE_DATE perspectives.

| column | description | tests |
|---|---|---|
| `monthly_earned_premium_id` | Primary key. | not_null, unique |
| `policy_term_id` | Term. | relationships |
| `reporting_month` | Reporting month. |  |
| `written_premium_as_of` | Written premium booked in the accounting period. |  |
| `earned_premium_as_of` | Earned premium recognized in the period, including catch-up for late transactions. |  |
| `unearned_premium_as_of` | Closing unearned premium reserve, as-of perspective. |  |
| `written_premium_effective` | Written premium by effective month. |  |
| `earned_premium_effective` | Earned premium by coverage month. |  |
| `unearned_premium_effective` | Closing unearned premium, effective-date perspective. |  |

### `fct_payments`

*table* · `models/marts/facts/fct_payments.sql`

Grain: one row per payment_id (first delivery).

| column | description | tests |
|---|---|---|
| `payment_id` | Primary key. | not_null, unique |
| `payment_status` | Source status. | accepted_values |
| `cash_category` | RECEIPT, PAYMENT_REVERSAL or REFUND. |  |
| `posting_month` | Month the cash posted. |  |
| `recognized_cash_amount` | Signed cash recognized. |  |
| `allocated_cash_amount` | Cash applied to a known billing account. |  |
| `unallocated_cash_amount` | Cash for an unknown account (suspense). |  |
| `reconciliation_status` | Cash classification. |  |

### `fct_policy_transactions`

*incremental* · `models/marts/facts/fct_policy_transactions.sql`

Grain: one row per policy transaction_id (first delivery), trusted and quarantined. Incremental: each run rebuilds every transaction on terms that received rows within the lookback window. Partitioned by accounting_period and clustered by policy_term_id, transaction_type on BigQuery.

| column | description | tests |
|---|---|---|
| `transaction_id` | Primary key. | not_null, unique |
| `policy_term_id` | Term. | relationships |
| `transaction_type` | Transaction type. | accepted_values |
| `written_premium_amount` | Signed written premium as booked. | not_null |
| `trusted_written_premium_amount` | written_premium_amount when trusted, else 0. |  |
| `accounting_period` | Period in which the transaction is recognized (as-of perspective). | not_null |
| `effective_month` | Month of the effective date (effective-date perspective). |  |
| `processed_at` | Source processing timestamp. |  |
| `accounting_posting_date` | Source posting date. |  |
| `is_posted_to_closed_period` | Late posting moved to the first open period. |  |
| `expected_event_premium_amount` | Recomputed premium for cancellations and reinstatements. |  |
| `quarantine_reason` | Why the transaction is excluded from trusted reporting; null when trusted. |  |
| `is_trusted` | Passed every blocking rule. | not_null |


## Premium marts

### `mart_policy_profitability_inputs`

*table* · `models/marts/premium/mart_policy_profitability_inputs.sql`

Grain: one row per valid policy term. Premium and commission inputs for downstream analysis. Not an underwriting profitability measure: losses, LAE, taxes, fees and reinsurance are not modeled.

| column | description | tests |
|---|---|---|
| `policy_term_id` | Primary key. | not_null, unique |
| `policy_id` | Policy. |  |
| `customer_id` | Customer. |  |
| `agency_id` | Agency. |  |
| `product_code` | Product. |  |
| `state_code` | State. |  |
| `business_type` | NEW_BUSINESS or RENEWAL. |  |
| `billing_plan` | Billing plan. |  |
| `effective_date` | Term start. |  |
| `expiration_date` | Term end. |  |
| `term_status` | Status. |  |
| `covered_days` | Days covered. |  |
| `net_written_premium` | Trusted net written premium through the as-of date. |  |
| `earned_premium_to_date` | Earned premium through the as-of date (as-of perspective). |  |
| `unearned_premium_reserve` | Unearned premium at the as-of date. |  |
| `expected_commission_amount` | Expected commission. |  |
| `recorded_commission_amount` | Recorded commission. |  |
| `commission_to_earned_ratio` | expected commission / earned premium to date; null when earned is zero. |  |

### `mart_premium_monthly`

*table* · `models/marts/premium/mart_premium_monthly.sql`

Grain: one row per reporting perspective x month x product x state. Written premium components, earned premium and closing unearned premium reserve. "Net" means net of negative adjustments; reinsurance is not modeled.

| column | description | tests |
|---|---|---|
| `premium_monthly_id` | Primary key. | not_null, unique |
| `reporting_perspective` | ACCOUNTING_AS_OF or EFFECTIVE_DATE. | accepted_values |
| `reporting_month` | Month. |  |
| `product_code` | Product. |  |
| `state_code` | State. |  |
| `gross_positive_written_premium` | Sum of positive trusted written premium. |  |
| `negative_written_adjustments` | Sum of negative trusted written premium (decreases, cancellations, reversals). |  |
| `net_written_premium` | Gross positive + negative adjustments. |  |
| `new_business_written_premium` | NEW_BUSINESS written premium. |  |
| `renewal_written_premium` | RENEWAL written premium. |  |
| `endorsement_premium_adjustments` | ENDORSEMENT and REVERSAL written premium. |  |
| `cancellation_return_premium` | CANCELLATION written premium (negative). Not a cash refund. |  |
| `reinstatement_written_premium` | REINSTATEMENT written premium. |  |
| `transaction_count` | Trusted transactions. |  |
| `earned_premium` | Earned premium recognized in the month. |  |
| `unearned_premium_reserve` | Closing unearned premium reserve. |  |

### `mart_unearned_premium`

*table* · `models/marts/premium/mart_unearned_premium.sql`

Grain: one row per reporting perspective x month x product x state. Unearned premium rollforward: opening + net written - earned = closing.

| column | description | tests |
|---|---|---|
| `unearned_premium_id` | Primary key. | not_null, unique |
| `reporting_perspective` | ACCOUNTING_AS_OF or EFFECTIVE_DATE. |  |
| `reporting_month` | Month. |  |
| `product_code` | Product. |  |
| `state_code` | State. |  |
| `opening_unearned_premium` | Prior month closing balance. |  |
| `net_written_premium` | Net written premium in the month. |  |
| `new_business_written_premium` | Component of written premium. |  |
| `renewal_written_premium` | Component of written premium. |  |
| `endorsement_premium_adjustments` | Component of written premium. |  |
| `cancellation_return_premium` | Component of written premium. |  |
| `reinstatement_written_premium` | Component of written premium. |  |
| `earned_premium` | Earned premium in the month. |  |
| `closing_unearned_premium` | Closing balance computed from future allocations. |  |
| `rollforward_variance` | opening + written - earned - closing; expected 0. |  |


## Billing marts

### `mart_billing_reconciliation`

*table* · `models/marts/billing/mart_billing_reconciliation.sql`

Grain: one row per policy term. Trusted written premium vs trusted billed premium (expected equal once billing is complete) and term-level cash.

| column | description | tests |
|---|---|---|
| `policy_term_id` | Primary key. | not_null, unique |
| `net_written_premium` | Trusted written premium for the term. |  |
| `billed_amount` | Trusted billed amount. |  |
| `receipts_amount` | Allocated receipts. |  |
| `payment_reversals_amount` | Allocated payment reversals. |  |
| `refunds_amount` | Allocated refunds. |  |
| `net_cash_amount` | Allocated net cash. |  |
| `quarantined_records` | Quarantined transactions or billing linked to the term. |  |
| `is_billing_complete` | Term expired by the as-of date or cancelled without reinstatement. |  |
| `billing_variance_amount` | billed - written. |  |
| `term_balance_amount` | billed - net cash. |  |
| `tolerance_amount` | Reconciliation tolerance. |  |
| `reconciliation_status` | RECONCILED, VARIANCE, OVER_BILLED, BILLING_IN_PROGRESS or NOT_EVALUATED. | accepted_values |

### `mart_premium_receivables`

*table* · `models/marts/billing/mart_premium_receivables.sql`

Grain: one row per billing account at the data as-of date. Balance = trusted billed - allocated net cash. Past-due aging by FIFO application of net cash to net billings in due-date order.

| column | description | tests |
|---|---|---|
| `billing_account_id` | Primary key. | not_null, unique |
| `policy_id` | Policy. |  |
| `customer_id` | Customer. |  |
| `agency_id` | Agency. |  |
| `product_code` | Product. |  |
| `state_code` | State. |  |
| `policy_status` | Policy status. |  |
| `total_billed_amount` | Net billed. |  |
| `total_charges_amount` | Positive billings. |  |
| `total_credits_amount` | Negative billings. |  |
| `total_receipts_amount` | Customer receipts. |  |
| `total_payment_reversals_amount` | Returned payments (negative). |  |
| `total_refunds_amount` | Cash refunds (negative). |  |
| `net_cash_amount` | Receipts + reversals + refunds. |  |
| `billed_due_to_date_amount` | Net billings due on or before the as-of date. |  |
| `oldest_unpaid_due_date` | Oldest due date not covered by net cash (FIFO). |  |
| `account_balance_amount` | Billed - net cash. |  |
| `outstanding_receivable_amount` | Positive balance. |  |
| `credit_balance_amount` | Negative balance (customer credit). |  |
| `past_due_amount` | Due-to-date billings not covered by cash, capped at the receivable. |  |
| `days_past_due` | Days since the oldest unpaid due date, when past due. |  |
| `aging_bucket` | CURRENT, 1-30, 31-60, 61-90 or 90+. | accepted_values |
| `balance_status` | RECEIVABLE, CREDIT_BALANCE or SETTLED. |  |


## Commission marts

### `mart_commission_reconciliation`

*table* · `models/marts/commissions/mart_commission_reconciliation.sql`

Grain: one row per policy transaction referenced by expected or recorded commissions, with agency and product attributes.

| column | description | tests |
|---|---|---|
| `policy_transaction_id` | Primary key. | not_null, unique |
| `commission_transaction_id` | Recorded commission record (first id when several). |  |
| `agency_id` | Agency. |  |
| `agency_name` | Agency name. |  |
| `product_code` | Product. |  |
| `transaction_type` | Policy transaction type. |  |
| `accounting_period` | Accounting period of the policy transaction (or commission posting month when the transaction is unknown). |  |
| `expected_commission_rate` | Historical schedule rate. |  |
| `recorded_commission_rate` | Recorded rate. |  |
| `expected_commission_amount` | Expected commission. |  |
| `recorded_commission_amount` | Recorded commission. |  |
| `commission_variance_amount` | recorded - expected. |  |
| `is_chargeback` | Cancellation chargeback. |  |
| `reconciliation_status` | Reconciliation result. |  |
| `is_reconciled` | MATCHED or not evaluable because the transaction is quarantined. |  |


## Accounting marts

### `mart_financial_quality_exceptions`

*table* · `models/marts/accounting/mart_financial_quality_exceptions.sql`

Grain: one row per exception: record-level rule violations and non-passing reconciliation checks, with rule metadata and recommended action.

| column | description | tests |
|---|---|---|
| `exception_id` | Primary key. | not_null, unique |
| `rule_id` | Rule. | not_null |
| `rule_name` | Rule name. |  |
| `rule_category` | COMPLETENESS, UNIQUENESS, VALIDITY, REFERENTIAL_INTEGRITY, FINANCIAL_INTEGRITY, TEMPORAL_CONSISTENCY, RECONCILIATION or PROCESSING_TIMELINESS. |  |
| `severity` | CRITICAL, HIGH, MEDIUM or LOW. | accepted_values |
| `exception_class` | DATA_QUALITY_VIOLATION, RECONCILIATION_DISCREPANCY, LEGITIMATE_BUSINESS_EXCEPTION or ANOMALY_FOR_REVIEW. |  |
| `blocks_trusted_reporting` | Whether the rule keeps the record out of trusted models. |  |
| `source_system` | System responsible for the record. |  |
| `source_table` | Raw table of the record. |  |
| `source_record_id` | Row-level source locator. |  |
| `business_key` | Business identifier. |  |
| `policy_id` | Policy, when applicable. |  |
| `policy_term_id` | Term, when applicable. |  |
| `billing_account_id` | Billing account, when applicable. |  |
| `agency_id` | Agency, when applicable. |  |
| `accounting_period` | Period affected. |  |
| `exception_description` | Human-readable description. |  |
| `observed_value` | Observed value. |  |
| `expected_condition` | Condition the record should satisfy. |  |
| `expected_amount` | Expected amount, when applicable. |  |
| `actual_amount` | Actual amount. |  |
| `signed_variance` | actual - expected. |  |
| `absolute_variance` | abs(signed_variance). |  |
| `tolerance` | Monetary tolerance. |  |
| `financial_impact` | Signed amount affected, when calculable. |  |
| `recommended_action` | Recommended action. |  |
| `check_status` | For reconciliation exceptions, FAIL or EXPLAINED. |  |
| `resolution_status` | UNRESOLVED (no resolution workflow is simulated). |  |
| `detected_at` | dbt run start time. |  |
| `batch_id` | Source batch. |  |

### `mart_financial_quality_summary`

*table* · `models/marts/accounting/mart_financial_quality_summary.sql`

Grain: one row per accounting period x check family. pass_rate denominator is all executed checks in the cell.

| column | description | tests |
|---|---|---|
| `quality_summary_id` | Primary key. | not_null, unique |
| `accounting_period` | Period. |  |
| `check_family` | Check family. |  |
| `total_checks` | Checks executed. |  |
| `passed_checks` | PASS. |  |
| `explained_checks` | EXPLAINED. |  |
| `failed_checks` | FAIL. |  |
| `pass_rate` | passed / total. |  |
| `total_absolute_variance` | Sum of absolute variances. |  |
| `total_absolute_unexplained_variance` | Sum of absolute unexplained variances. |  |
| `period_critical_exceptions` | CRITICAL exceptions in the period (all families). |  |
| `period_high_exceptions` | HIGH exceptions in the period. |  |
| `period_total_exceptions` | All exceptions in the period. |  |

### `mart_month_end_close`

*table* · `models/marts/accounting/mart_month_end_close.sql`

Grain: one row per accounting month (ACCOUNTING_AS_OF, all products and states). Simulated close status; nothing is audited or formally approved.

| column | description | tests |
|---|---|---|
| `accounting_period` | Primary key. | not_null, unique |
| `opening_unearned_premium` | Opening UPR. |  |
| `net_written_premium` | Written premium in the period. |  |
| `earned_premium` | Earned premium in the period. |  |
| `closing_unearned_premium` | Closing UPR. |  |
| `unearned_rollforward_variance` | Rollforward variance (expected 0). |  |
| `quarantined_written_premium` | Written premium of quarantined transactions in the period (excluded from the figures above). |  |
| `billed_premium` | Trusted billed premium. |  |
| `gross_cash_receipts` | Settled receipts. |  |
| `refunds_paid` | Settled refunds (negative). |  |
| `net_cash_received` | Receipts + payment reversals + refunds. |  |
| `unallocated_cash` | Cash received for unknown accounts. |  |
| `outstanding_receivables` | Sum of positive account balances at month end. |  |
| `customer_credit_balances` | Sum of negative account balances at month end. |  |
| `expected_commissions` | Expected commissions on transactions in the period. |  |
| `recorded_commissions` | Commissions booked in the period. |  |
| `failed_reconciliation_checks` | Checks with unexplained variance. |  |
| `unresolved_critical_exceptions` | CRITICAL exceptions assigned to the period. |  |
| `data_completeness_status` | COMPLETE when all six control categories were received. |  |
| `reporting_cutoff_timestamp` | End of the close day (exclusive cutoff). |  |
| `period_status` | OPEN, EXCEPTIONS_OUTSTANDING, READY_FOR_REVIEW or CLOSED. | accepted_values |

