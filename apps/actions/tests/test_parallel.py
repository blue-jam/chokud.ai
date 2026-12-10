from threading import Barrier, Lock

import pytest

from backend.cards.parallel import map_batches


def test_four_model_requests_can_run_at_the_same_time():
    barrier = Barrier(4, timeout=2)
    lock = Lock()
    active = 0
    maximum = 0

    def work(item):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        barrier.wait()
        with lock:
            active -= 1
        return item

    assert list(map_batches([1, 2, 3, 4], work)) == [1, 2, 3, 4]
    assert maximum == 4
    with pytest.raises(ValueError, match="between 1 and 4"):
        list(map_batches([1], work, workers=5))
