"""Explicit raw-layer schemas shared by the generator and both warehouse loaders.

Monetary columns are NUMERIC(18, 2); rates are NUMERIC(9, 4). No floating-point
types are used for financial values anywhere in the raw layer.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    name: str
    type: str  # STRING | DATE | TIMESTAMP | NUMERIC | INT64
    precision: int | None = None
    scale: int | None = None
    required: bool = False
    description: str = ""


def money(name: str, description: str, required: bool = False) -> Column:
    return Column(name, "NUMERIC", 18, 2, required, description)


METADATA_COLUMNS = [
    Column("source_system", "STRING", required=True, description="Originating system code"),
    Column(
        "source_record_id",
        "STRING",
        required=True,
        description="Row-level locator in the source extract; unique per delivered row",
    ),
    Column("batch_id", "STRING", required=True, description="Extract batch identifier"),
]
INGESTED_AT = Column(
    "ingested_at",
    "TIMESTAMP",
    required=True,
    description="Time the row was loaded (added by loader)",
)


@dataclass(frozen=True)
class TableSchema:
    name: str
    columns: list[Column]
    partition_field: str | None = None
    cluster_fields: tuple[str, ...] = ()

    @property
    def file_columns(self) -> list[Column]:
        """Columns present in the generated CSV file."""
        return self.columns + METADATA_COLUMNS

    @property
    def all_columns(self) -> list[Column]:
        return self.file_columns + [INGESTED_AT]

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.file_columns]


RAW_TABLES: dict[str, TableSchema] = {
    t.name: t
    for t in [
        TableSchema(
            "raw_agencies",
            [
                Column("agency_id", "STRING", required=True),
                Column("agency_name", "STRING"),
                Column("state", "STRING"),
                Column("appointment_date", "DATE"),
                Column("agency_status", "STRING"),
            ],
        ),
        TableSchema(
            "raw_customers",
            [
                Column("customer_id", "STRING", required=True),
                Column("customer_created_date", "DATE"),
                Column("first_name", "STRING", description="Synthetic (Faker)"),
                Column("last_name", "STRING", description="Synthetic (Faker)"),
                Column("birth_date", "DATE", description="Synthetic"),
                Column("postal_code", "STRING", description="Synthetic"),
                Column("state", "STRING"),
                Column("customer_status", "STRING"),
            ],
        ),
        TableSchema(
            "raw_policies",
            [
                Column("policy_id", "STRING", required=True),
                Column("customer_id", "STRING"),
                Column("agency_id", "STRING"),
                Column("billing_account_id", "STRING"),
                Column("product_code", "STRING"),
                Column("state", "STRING"),
                Column("original_issue_date", "DATE"),
                Column("policy_status", "STRING"),
            ],
            cluster_fields=("product_code", "state"),
        ),
        TableSchema(
            "raw_policy_terms",
            [
                Column("policy_term_id", "STRING", required=True),
                Column("policy_id", "STRING"),
                Column("term_number", "INT64"),
                Column("effective_date", "DATE"),
                Column("expiration_date", "DATE"),
                money("original_term_premium", "Term premium at issue/renewal"),
                Column("billing_plan", "STRING"),
                Column("is_renewal", "STRING", description="'Y' or 'N'"),
                Column("term_status", "STRING"),
            ],
            partition_field="effective_date",
            cluster_fields=("policy_id",),
        ),
        TableSchema(
            "raw_policy_coverages",
            [
                Column("coverage_id", "STRING", required=True),
                Column("policy_term_id", "STRING"),
                Column("coverage_type", "STRING"),
                Column("coverage_limit", "NUMERIC", 18, 2),
                Column("deductible", "NUMERIC", 18, 2),
                money("coverage_premium", "Coverage premium at term inception"),
                Column("effective_date", "DATE"),
                Column("expiration_date", "DATE"),
            ],
            cluster_fields=("policy_term_id",),
        ),
        TableSchema(
            "raw_policy_transactions",
            [
                Column("transaction_id", "STRING", required=True),
                Column("policy_id", "STRING"),
                Column("policy_term_id", "STRING"),
                Column("transaction_type", "STRING"),
                Column("transaction_effective_date", "DATE"),
                Column("processed_at", "TIMESTAMP"),
                Column("accounting_posting_date", "DATE"),
                money("written_premium_amount", "Signed written premium"),
                Column("transaction_status", "STRING"),
                Column("previous_transaction_id", "STRING"),
                Column("reversal_of_transaction_id", "STRING"),
            ],
            partition_field="accounting_posting_date",
            cluster_fields=("policy_term_id", "transaction_type"),
        ),
        TableSchema(
            "raw_billing_transactions",
            [
                Column("billing_transaction_id", "STRING", required=True),
                Column("policy_term_id", "STRING"),
                Column("billing_account_id", "STRING"),
                Column("billing_transaction_type", "STRING"),
                Column("billing_date", "DATE"),
                Column("due_date", "DATE"),
                money("billing_amount", "Signed billed amount (charges +, credits -)"),
                Column("billing_status", "STRING"),
                Column("related_policy_transaction_id", "STRING"),
            ],
            partition_field="billing_date",
            cluster_fields=("billing_account_id",),
        ),
        TableSchema(
            "raw_payments",
            [
                Column("payment_id", "STRING", required=True),
                Column("billing_account_id", "STRING"),
                Column("policy_term_id", "STRING"),
                Column("payment_transaction_type", "STRING"),
                Column("payment_date", "DATE"),
                Column("accounting_posting_date", "DATE"),
                money("payment_amount", "Signed cash amount (receipts +, reversals/refunds -)"),
                Column("payment_method", "STRING"),
                Column("payment_status", "STRING"),
                Column("processor_reference", "STRING"),
                Column("reversal_of_payment_id", "STRING"),
            ],
            partition_field="accounting_posting_date",
            cluster_fields=("billing_account_id",),
        ),
        TableSchema(
            "raw_commission_transactions",
            [
                Column("commission_transaction_id", "STRING", required=True),
                Column("agency_id", "STRING"),
                Column("policy_term_id", "STRING"),
                Column("policy_transaction_id", "STRING"),
                Column("commission_rate", "NUMERIC", 9, 4),
                money(
                    "commission_basis_amount", "Signed written premium the commission is based on"
                ),
                money("commission_amount", "Signed commission (chargebacks negative)"),
                Column("commission_transaction_type", "STRING"),
                Column("posting_date", "DATE"),
                Column("payment_status", "STRING"),
            ],
            partition_field="posting_date",
            cluster_fields=("agency_id",),
        ),
        TableSchema(
            "raw_accounting_control_totals",
            [
                Column("control_id", "STRING", required=True),
                Column("accounting_period", "DATE", description="First day of the month"),
                Column("product_code", "STRING", description="'ALL' when not tracked"),
                Column("reporting_entity", "STRING", description="State code or 'ALL'"),
                Column("control_category", "STRING"),
                money("control_amount", "Independently produced control amount"),
                Column("control_source", "STRING"),
                Column("posting_status", "STRING"),
            ],
        ),
    ]
}
