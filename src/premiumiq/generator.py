"""Synthetic policy administration, billing, payment and commission systems.

Everything here is simulated. Premiums come from simple illustrative factors and
are not insurance quotes or actual carrier rates. Commission rates come from the
synthetic schedule in ``dbt_premiumiq/seeds/commission_rate_schedule.csv``.

The generator produces a *clean* baseline: every record is internally
consistent. Defects are added afterwards by ``premiumiq.defects``.
"""

from __future__ import annotations

import csv
import logging
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from faker import Faker

from premiumiq.config import (
    AUTO_STATE_FACTOR,
    HOME_STATE_FACTOR,
    SEED_DIR,
    STATE_WEIGHTS,
    STATES,
    GeneratorConfig,
)
from premiumiq.money import commission_cents, round_half_away, split_cents
from premiumiq.premium import (
    PremiumLayer,
    add_months,
    cancellation_return_premium_cents,
    reinstatement_premium_cents,
)
from premiumiq.tableio import Row, Tables

log = logging.getLogger(__name__)

COMMISSION_TYPE = {
    "NEW_BUSINESS": "NEW_BUSINESS_COMMISSION",
    "RENEWAL": "RENEWAL_COMMISSION",
    "ENDORSEMENT": "ENDORSEMENT_ADJUSTMENT",
    "CANCELLATION": "CANCELLATION_CHARGEBACK",
    "REINSTATEMENT": "REINSTATEMENT_COMMISSION",
    "REVERSAL": "REVERSAL_ADJUSTMENT",
}
METHOD_POSTING_LAG = {"CARD": 0, "ACH": 1, "CHECK": 2}


@dataclass(frozen=True)
class CommissionRate:
    product_code: str
    business_type: str
    effective_from: date
    effective_to: date
    rate: str


def load_commission_schedule() -> list[CommissionRate]:
    with (SEED_DIR / "commission_rate_schedule.csv").open(newline="") as fh:
        return [
            CommissionRate(
                r["product_code"],
                r["business_type"],
                date.fromisoformat(r["effective_from"]),
                date.fromisoformat(r["effective_to"]),
                r["commission_rate"],
            )
            for r in csv.DictReader(fh)
        ]


def lookup_rate(schedule: list[CommissionRate], product: str, business: str, on: date) -> str:
    for r in schedule:
        if (
            r.product_code == product
            and r.business_type == business
            and r.effective_from <= on < r.effective_to
        ):
            return r.rate
    raise LookupError(f"no commission rate for {product}/{business} on {on}")


@dataclass
class Txn:
    transaction_id: str
    transaction_type: str
    effective_date: date
    processed_at: datetime
    posting_date: date
    amount_cents: int
    previous_transaction_id: str | None = None
    reversal_of_transaction_id: str | None = None


@dataclass
class TermState:
    term_id: str
    term_number: int
    effective: date
    expiration: date
    premium_cents: int
    txns: list[Txn] = field(default_factory=list)
    cancel_date: date | None = None
    cancel_processed: date | None = None
    reinstated: bool = False
    reinstate_processed: date | None = None
    nonpayment_installment: int | None = None


