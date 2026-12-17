"""Process-local storage. The lock serializes mutations of a single plan."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from uuid import UUID, uuid4

from checkins import CheckIn
from training_adjustments import Adjustment
from training_plan import TrainingPlan


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


@dataclass(frozen=True)
class Recorded:
    report: CheckIn
    revision: int
    id: UUID = field(default_factory=uuid4)


@dataclass
class Proposal:
    adjustment: Adjustment
    report_count: int
    status: str = "pending"
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class Revision:
    plan: TrainingPlan
    adjustment_id: UUID | None = None
    changed_weeks: tuple[int, ...] = ()
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class Record:
    revisions: list[Revision]
    id: UUID = field(default_factory=uuid4)
    checkins: list[Recorded] = field(default_factory=list)
    proposals: dict[UUID, Proposal] = field(default_factory=dict)
    lock: RLock = field(default_factory=RLock)

    @property
    def active(self) -> TrainingPlan:
        return self.revisions[-1].plan


class MemoryRepository:
    def __init__(self):
        self._records: dict[UUID, Record] = {}
        self._lock = RLock()

    def create(self, plan: TrainingPlan) -> Record:
        record = Record([Revision(plan)])
        with self._lock:
            self._records[record.id] = record
        return record

    def get(self, key: UUID) -> Record:
        with self._lock:
            if key not in self._records:
                raise NotFound("Plan not found.")
            return self._records[key]

    def list(self) -> list[Record]:
        with self._lock:
            return list(self._records.values())

    def delete(self, key: UUID) -> None:
        with self._lock:
            with self.get(key).lock:
                del self._records[key]
