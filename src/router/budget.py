"""The replay environment with each task's spending cap, which ``env.py`` left out.

``env.py`` is frozen with the report it produced, so the correction lives beside it. Only
``v0251_case_009`` has a cap that can bind: $0.09, against the usual $0.20.
"""

from __future__ import annotations

import dataclasses
import json

from . import env
from .env import PRICE, SUITES, Task


@dataclasses.dataclass(frozen=True)
class BudgetedTask(Task):
    max_usd: float = float("inf")

    def allowed(self, path: tuple[str, ...]) -> list[str]:
        """An experiment priced past what is left is not offered.

        The price list is public. Whether the experiment would have been available is not, so that
        plays no part here.
        """
        spent = sum(PRICE[k][0] for k in path if k in self.stages and self._ran(k))
        return [a for a in super().allowed(path)
                if a not in self.stages or spent + PRICE[a][0] <= self.max_usd + 1e-12]


def load_tasks(suite: str) -> list[BudgetedTask]:
    caps = {t["task_id"]: t["budget"].get("max_experiment_cost_usd", float("inf")) for t in json.loads(env._read(SUITES[suite][0]))["tasks"]}
    return [BudgetedTask(**{f.name: getattr(t, f.name) for f in dataclasses.fields(Task)}, max_usd=caps[t.task_id]) for t in _unbudgeted(suite)]


_unbudgeted = env.load_tasks