class Generator:
    def __init__(self, cfg: GeneratorConfig):
        cfg.validate()
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.faker = Faker("en_US")
        self.faker.seed_instance(cfg.seed)
        self.schedule = load_commission_schedule()
        self.counters: dict[str, int] = {}
        self.tables: Tables = {
            name: []
            for name in [
                "raw_agencies",
                "raw_customers",
                "raw_policies",
                "raw_policy_terms",
                "raw_policy_coverages",
                "raw_policy_transactions",
                "raw_billing_transactions",
                "raw_payments",
                "raw_commission_transactions",
            ]
        }

    # ------------------------------------------------------------------ helpers
    def _id(self, prefix: str, width: int = 7) -> str:
        n = self.counters.get(prefix, 0) + 1
        self.counters[prefix] = n
        return f"{prefix}-{n:0{width}d}"

    def _meta(self, system: str, key: str) -> Row:
        return {
            "source_system": system,
            "source_record_id": f"{system}:{key}",
            "batch_id": self.cfg.batch_id,
        }

    def _ts(self, d: date) -> datetime:
        return datetime(
            d.year,
            d.month,
            d.day,
            self.rng.randint(7, 18),
            self.rng.randint(0, 59),
            self.rng.randint(0, 59),
        )

    def _rand_date(self, start: date, end: date) -> date:
        """Uniform date in [start, end]."""
        return start + timedelta(days=self.rng.randint(0, max((end - start).days, 0)))

    @property
    def as_of(self) -> date:
        return self.cfg.data_as_of

    # ------------------------------------------------------------------ entry
    def run(self) -> Tables:
        agencies_by_state = self._agencies()
        self._customers_and_policies(agencies_by_state)
        log.info("generated %s", {k: len(v) for k, v in self.tables.items()})
        return self.tables

    def _agencies(self) -> dict[str, list[str]]:
        by_state: dict[str, list[str]] = {s: [] for s in STATES}
        states = list(STATES) + self.rng.choices(
            STATES, weights=[STATE_WEIGHTS[s] for s in STATES], k=self.cfg.n_agencies - len(STATES)
        )
        for state in states[: self.cfg.n_agencies]:
            agency_id = self._id("AGY", 4)
            by_state[state].append(agency_id)
            self.tables["raw_agencies"].append(
                {
                    "agency_id": agency_id,
                    "agency_name": f"{self.faker.last_name()} {self.rng.choice(['Insurance', 'Insurance Agency', 'Insurance Group', 'Risk Advisors'])}",  # noqa: E501
                    "state": state,
                    "appointment_date": self._rand_date(date(2008, 1, 1), date(2021, 12, 31)),
                    "agency_status": "ACTIVE" if self.rng.random() > 0.04 else "TERMINATED",
                    **self._meta("AMS", agency_id),
                }
            )
        return by_state

    def _customers_and_policies(self, agencies_by_state: dict[str, list[str]]) -> None:
        cfg = self.cfg
        n_bundles = cfg.n_policies - cfg.n_customers
        target_auto = round(cfg.auto_share * cfg.n_policies)
        auto_singles = min(max(target_auto - n_bundles, 0), cfg.n_customers - n_bundles)
        kinds = (
            ["BUNDLE"] * n_bundles
            + ["AUTO"] * auto_singles
            + ["HOME"] * (cfg.n_customers - n_bundles - auto_singles)
        )
        self.rng.shuffle(kinds)
        issue_lo, issue_hi = cfg.history_start, cfg.data_as_of - timedelta(days=15)
        for kind in kinds:
            customer_id = self._id("CUS")
            state = self.rng.choices(STATES, weights=[STATE_WEIGHTS[s] for s in STATES])[0]
            agencies = agencies_by_state[state] or [
                a for v in agencies_by_state.values() for a in v
            ]
            agency = self.rng.choice(agencies)
            first_issue = self._rand_date(issue_lo, issue_hi)
            products = (
                ["PERSONAL_AUTO", "HOMEOWNERS"]
                if kind == "BUNDLE"
                else (["PERSONAL_AUTO"] if kind == "AUTO" else ["HOMEOWNERS"])
            )
            any_in_force = False
            for i, product in enumerate(products):
                issue = (
                    first_issue
                    if i == 0
                    else min(first_issue + timedelta(days=self.rng.randint(0, 60)), issue_hi)
                )
                any_in_force |= self._policy(customer_id, agency, state, product, issue)
            self.tables["raw_customers"].append(
                {
                    "customer_id": customer_id,
                    "customer_created_date": first_issue - timedelta(days=self.rng.randint(0, 30)),
                    "first_name": self.faker.first_name(),
                    "last_name": self.faker.last_name(),
                    "birth_date": self._rand_date(date(1950, 1, 1), date(2003, 12, 31)),
                    "postal_code": self.faker.postcode(),
                    "state": state,
                    "customer_status": "ACTIVE" if any_in_force else "INACTIVE",
                    **self._meta("CRM", customer_id),
                }
            )

    # ------------------------------------------------------------------ policy
    def _policy(self, customer_id: str, agency: str, state: str, product: str, issue: date) -> bool:
        rng = self.rng
        policy_id = self._id("POL")
        billing_account_id = "BA-" + policy_id.split("-")[1]
        is_auto = product == "PERSONAL_AUTO"
        term_months = 6 if is_auto and rng.random() < self.cfg.auto_six_month_share else 12
        plan = (
            "MONTHLY_INSTALLMENT" if rng.random() < self.cfg.installment_share else "PAID_IN_FULL"
        )
        if is_auto:
            vehicles = rng.choices([1, 2, 3], weights=[0.5, 0.38, 0.12])[0]
            full_coverage = rng.random() < 0.78
            annual = (
                1350
                * AUTO_STATE_FACTOR[state]
                * {1: 1.0, 2: 1.85, 3: 2.6}[vehicles]
                * (1.0 if full_coverage else 0.55)
                * rng.lognormvariate(0, 0.18)
            )
            profile = {"full": full_coverage, "vehicles": vehicles}
        else:
            cov_a = rng.randrange(150_000, 650_001, 5_000)
            annual = cov_a * 0.0055 * HOME_STATE_FACTOR[state] * rng.lognormvariate(0, 0.15)
            profile = {"cov_a": cov_a}
        term_premium = int(round(annual * term_months / 12)) * 100  # whole dollars, in cents

        eff = issue
        term_number = 0
        last_status = "EXPIRED"
        renewal_processing = issue
        while True:
            term_number += 1
            exp = add_months(eff, term_months)
            term = TermState(self._id("TRM"), term_number, eff, exp, term_premium)
            self._term_transactions(term, plan, issue if term_number == 1 else renewal_processing)
            status = self._term_status(term)
            last_status = status
            self.tables["raw_policy_terms"].append(
                {
                    "policy_term_id": term.term_id,
                    "policy_id": policy_id,
                    "term_number": term_number,
                    "effective_date": eff,
                    "expiration_date": exp,
                    "original_term_premium": term_premium,
                    "billing_plan": plan,
                    "is_renewal": "Y" if term_number > 1 else "N",
                    "term_status": status,
                    **self._meta("PAS", term.term_id),
                }
            )
            self._coverages(term, product, profile)
            self._emit_policy_transactions(policy_id, term)
            self._billing_and_payments(billing_account_id, term, plan, term_months)
            self._commissions(agency, product, term)

            if term.cancel_processed and not term.reinstated:
                break
            if term.nonpayment_installment is not None and term.cancel_processed is None:
                break  # nonpayment in progress at the data cut-off
            # The renewal is processed 25-35 days before the new term starts; a
            # renewal not yet processed at the extract date is not in the extract.
            renewal_processing = exp - timedelta(days=rng.randint(25, 35))
            if renewal_processing > self.as_of or rng.random() < self.cfg.nonrenewal_rate:
                break
            change = min(max(rng.gauss(0.045, 0.04), -0.10), 0.25)
            term_premium = int(round(term_premium / 100 * (1 + change))) * 100
            eff = exp

        self.tables["raw_policies"].append(
            {
                "policy_id": policy_id,
                "customer_id": customer_id,
                "agency_id": agency,
                "billing_account_id": billing_account_id,
                "product_code": product,
                "state": state,
                "original_issue_date": issue,
                "policy_status": last_status,
                **self._meta("PAS", policy_id),
            }
        )
        return last_status in {"IN_FORCE", "PENDING_EFFECTIVE"}

    def _term_status(self, term: TermState) -> str:
        if term.cancel_processed and not term.reinstated:
            return "CANCELLED"
        if term.effective > self.as_of:
            return "PENDING_EFFECTIVE"
        if term.expiration <= self.as_of:
            return "EXPIRED"
        return "IN_FORCE"

    def _coverages(self, term: TermState, product: str, profile: dict) -> None:
        rng = self.rng
        if product == "PERSONAL_AUTO":
            if profile["full"]:
                specs = [
                    ("BODILY_INJURY_PROPERTY_DAMAGE", 300_000, 0, 50),
                    ("COLLISION", 0, rng.choice([500, 1000]), 30),
                    ("COMPREHENSIVE", 0, rng.choice([250, 500, 1000]), 12),
                    ("UNINSURED_MOTORIST", 100_000, 0, 8),
                ]
            else:
                specs = [
                    ("BODILY_INJURY_PROPERTY_DAMAGE", 100_000, 0, 85),
                    ("UNINSURED_MOTORIST", 50_000, 0, 15),
                ]
        else:
            cov_a = profile["cov_a"]
            specs = [
                ("DWELLING", cov_a, rng.choice([1000, 2500]), 72),
                ("PERSONAL_PROPERTY", cov_a // 2, 0, 18),
                ("PERSONAL_LIABILITY", 300_000, 0, 10),
            ]
        total_weight = sum(s[3] for s in specs)
        cumulative = 0
        allocated = 0
        for coverage_type, limit, deductible, weight in specs:
            cumulative += weight
            target = round_half_away(term.premium_cents * cumulative, total_weight)
            premium = target - allocated
            allocated = target
            coverage_id = self._id("COV", 8)
            self.tables["raw_policy_coverages"].append(
                {
                    "coverage_id": coverage_id,
                    "policy_term_id": term.term_id,
                    "coverage_type": coverage_type,
                    "coverage_limit": limit * 100,
                    "deductible": deductible * 100,
                    "coverage_premium": premium,
                    "effective_date": term.effective,
                    "expiration_date": term.expiration,
                    **self._meta("PAS", coverage_id),
                }
            )

    # ------------------------------------------------------------- transactions
    def _new_txn(
        self,
        ttype: str,
        eff: date,
        processed: date,
        amount: int,
        posting: date | None = None,
        **refs: str | None,
    ) -> Txn:
        return Txn(
            self._id("TXN", 8),
            ttype,
            eff,
            self._ts(processed),
            posting or processed,
            amount,
            refs.get("previous"),
            refs.get("reversal_of"),
        )

    def _term_transactions(self, term: TermState, plan: str, base_processing: date) -> None:
        rng, cfg = self.rng, self.cfg
        eff, exp = term.effective, term.expiration
        base_type = "NEW_BUSINESS" if term.term_number == 1 else "RENEWAL"
        if base_type == "NEW_BUSINESS":
            base_processing = eff - timedelta(days=rng.randint(0, 14))
        term.txns.append(self._new_txn(base_type, eff, base_processing, term.premium_cents))
        base_proc_date = term.txns[0].processed_at.date()

        # Decide cancellation before endorsements so endorsements precede it.
        draw = rng.random()
        cancel_date: date | None = None
        cancel_processing: date | None = None
        nonpayment = False
        term_days = (exp - eff).days
        if plan == "MONTHLY_INSTALLMENT" and draw < cfg.nonpayment_rate:
            months = round(term_days / 30.4)
            k = rng.randint(1, max(months - 1, 1))
            candidate = add_months(eff, k) + timedelta(days=20)
            if candidate < exp - timedelta(days=10):
                term.nonpayment_installment = k
                cancel_date = candidate
                cancel_processing = candidate
                nonpayment = True
        elif draw < cfg.nonpayment_rate + cfg.customer_cancel_rate and term_days > 40:
            cancel_date = self._rand_date(eff + timedelta(days=15), exp - timedelta(days=15))
            cancel_processing = max(
                cancel_date + timedelta(days=rng.randint(-10, 7)),
                base_proc_date + timedelta(days=1),
            )

        # Endorsements (effective before any cancellation, processed before it).
        endorse_end = (cancel_date - timedelta(days=5)) if cancel_date else exp - timedelta(days=5)
        n_endorse = self._poisson(cfg.endorsement_rate)
        layers_so_far = 0
        for _ in range(n_endorse):
            e_start = eff + timedelta(days=5)
            if endorse_end <= e_start:
                break
            e_eff = self._rand_date(e_start, endorse_end - timedelta(days=1))
            late = rng.random() < cfg.late_endorsement_share
            lag = (
                rng.randint(20, 60)
                if late
                else (rng.randint(-10, 0) if rng.random() < 0.15 else rng.randint(0, 5))
            )
            processing = max(e_eff + timedelta(days=lag), base_proc_date + timedelta(days=1))
            if processing > self.as_of:
                continue
            if cancel_processing and processing >= cancel_processing:
                continue
            posting = (
                e_eff if (late and rng.random() < cfg.backposted_share_of_late) else processing
            )
            remaining = (exp - e_eff).days
            if rng.random() < 0.6:
                change = rng.uniform(0.03, 0.30)
            else:
                change = -rng.uniform(0.03, 0.20)
            delta_term = int(term.premium_cents * change)
            amount = round_half_away(delta_term * remaining, term_days)
            if amount == 0:
                continue
            endorsement = self._new_txn("ENDORSEMENT", e_eff, processing, amount, posting)
            term.txns.append(endorsement)
            layers_so_far += 1
            # Occasionally the endorsement is reversed and re-entered with a corrected amount.
            if not late and rng.random() < cfg.endorsement_reversal_share:
                fix_processing = processing + timedelta(days=rng.randint(1, 10))
                if fix_processing <= self.as_of and (
                    cancel_processing is None or fix_processing < cancel_processing
                ):
                    reversal = self._new_txn(
                        "REVERSAL",
                        e_eff,
                        fix_processing,
                        -amount,
                        reversal_of=endorsement.transaction_id,
                    )
                    corrected = int(amount * rng.uniform(0.5, 1.5)) or amount
                    replacement = self._new_txn(
                        "ENDORSEMENT",
                        e_eff,
                        fix_processing,
                        corrected,
                        previous=endorsement.transaction_id,
                    )
                    term.txns.extend([reversal, replacement])

        if cancel_date is None or cancel_processing is None or cancel_processing > self.as_of:
            return
        layers = [
            PremiumLayer(t.transaction_id, t.amount_cents, t.effective_date, exp) for t in term.txns
        ]
        return_premium = cancellation_return_premium_cents(layers, cancel_date)
        term.txns.append(
            self._new_txn("CANCELLATION", cancel_date, cancel_processing, return_premium)
        )
        term.cancel_date = cancel_date
        term.cancel_processed = cancel_processing
        if nonpayment and rng.random() < cfg.reinstatement_share:
            reinstate = cancel_date + timedelta(days=rng.randint(0, 20))
            processing = reinstate + timedelta(days=rng.randint(0, 3))
            if reinstate < exp - timedelta(days=10) and processing <= self.as_of:
                amount = reinstatement_premium_cents(layers, cancel_date, reinstate)
                term.txns.append(self._new_txn("REINSTATEMENT", reinstate, processing, amount))
                term.reinstated = True
                term.reinstate_processed = processing

    def _poisson(self, lam: float) -> int:
        # Knuth's algorithm; lam is small.
        threshold, k, p = pow(2.718281828459045, -lam), 0, 1.0
        while True:
            p *= self.rng.random()
            if p <= threshold:
                return k
            k += 1

    def _emit_policy_transactions(self, policy_id: str, term: TermState) -> None:
        for t in term.txns:
            self.tables["raw_policy_transactions"].append(
                {
                    "transaction_id": t.transaction_id,
                    "policy_id": policy_id,
                    "policy_term_id": term.term_id,
                    "transaction_type": t.transaction_type,
                    "transaction_effective_date": t.effective_date,
                    "processed_at": t.processed_at,
                    "accounting_posting_date": t.posting_date,
                    "written_premium_amount": t.amount_cents,
                    "transaction_status": "POSTED",
                    "previous_transaction_id": t.previous_transaction_id,
                    "reversal_of_transaction_id": t.reversal_of_transaction_id,
                    **self._meta("PAS", t.transaction_id),
                }
            )

    # ---------------------------------------------------------- billing & cash
    def _billing_and_payments(
        self, account: str, term: TermState, plan: str, term_months: int
    ) -> None:
        rng = self.rng
        base = term.txns[0]
        bills: list[dict] = []

        def bill(
            btype: str,
            bdate: date,
            due: date,
            amount: int,
            related: str,
            unpaid: bool = False,
            refund_on_credit: bool = False,
        ) -> None:
            if amount == 0 or bdate > self.as_of:
                return
            bills.append(
                {
                    "type": btype,
                    "date": bdate,
                    "due": max(due, bdate),
                    "amount": amount,
                    "related": related,
                    "unpaid": unpaid,
                    "refund": refund_on_credit,
                }
            )

        base_date = base.processed_at.date()
        if plan == "PAID_IN_FULL":
            bill(
                "PAID_IN_FULL_INVOICE",
                base_date,
                term.effective,
                term.premium_cents,
                base.transaction_id,
            )
        else:
            for k, amount in enumerate(split_cents(term.premium_cents, term_months)):
                due = add_months(term.effective, k)
                bdate = base_date if k == 0 else due - timedelta(days=15)
                if term.cancel_processed and bdate >= term.cancel_processed:
                    break
                bill(
                    "INSTALLMENT_INVOICE",
                    bdate,
                    due,
                    amount,
                    base.transaction_id,
                    unpaid=(k == term.nonpayment_installment),
                )
        billed_to_date = sum(b["amount"] for b in bills)
        written_to_date = term.premium_cents
        for t in term.txns[1:]:
            proc = t.processed_at.date()
            if t.transaction_type in {"ENDORSEMENT", "REVERSAL"}:
                btype = (
                    "ENDORSEMENT_ADJUSTMENT"
                    if t.transaction_type == "ENDORSEMENT"
                    else "REVERSAL_ADJUSTMENT"
                )
                bill(
                    btype,
                    proc,
                    proc + timedelta(days=20),
                    t.amount_cents,
                    t.transaction_id,
                    refund_on_credit=plan == "PAID_IN_FULL" and rng.random() < 0.5,
                )
                written_to_date += t.amount_cents
                billed_to_date += t.amount_cents
            elif t.transaction_type == "CANCELLATION":
                written_to_date += t.amount_cents
                adjustment = written_to_date - billed_to_date
                bill(
                    "CANCELLATION_ADJUSTMENT",
                    proc,
                    proc + timedelta(days=20),
                    adjustment,
                    t.transaction_id,
                    unpaid=term.nonpayment_installment is not None,
                    refund_on_credit=True,
                )
                billed_to_date += adjustment
            elif t.transaction_type == "REINSTATEMENT":
                written_to_date += t.amount_cents
                bill(
                    "REINSTATEMENT_INVOICE",
                    proc,
                    proc + timedelta(days=15),
                    t.amount_cents,
                    t.transaction_id,
                )
                billed_to_date += t.amount_cents

        bills.sort(key=lambda b: (b["date"], b["type"]))
        balance = 0  # billed minus settled net cash for this term
        for b in bills:
            billing_id = self._id("BIL", 8)
            self.tables["raw_billing_transactions"].append(
                {
                    "billing_transaction_id": billing_id,
                    "policy_term_id": term.term_id,
                    "billing_account_id": account,
                    "billing_transaction_type": b["type"],
                    "billing_date": b["date"],
                    "due_date": b["due"],
                    "billing_amount": b["amount"],
                    "billing_status": "ISSUED",
                    "related_policy_transaction_id": b["related"],
                    **self._meta("BIL", billing_id),
                }
            )
            balance += b["amount"]
            if b["amount"] < 0:
                if balance < 0 and b["refund"]:
                    refund_date = b["date"] + timedelta(days=rng.randint(7, 20))
                    if refund_date <= self.as_of:
                        self._payment(
                            account,
                            term.term_id,
                            "REFUND",
                            refund_date,
                            balance,
                            "CHECK",
                            "SETTLED",
                        )
                        balance -= balance  # refund pays out the credit
                continue
            if b["unpaid"]:
                continue
            if b["type"] == "REINSTATEMENT_INVOICE":
                to_pay = balance  # customer cures all arrears to reinstate
            else:
                to_pay = min(b["amount"], balance)
            if to_pay <= 0:
                continue
            balance -= self._pay_invoice(account, term.term_id, b["date"], b["due"], to_pay)

    def _pay_invoice(self, account: str, term_id: str, billed: date, due: date, amount: int) -> int:
        """Simulate the customer paying an invoice; returns cash settled."""
        rng = self.rng
        method = rng.choices(["ACH", "CARD", "CHECK"], weights=[0.5, 0.38, 0.12])[0]
        roll = rng.random()
        pay_date = max(due - timedelta(days=rng.randint(0, 10)), billed)
        if roll < 0.04:
            pay_date = due + timedelta(days=rng.randint(3, 25))
        settled = 0
        if roll < 0.04 or roll >= 0.105:
            extra = 0
            if 0.105 <= roll < 0.12:
                extra = rng.randint(5, 50) * 100  # overpayment
            settled += self._payment(account, term_id, "PAYMENT", pay_date, amount + extra, method)
            if roll > 0.992 and settled:
                # returned item (NSF/chargeback) then a replacement payment
                original_id = self.tables["raw_payments"][-1]["payment_id"]
                rev_date = pay_date + timedelta(days=rng.randint(5, 9))
                if rev_date <= self.as_of:
                    settled += self._payment(
                        account,
                        term_id,
                        "REVERSAL",
                        rev_date,
                        -settled,
                        method,
                        reversal_of=original_id,
                    )
                    settled += self._payment(
                        account,
                        term_id,
                        "PAYMENT",
                        rev_date + timedelta(days=rng.randint(5, 10)),
                        amount + extra,
                        "ACH",
                    )
        elif roll < 0.07:
            first = int(amount * rng.uniform(0.4, 0.8))
            settled += self._payment(account, term_id, "PAYMENT", pay_date, first, method)
            settled += self._payment(
                account,
                term_id,
                "PAYMENT",
                pay_date + timedelta(days=rng.randint(10, 25)),
                amount - first,
                method,
            )
        elif roll < 0.08:
            self._payment(account, term_id, "PAYMENT", pay_date, amount, method, "FAILED")
            settled += self._payment(
                account,
                term_id,
                "PAYMENT",
                pay_date + timedelta(days=rng.randint(2, 5)),
                amount,
                "ACH",
            )
        else:
            settled += self._payment(account, term_id, "PAYMENT", pay_date, amount, method)
        return settled

    def _payment(
        self,
        account: str,
        term_id: str,
        ptype: str,
        pay_date: date,
        amount: int,
        method: str,
        status: str = "SETTLED",
        reversal_of: str | None = None,
    ) -> int:
        """Record a payment; returns the settled cash amount (0 if not settled)."""
        if pay_date > self.as_of or amount == 0:
            return 0
        posting = pay_date + timedelta(days=METHOD_POSTING_LAG[method])
        if status == "SETTLED" and posting > self.as_of:
            status = "PENDING"
        payment_id = self._id("PAY", 8)
        self.tables["raw_payments"].append(
            {
                "payment_id": payment_id,
                "billing_account_id": account,
                "policy_term_id": term_id,
                "payment_transaction_type": ptype,
                "payment_date": pay_date,
                "accounting_posting_date": posting,
                "payment_amount": amount,
                "payment_method": method,
                "payment_status": status,
                "processor_reference": f"PRC-{self.rng.getrandbits(48):012x}",
                "reversal_of_payment_id": reversal_of,
                **self._meta("PMT", payment_id),
            }
        )
        return amount if status == "SETTLED" else 0

    # ------------------------------------------------------------- commissions
    def _commissions(self, agency: str, product: str, term: TermState) -> None:
        business = "NEW_BUSINESS" if term.term_number == 1 else "RENEWAL"
        rate = lookup_rate(self.schedule, product, business, term.effective)
        for t in term.txns:
            # The commission system books on the later of posting and processing date.
            posting = min(max(t.posting_date, t.processed_at.date()), self.as_of)
            commission_id = self._id("COM", 8)
            self.tables["raw_commission_transactions"].append(
                {
                    "commission_transaction_id": commission_id,
                    "agency_id": agency,
                    "policy_term_id": term.term_id,
                    "policy_transaction_id": t.transaction_id,
                    "commission_rate": rate,
                    "commission_basis_amount": t.amount_cents,
                    "commission_amount": commission_cents(t.amount_cents, Decimal(rate)),
                    "commission_transaction_type": COMMISSION_TYPE[t.transaction_type],
                    "posting_date": posting,
                    "payment_status": "PAID"
                    if posting + timedelta(days=45) <= self.as_of
                    else "UNPAID",
                    **self._meta("CMS", commission_id),
                }
            )


def generate(cfg: GeneratorConfig) -> Tables:
    return Generator(cfg).run()
