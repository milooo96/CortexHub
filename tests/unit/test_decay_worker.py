import math

from workers.tasks.decay_update import compute_decay


def test_decay_worker_archival_threshold_direction():
    assert compute_decay("short_term", 30) < 0.05
    assert compute_decay("long_term", 1) > 0.05


def test_decay_worker_monotonicity():
    assert compute_decay("mid_term", 1) > compute_decay("mid_term", 10)
    assert math.isclose(compute_decay("mid_term", 0), 1.0)
