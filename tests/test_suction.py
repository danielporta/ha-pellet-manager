import pytest

from custom_components.pellet_manager.suction import (
    KEEP,
    TOLERANCE,
    Limits,
    SuctionLog,
    is_scheduled,
    parse_times,
)

LIMITS = Limits(code=7, shortest=30, longest=600)
HOUR = 3600


class Burner:
    """Synthetic burner estimate: kg grow linearly, fully covered."""

    def __init__(self, rate=4.5):
        self.rate, self.key, self.now, self.covered = rate, "a", 0, None

    def mark(self):
        return dict(
            time=self.now,
            total=self.rate * self.now / HOUR,
            covered=self.now if self.covered is None else self.covered,
            active_s=0,
            startup_s=0,
            key=self.key,
        )


def play(log, burner, samples, scheduled=(), fill=True):
    """Feed (time, code) samples. Pauses are polled as full burn every 30 s."""
    for t, code in samples:
        if fill and log.seen is not None:
            for gap in range(int(log.seen) + 30, int(t), 30):
                burner.now = gap
                log.sample(gap, 4, burner.mark, LIMITS, lambda now: False)
        burner.now = t
        log.sample(t, code, burner.mark, LIMITS, lambda now: now in scheduled)


def poll(start, end, code):
    return [(t, code) for t in range(start, end, 30)]


def refill(start, length=210, then=4):
    return [*poll(start, start + length, 7), (start + length, then)]


def test_times():
    assert parse_times("19:00, 6:30,") == [6 * HOUR + 1800, 19 * HOUR]
    assert parse_times("") == []
    for bad in ("25:00", "19", "ab:cd", "19:60"):
        with pytest.raises(ValueError):
            parse_times(bad)
    times = parse_times("19:00, 23:59")
    assert is_scheduled(19 * HOUR + 27, times)
    assert is_scheduled(19 * HOUR - 60, times)
    assert not is_scheduled(19 * HOUR + 301, times)
    assert is_scheduled(120, times)  # wraps past midnight


def test_fill_interval_skips_scheduled_top_up():
    log, burner = SuctionLog(), Burner()
    play(log, burner, [(0, 4)])
    play(log, burner, refill(30))  # level run, sets the first anchor
    play(log, burner, poll(270, 4 * HOUR, 4))
    top_up = 4 * HOUR
    play(log, burner, refill(top_up, 90), scheduled={top_up})
    play(log, burner, poll(top_up + 120, 10 * HOUR, 4))
    play(log, burner, refill(10 * HOUR))
    assert log.count == 3
    scheduled, level = log.intervals
    assert scheduled["kind"] == "scheduled" and not scheduled["valid"]
    assert scheduled["run_s"] == 90 and scheduled["run_ok"]
    # Full after the top-up, empty when the level run starts.
    assert level["start"] == top_up + 90 and level["end"] == 10 * HOUR
    assert level["kg"] == pytest.approx(4.5 * (10 * HOUR - top_up - 90) / HOUR)
    assert level["valid"] and level["run_s"] == 210
    assert log.last_run["kind"] == "level"


def test_gaps_and_restart():
    log, burner = SuctionLog(), Burner()
    # Already sucking when we start watching: start unknown, no anchor.
    play(log, burner, [*poll(0, 120, 7), (120, 4)])
    assert log.count == 0 and not log.last_run["valid"]
    play(log, burner, refill(1000))
    assert log.anchor is not None
    # A silent state longer than the tolerance may hide a refill.
    play(log, burner, [(2000, 4)])
    play(log, burner, [(2030, None), (2030 + TOLERANCE + 30, 4)], fill=False)
    assert log.anchor is None
    play(log, burner, refill(5000))
    # Short invalid readings do not matter.
    play(log, burner, [(6000, 4)])
    play(log, burner, [(6030, None), (6060, 4)], fill=False)
    assert log.anchor is not None
    # A gap during a run invalidates the run and the next interval.
    play(log, burner, [(9000, 7)])
    play(log, burner, [(9030, None), (9060, 7), (9090, 4)], fill=False)
    assert not log.last_run["valid"] and log.anchor is None


def test_run_limits_and_validity():
    log, burner = SuctionLog(), Burner()
    play(log, burner, [(0, 4), *refill(30)])
    play(log, burner, refill(3000, 900))  # longer than 600 s
    assert not log.last_run["valid"] and log.anchor is None
    play(log, burner, refill(6000))
    burner.key = "b"
    play(log, burner, refill(9000))
    assert not log.intervals[-1]["valid"]
    burner.covered = 0
    play(log, burner, refill(20000))
    assert log.intervals[-1]["coverage"] < 0.95 and not log.intervals[-1]["valid"]


def test_state_time_ring_buffer_and_summary():
    log = SuctionLog()
    log.account(4, 10, {4})
    log.account(2, 5, {4})
    log.account(99, 7, {4})
    assert (log.active_s, log.startup_s) == (10, 5)
    burner = Burner()
    play(log, burner, [(0, 4)])
    for i in range(KEEP + 5):
        play(log, burner, refill(1000 + i * 1000))
    assert len(log.intervals) == KEEP
    log.intervals = [
        dict(start=0, end=1, kg=kg, coverage=1, kind="level", valid=True)
        for kg in (26, 27, 28)
    ]
    log.intervals.append(
        dict(start=0, end=1, kg=9, coverage=1, kind="scheduled", valid=False)
    )
    summary = log.summary(28)
    assert summary["median"] == 27 and summary["valid_intervals"] == 3
    assert summary["ratio"] == pytest.approx(28 / 27)
    assert summary["spread_pct"] == pytest.approx(100 / 27)
    assert summary["last_kg"] == 28
    assert SuctionLog().summary(28)["median"] is None


def test_persistence_roundtrip():
    log, burner = SuctionLog(), Burner()
    play(log, burner, [(0, 4), *refill(30), *refill(5000)])
    restored = SuctionLog.load(log.dump())
    assert restored.intervals == log.intervals and restored.count == 2
    assert restored.anchor is None and not restored.running
    for bad in (
        None,
        {},
        {**log.dump(), "count": -1},
        {**log.dump(), "intervals": [{"kg": "x"}]},
    ):
        with pytest.raises((ValueError, TypeError)):
            SuctionLog.load(bad)
