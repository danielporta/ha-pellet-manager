"""Detect hopper refills from the boiler state. Pure, no Home Assistant imports.

Every suction run ends with a full hopper. A level-triggered run starts when
the hopper reports its low mark. From the end of any run to the start of the
next level-triggered run the burner therefore consumes one usable fill. Runs at
configured suction times start at an unknown level and only end an interval's
predecessor, never close one. Nothing here changes stock, totals or
calibration.
"""

from dataclasses import dataclass, field
from math import isfinite
from statistics import mean, median, stdev

TOLERANCE = 75  # s without a fresh state may hide a refill
KEEP = 100  # stored intervals
WINDOW = 10  # valid intervals used for statistics
MIN_COVERAGE = 0.95
EARLY, LATE = 60, 300  # s around a configured suction time


def parse_times(text):
    """'19:00, 6:30' -> sorted seconds after local midnight."""
    result = set()
    for part in text.split(","):
        if not part.strip():
            continue
        hours, minutes = part.strip().split(":")
        h, m = int(hours), int(minutes)
        if not (0 <= h < 24 and 0 <= m < 60):
            raise ValueError
        result.add(h * 3600 + m * 60)
    return sorted(result)


def is_scheduled(second_of_day, times):
    for t in times:
        delta = (second_of_day - t + 43200) % 86400 - 43200
        if -EARLY <= delta <= LATE:
            return True
    return False


@dataclass(frozen=True)
class Limits:
    code: int = 7
    shortest: float = 30
    longest: float = 1800


@dataclass
class SuctionLog:
    count: int = 0
    intervals: list = field(default_factory=list)
    last_run: dict = field(default_factory=dict)
    active_s: float = 0
    startup_s: float = 0
    # Runtime only. A missing anchor after a restart costs one interval but
    # never bridges downtime in which a refill may have been missed.
    anchor: dict | None = field(default=None, repr=False)
    since: float | None = field(default=None, repr=False)
    kind: str | None = field(default=None, repr=False)
    ok: bool = field(default=True, repr=False)
    seen: float | None = field(default=None, repr=False)
    row: dict | None = field(default=None, repr=False)

    PERSISTED = ("count", "intervals", "last_run", "active_s", "startup_s")

    @property
    def running(self):
        return self.since is not None

    def dump(self):
        return {key: getattr(self, key) for key in self.PERSISTED}

    @classmethod
    def load(cls, saved):
        """Return a validated log, or raise ValueError."""
        if not isinstance(saved, dict) or not set(cls.PERSISTED) <= saved.keys():
            raise ValueError
        log = cls(**{key: saved[key] for key in cls.PERSISTED})
        numbers = (log.count, log.active_s, log.startup_s)
        if not all(
            isinstance(x, (int, float)) and isfinite(x) and x >= 0 for x in numbers
        ):
            raise ValueError
        if not isinstance(log.last_run, dict) or not isinstance(log.intervals, list):
            raise ValueError
        for row in log.intervals:
            if not isinstance(row, dict) or not all(
                isinstance(row.get(k), (int, float)) and isfinite(row[k])
                for k in ("start", "end", "kg", "coverage")
            ):
                raise ValueError
        log.intervals = log.intervals[-KEEP:]
        return log

    def account(self, code, seconds, active):
        """Attribute covered seconds to the state that produced them."""
        if code in active:
            self.active_s += seconds
        if code in (1, 2, 3):
            self.startup_s += seconds

    def sample(self, now, code, mark, limits, scheduled):
        """Process one state reading (None if missing, stale or unknown).

        `mark()` snapshots the burner estimate, `scheduled(now)` tells whether
        a run starting now belongs to a configured suction time.
        """
        if self.running and now - self.since > limits.longest:
            self.ok = False
        if code is None:
            if self.running:
                self.ok = False
            return
        first = self.seen is None
        if not first and now - self.seen > TOLERANCE:
            self.anchor = None
            if self.running:
                self.ok = False
        self.seen = now
        if code == limits.code and not self.running:
            self.start(now, mark, scheduled(now), first)
        elif code != limits.code and self.running:
            self.finish(now, mark, limits)

    def start(self, now, mark, scheduled, first):
        self.since, self.ok = now, not first
        self.kind = "scheduled" if scheduled else "level"
        self.row = None
        if first:  # already running when we started watching
            self.anchor = None
            return
        old = self.anchor
        if old is None:
            return
        snap = mark()
        elapsed = snap["time"] - old["time"]
        kg = snap["total"] - old["total"]
        coverage = (snap["covered"] - old["covered"]) / elapsed if elapsed > 0 else 0
        self.row = dict(
            start=old["time"],
            end=snap["time"],
            kg=kg,
            coverage=coverage,
            active_s=snap["active_s"] - old["active_s"],
            startup_s=snap["startup_s"] - old["startup_s"],
            kind=self.kind,
            run_s=None,
            run_ok=None,
            valid=self.kind == "level"
            and coverage >= MIN_COVERAGE
            and kg > 0
            and snap["key"] == old["key"],
        )
        self.intervals.append(self.row)
        del self.intervals[:-KEEP]

    def finish(self, now, mark, limits):
        duration = now - self.since
        valid = self.ok and limits.shortest <= duration <= limits.longest
        self.last_run = dict(
            start=self.since, end=now, duration=duration, kind=self.kind, valid=valid
        )
        if self.row is not None:
            # The refill duration belongs to the burn before it.
            self.row.update(run_s=duration, run_ok=valid)
        self.since = self.kind = self.row = None
        if valid:
            self.count += 1
            self.anchor = mark()
        else:
            self.anchor = None

    def summary(self, hopper=None):
        rows = [row["kg"] for row in self.intervals if row.get("valid")][-WINDOW:]
        level = [row for row in self.intervals if row.get("kind") == "level"]
        result = dict(
            valid_intervals=len(rows),
            last_kg=level[-1]["kg"] if level else None,
            median=None,
            spread_pct=None,
            ratio=None,
        )
        if len(rows) >= 3:
            result["median"] = median(rows)
            result["spread_pct"] = 100 * stdev(rows) / mean(rows)
            if hopper:
                result["ratio"] = hopper / result["median"]
        return result
