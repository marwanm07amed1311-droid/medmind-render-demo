"""Safe setup and cleanup for offline resources: only what this test created, and only once.

There is deliberately no method that removes everything, or anything by pattern. Each resource is
removed by its own teardown, registered when it was created, and only by the owner that created it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


class OwnershipError(RuntimeError):
    """A test tried to act on a resource it did not create."""


class SetupFailed(RuntimeError):
    """Setup failed. Only what had already been registered is cleaned up."""


class CleanupFailed(RuntimeError):
    """One or more teardowns failed. The message names resources and error types, never messages."""


@dataclass
class _Resource:
    resource_id: str
    owner: str
    teardown: Callable[[], None]
    removed: bool = False


@dataclass
class CleanupReport:
    removed: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)


class ResourceLedger:
    def __init__(self, owner: str) -> None:
        if not owner or not owner.strip():
            raise ValueError("A ledger needs an owner.")
        self.owner = owner
        self.setup_failed = False
        self._resources: list[_Resource] = []

    def register(self, resource_id: str, teardown: Callable[[], None]) -> str:
        if any(item.resource_id == resource_id for item in self._resources):
            raise OwnershipError("This resource is already registered.")
        self._resources.append(_Resource(resource_id, self.owner, teardown))
        return resource_id

    def owns(self, resource_id: str) -> bool:
        return any(item.resource_id == resource_id for item in self._resources)

    def remove(self, resource_id: str, *, requested_by: str) -> None:
        """Removes one resource, for its owner only. Removing it twice is safe."""
        if requested_by != self.owner:
            raise OwnershipError("Only the owner may remove a resource.")
        for item in self._resources:
            if item.resource_id == resource_id:
                self._remove(item)
                return
        raise OwnershipError("This test did not create that resource.")

    @staticmethod
    def _remove(item: _Resource) -> None:
        if not item.removed:
            item.teardown()
            item.removed = True

    def run_setup(self, *steps: Callable[["ResourceLedger"], None]) -> None:
        """Runs steps in order. On failure, the steps after it never run."""
        for step in steps:
            try:
                step(self)
            except Exception as error:
                self.setup_failed = True
                raise SetupFailed(f"Setup failed with {type(error).__name__}.") from error

    def cleanup(self) -> CleanupReport:
        """Newest first. Every resource gets its attempt, even if another fails. Safe to call again."""
        report = CleanupReport()
        for item in reversed(self._resources):
            if item.removed:
                continue
            try:
                self._remove(item)
                report.removed.append(item.resource_id)
            except Exception as error:
                report.failed.append((item.resource_id, type(error).__name__))
        if report.failed:
            names = ", ".join(f"{name} ({kind})" for name, kind in report.failed)
            raise CleanupFailed(f"Cleanup failed for: {names}")
        return report
