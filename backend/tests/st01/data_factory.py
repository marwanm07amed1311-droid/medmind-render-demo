"""Deterministic mock data. The same seed and owner always give the same identifiers.

Mock objects only, held in memory. No real person, phone number, ID or credential is represented:
names say "Mock", phones have an impossible format, e-mail uses .invalid, hashes are of fixed labels.
Nothing depends on an existing database record.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, time, timedelta
from uuid import UUID, uuid5

SEED = 20261105
NAMESPACE = UUID("5e015701-0000-4000-8000-000000000000")
# Far in the future and fixed, so a slot's date doesn't depend on when the test runs.
BASE_DATE = date(2099, 1, 5)


@dataclass(frozen=True)
class MockTenant:
    fixture_id: str
    owner: str
    tenant_key: str


@dataclass(frozen=True)
class MockProvider:
    fixture_id: str
    owner: str
    id: UUID
    tenant_key: str
    name: str
    timezone: str = "Africa/Cairo"
    org_type: str = "clinic"


@dataclass(frozen=True)
class MockBranch:
    fixture_id: str
    owner: str
    id: UUID
    provider_id: UUID
    mrn_code: str


@dataclass(frozen=True)
class MockPatient:
    fixture_id: str
    owner: str
    id: UUID
    patient_code: str
    national_id_hash: str
    full_name_ar: str
    full_name_en: str
    phone: str
    email: str
    is_active: bool = True


@dataclass(frozen=True)
class MockDoctor:
    fixture_id: str
    owner: str
    id: UUID
    provider_id: UUID


@dataclass(frozen=True)
class MockService:
    fixture_id: str
    owner: str
    id: UUID
    provider_id: UUID


@dataclass(frozen=True)
class MockSlot:
    fixture_id: str
    owner: str
    id: UUID
    provider_id: UUID
    branch_id: UUID
    doctor_id: UUID | None
    slot_date: date
    start_time: time
    end_time: time


@dataclass(frozen=True)
class MockAppointment:
    fixture_id: str
    owner: str
    id: UUID
    reference: str
    provider_id: UUID
    patient_id: UUID
    slot_id: UUID
    branch_id: UUID
    doctor_id: UUID | None
    service_id: UUID


class DataFactory:
    """One factory per test. `owner` makes each test's data distinct and identifiable."""

    def __init__(self, owner: str, seed: int = SEED) -> None:
        if not owner or not owner.strip():
            raise ValueError("Every fixture needs an owner.")
        self.owner = owner
        self.seed = seed
        self._counts: dict[str, int] = {}

    def _next(self, kind: str) -> tuple[int, str]:
        number = self._counts.get(kind, 0) + 1
        self._counts[kind] = number
        return number, f"{self.owner}:{kind}:{number}"

    def _uuid(self, label: str) -> UUID:
        return uuid5(NAMESPACE, f"{self.seed}:{label}")

    def tenant(self) -> MockTenant:
        number, fixture_id = self._next("tenant")
        digest = hashlib.sha256(f"{self.seed}:{fixture_id}".encode()).hexdigest()[:10]
        return MockTenant(fixture_id, self.owner, f"mock-tenant-{digest}-{number}")

    def provider(self, tenant: MockTenant, *, org_type: str = "clinic") -> MockProvider:
        _, fixture_id = self._next("provider")
        return MockProvider(fixture_id, self.owner, self._uuid(fixture_id), tenant.tenant_key, f"Mock Provider {fixture_id}", org_type=org_type)

    def branch(self, provider: MockProvider, *, mrn_code: str = "MOK") -> MockBranch:
        _, fixture_id = self._next("branch")
        return MockBranch(fixture_id, self.owner, self._uuid(fixture_id), provider.id, mrn_code)

    def patient(self, *, active: bool = True) -> MockPatient:
        number, fixture_id = self._next("patient")
        return MockPatient(
            fixture_id, self.owner, self._uuid(fixture_id),
            patient_code=f"MOCK{number:05d}",
            national_id_hash=hashlib.sha256(f"mock-label:{self.seed}:{fixture_id}".encode()).hexdigest(),
            full_name_ar=f"Mock Patient {number:04d}",
            full_name_en=f"Mock Patient {number:04d}",
            phone=f"+200000{number:06d}",
            email=f"mock.patient.{number}@example.invalid",
            is_active=active,
        )

    def doctor(self, provider: MockProvider) -> MockDoctor:
        _, fixture_id = self._next("doctor")
        return MockDoctor(fixture_id, self.owner, self._uuid(fixture_id), provider.id)

    def service(self, provider: MockProvider) -> MockService:
        _, fixture_id = self._next("service")
        return MockService(fixture_id, self.owner, self._uuid(fixture_id), provider.id)

    def slot(self, provider: MockProvider, branch: MockBranch, doctor: MockDoctor | None) -> MockSlot:
        number, fixture_id = self._next("slot")
        day = BASE_DATE + timedelta(days=number // 8)
        hour = 8 + number % 8
        return MockSlot(
            fixture_id, self.owner, self._uuid(fixture_id), provider.id, branch.id,
            doctor.id if doctor is not None else None, day, time(hour), time(hour, 30),
        )

    def appointment(self, provider, patient, slot, service) -> MockAppointment:
        number, fixture_id = self._next("appointment")
        identifier = self._uuid(fixture_id)
        return MockAppointment(
            fixture_id, self.owner, identifier, f"APT-MOCK-{identifier.hex[:8].upper()}",
            provider.id, patient.id, slot.id, slot.branch_id, slot.doctor_id, service.id,
        )
