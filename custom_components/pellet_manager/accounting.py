"""Calendar and inventory calculations independent of Home Assistant."""

from dataclasses import dataclass, field
from datetime import timedelta
from math import isfinite


@dataclass
class Ledger:
    stock: float
    total: float = 0
    observed: float = 0
    covered: float = 0
    transaction: dict = field(default_factory=dict)
    periods: dict = field(default_factory=dict)

    journal: list = field(default_factory=list)
    daily: dict = field(default_factory=dict)
    reference: dict = field(default_factory=dict)
    proposal: float | None = None
    calibrated: float | None = None

    def record(self, action, now, **details):
        self.transaction = dict(action=action, time=now, **details)
        self.journal.append(self.transaction)

    def adjust(self, action, kg, limit, now, price=None):
        delivery = action == "add_delivery"
        result = self.stock + kg if delivery else kg
        if (
            action not in ("add_delivery", "set_stock", "measure_stock")
            or not 0 <= result <= limit
            or kg < 0
            or (delivery and not kg)
            or (price is not None and (not delivery or not 0 <= price <= 1e6))
        ):
            raise ValueError
        if delivery and self.reference:
            self.reference["deliveries"] += kg
        if not delivery:
            self.reference = {}
            self.proposal = None
        self.record(action, now, kg=kg, before=self.stock, after=result, price=price)
        self.stock = result

    def measure(self, kg, limit, now, capacity, alpha):
        """Close a mass balance, then start a new one at this measured stock."""
        old = self.reference
        self.adjust("measure_stock", kg, limit, now)
        self.reference = dict(
            time=now,
            stock=kg,
            deliveries=0,
            total=self.total,
            covered=self.covered,
            capacity=capacity,
        )
        if not old:
            return
        elapsed = now - old["time"]
        estimated = self.total - old["total"]
        actual = old["stock"] + old["deliveries"] - kg
        coverage = (self.covered - old["covered"]) / elapsed if elapsed > 0 else 0
        ratio = actual / estimated if estimated > 0 else 0
        if (
            elapsed >= 86400
            and estimated >= 50
            and 0.95 <= coverage <= 1.00001
            and 0.5 <= ratio <= 2
            and old["capacity"] == capacity
        ):
            candidate = capacity * (1 + alpha * (ratio - 1))
            if 0 < candidate <= 1e6:
                self.proposal = candidate
        self.transaction.update(
            actual=actual,
            estimated=estimated,
            coverage=coverage,
            proposal=self.proposal,
        )

    def apply(self, now, capacity):
        if self.proposal is None:
            raise ValueError
        self.calibrated = self.proposal
        self.record("apply_calibration", now, before=capacity, after=self.calibrated)
        self.proposal = None
        self.reference = {}

    def allocate(self, kg, start, end, local, covered=0):
        """Split short intervals at local midnight and retain thirty full dates."""
        current = local(end)
        date = current.date()
        midnight = current.replace(hour=0, minute=0, second=0, microsecond=0)
        boundary = midnight.timestamp()
        fraction = (
            min(1, max(0, (end - boundary) / (end - start))) if end > start else 1
        )
        previous = local(start).date()
        for key, length in (("day", 10), ("month", 7), ("year", 4)):
            label = date.isoformat()[:length]
            old, value = self.periods.get(key, (None, 0))
            amount = kg if previous.isoformat()[:length] == label else kg * fraction
            self.periods[key] = (label, (value if old == label else 0) + amount)
        if previous != date or date.isoformat() not in self.daily:
            cutoff = (date - timedelta(days=30)).isoformat()
            self.daily = {k: v for k, v in self.daily.items() if k >= cutoff}
        for day, share in ((previous, 1 - fraction), (date, fraction)):
            if not share:
                continue
            row = self.daily.setdefault(day.isoformat(), [0, 0])
            row[0] += kg * share
            row[1] += covered * share

    def backfill(self, kg, start, end, now, local, **details):
        """Book an estimate for a past gap, spread evenly over its duration.

        Each local date receives its time share, including the gap seconds,
        so bridged days can complete the 7 and 30 day history. Running
        day, month and year totals only take the share of their own period.
        """
        if not (isfinite(kg) and kg > 0 and end > start):
            raise ValueError
        self.record(
            "bridge_gap",
            now,
            kg=kg,
            start=start,
            end=end,
            before=self.stock,
            after=max(0, self.stock - kg),
            **details,
        )
        self.total += kg
        self.stock = max(0, self.stock - kg)
        current = local(now).date().isoformat()
        t = start
        while t < end:
            moment = local(t)
            midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
            boundary = (midnight + timedelta(days=1)).timestamp()
            stop = min(end, boundary) if boundary > t else end
            share = kg * (stop - t) / (end - start)
            date = moment.date().isoformat()
            row = self.daily.setdefault(date, [0, 0])
            row[0] += share
            row[1] += stop - t
            for key, length in (("day", 10), ("month", 7), ("year", 4)):
                label, value = self.periods.get(key, (None, 0))
                if date[:length] == current[:length] == label:
                    self.periods[key] = (label, value + share)
            t = stop

    def history(self, local_now, days):
        midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        total = 0
        valid = 0
        for offset in range(1, days + 1):
            start = midnight - timedelta(days=offset)
            length = (start + timedelta(days=1)).timestamp() - start.timestamp()
            amount, coverage = self.daily.get(start.date().isoformat(), (0, 0))
            if 0.95 * length <= coverage <= length + 0.01:
                valid += 1
                total += amount
        return (total if valid == days else None), valid
