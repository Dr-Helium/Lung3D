"""One in-flight patch per isolated session, consumed in grid order."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from time import monotonic_ns

from .isolated import IsolatedPredictor
from .timing import write


class CpuGroup(ExitStack):
    def __init__(self, folder, config, status, plan):
        super().__init__()
        self.device = f"CPU {len(plan)}×{plan[0][0]}"
        write("cpu_plan", len(plan), plan[0][0])
        self.workers = [IsolatedPredictor(folder, config, status, option) for option in plan]

    def __enter__(self):
        for worker in self.workers:
            self.callback(worker.close)
        self.pool = self.enter_context(ThreadPoolExecutor(len(self.workers)))
        return self

    def map_patches(self, patches):
        start = monotonic_ns()
        list(self.pool.map(lambda w: w._start(), self.workers))
        self.init_ns = monotonic_ns() - start
        pending = deque()

        def schedule(worker):
            patch = next(patches, None)
            if patch is not None:
                pending.append((worker, self.pool.submit(worker, patch)))

        for worker in self.workers:
            schedule(worker)
        while pending:
            worker, future = pending.popleft()
            scores = future.result()
            schedule(worker)
            yield scores
