"""Run independent local model requests in bounded batches."""

from concurrent.futures import ThreadPoolExecutor


def map_batches(items: list, worker, *, workers: int = 4):
    if not 1 <= workers <= 4:
        raise ValueError("LM Studio workers must be between 1 and 4")
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for start in range(0, len(items), workers):
            yield from executor.map(worker, items[start:start + workers])
