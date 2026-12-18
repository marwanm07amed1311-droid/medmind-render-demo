"""ORM models. Importing this package registers every table on `Base.metadata`."""

from app.models.provider import (
    Provider,
)
from app.models.branch import (
    Branch,
)
from app.models.specialty import (
    Specialty,
)
from app.models.department import (
    Department,
    DepartmentSpecialty,
)
from app.models.service import (
    Service,
    ServiceSpecialty,
)
from app.models.doctor import (
    Doctor,
    DoctorBranch,
    DoctorService,
    DoctorVerificationDecision,
)
from app.models.scheduling import (
    DoctorWorkingHour,
    DoctorScheduleException,
    DoctorAvailabilitySlot,
)
from app.models.patient import (
    Patient,
)
from app.models.patient_provider_profile import (
    PatientProviderProfile,
)
from app.models.patient_branch_profile import (
    PatientBranchProfile,
)
from app.models.sequences import (
    BranchMRNSequence,
    PatientNumberSequence,
)
from app.models.appointment import (
    Appointment,
    AppointmentStatusHistory,
)
from app.models.reminder import (
    Reminder,
)
from app.models.auth import (
    UserAccount,
    ProviderMembership,
)
from app.models.staff_audit_log import (
    StaffAuditLog,
)
from app.models.idempotency import (
    IdempotencyRequest,
)
from app.models.ehr_encounter import (
    EHREncounter,
)
from app.models.diagnostic_attachment import (
    DiagnosticAttachment,
)
from app.models.lab_report import (
    LabReport,
)
from app.models.lab_result import (
    LabResult,
)
from app.models.radiology_report import (
    RadiologyReport,
)
from app.models.diagnostic_assessment import (
    DiagnosticAssessment,
)

from app.models.patient_condition import (
    PatientCondition,
)
from app.models.patient_allergy import (
    PatientAllergy,
)
from app.models.patient_medication import (
    PatientMedication,
)
from app.models.clinical_note import (
    ClinicalNote,
)
from app.models.patient_access_grant import (
    PatientAccessGrant,
)

from app.models.patient_consent import (
    PatientConsent,
    PatientCommunicationPreference,
)
from app.models.outbound_call import (
    OutboundCall,
    OutboundCallAttempt,
    OutboundCallEvent,
)
from app.models.conversation import (
    ConversationSession,
    HumanEscalation,
)
from app.models.provider_admin import (
    ProviderStatusHistory,
    ProviderRelationship,
)
from app.models.booking_attempt import (
    BookingAttempt,
)

# Clinical network (P0.1 to P1). Imported here so Alembic and the tests see every table.
from app.models.identity import (
    BreakGlassEvent,
    IdentityVerificationToken,
    PatientAccount,
    PatientContact,
    PatientEmergencyContact,
    PatientIdentifier,
    Permission,
    ProviderInvitation,
    RefreshToken,
    RevokedAccessToken,
    Role,
    RolePermission,
    StaffBranchAssignment,
    UserMfaFactor,
    UserRoleAssignment,
    UserSession,
)
from app.models.clinical_orders import (
    LabOrder,
    LabOrderItem,
    ProviderServiceAgreement,
    ProviderServiceAgreementItem,
    RadiologyOrder,
    RadiologyStudy,
    Referral,
    ServiceCatalogEntry,
    ServiceRequest,
    Specimen,
)
from app.models.diagnostic_reports import (
    DiagnosticAIReview,
    DiagnosticReport,
    MedicalDocument,
    PatientIdentityVerification,
    ReportAccessGrant,
    ReportReview,
    ReportRevision,
)
from app.models.patient_record import (
    PatientRecordIndex,
    RecordReleaseEvent,
    ServiceEvent,
)
from app.models.messaging import (
    BackgroundJob,
    InboxEvent,
    NotificationDeliveryLog,
    NotificationJob,
    NotificationTemplate,
    OutboxEvent,
    PatientNotificationPreference,
    WebhookReceipt,
)
from app.models.clinical_depth import (
    AppointmentCancellationReason,
    AppointmentType,
    ClinicalAIAuditEvent,
    ClinicalExtraction,
    ClinicalNoteReview,
    ClinicalNoteVersion,
    ConsultationSession,
    ConsultationTranscript,
    Diagnosis,
    EncounterParticipant,
    MedicalHistoryEntry,
    MedicationOrder,
    SoapNoteDraft,
    TranscriptSegment,
    TreatmentPlan,
    VitalSign,
)
from app.models.compliance import (
    AgentExecutionLog,
    AgentToolCall,
    ConversationMessage,
    DataAccessRequest,
    DataRetentionPolicy,
    DoctorSpecialty,
    ExternalIdentifier,
    ExternalSystem,
    FhirResourceMapping,
    InboundVoiceCall,
    IntegrationCredential,
    ProviderSetting,
    SecurityEventRecord,
)

__all__ = [
    "Provider",
    "Branch",
    "Specialty",
    "Department",
    "DepartmentSpecialty",
    "Service",
    "ServiceSpecialty",
    "Doctor",
    "DoctorBranch",
    "DoctorService",
    "DoctorVerificationDecision",
    "DoctorWorkingHour",
    "DoctorScheduleException",
    "DoctorAvailabilitySlot",
    "Patient",
    "PatientProviderProfile",
    "PatientBranchProfile",
    "BranchMRNSequence",
    "PatientNumberSequence",
    "Appointment",
    "AppointmentStatusHistory",
    "Reminder",
    "UserAccount",
    "ProviderMembership",
    "StaffAuditLog",
    "IdempotencyRequest",
    "EHREncounter",
    "DiagnosticAttachment",
    "LabReport",
    "LabResult",
    "RadiologyReport",
    "DiagnosticAssessment",
    "PatientCondition",
    "PatientAllergy",
    "PatientMedication",
    "ClinicalNote",
    "PatientAccessGrant",
    "PatientConsent",
    "PatientCommunicationPreference",
    "OutboundCall",
    "OutboundCallAttempt",
    "OutboundCallEvent",
    "ConversationSession",
    "HumanEscalation",
    "ProviderStatusHistory",
    "ProviderRelationship",
    "BookingAttempt",
]

# ORM integrity guards (hash chain, append-only, immutable released content).
from app.models import guards as _guards  # noqa: E402,F401  (registers listeners)

__all__ += [
    "BreakGlassEvent",
    "IdentityVerificationToken",
    "PatientAccount",
    "PatientContact",
    "PatientEmergencyContact",
    "PatientIdentifier",
    "Permission",
    "ProviderInvitation",
    "RefreshToken",
    "RevokedAccessToken",
    "Role",
    "RolePermission",
    "StaffBranchAssignment",
    "UserMfaFactor",
    "UserRoleAssignment",
    "UserSession",
    "LabOrder",
    "LabOrderItem",
    "ProviderServiceAgreement",
    "ProviderServiceAgreementItem",
    "RadiologyOrder",
    "RadiologyStudy",
    "Referral",
    "ServiceCatalogEntry",
    "ServiceRequest",
    "Specimen",
    "DiagnosticAIReview",
    "DiagnosticReport",
    "MedicalDocument",
    "PatientIdentityVerification",
    "ReportAccessGrant",
    "ReportReview",
    "ReportRevision",
    "PatientRecordIndex",
    "RecordReleaseEvent",
    "ServiceEvent",
    "BackgroundJob",
    "InboxEvent",
    "NotificationDeliveryLog",
    "NotificationJob",
    "NotificationTemplate",
    "OutboxEvent",
    "PatientNotificationPreference",
    "WebhookReceipt",
    "AppointmentCancellationReason",
    "AppointmentType",
    "ClinicalAIAuditEvent",
    "ClinicalExtraction",
    "ClinicalNoteReview",
    "ClinicalNoteVersion",
    "ConsultationSession",
    "ConsultationTranscript",
    "Diagnosis",
    "EncounterParticipant",
    "MedicalHistoryEntry",
    "MedicationOrder",
    "SoapNoteDraft",
    "TranscriptSegment",
    "TreatmentPlan",
    "VitalSign",
    "AgentExecutionLog",
    "AgentToolCall",
    "ConversationMessage",
    "DataAccessRequest",
    "DataRetentionPolicy",
    "DoctorSpecialty",
    "ExternalIdentifier",
    "ExternalSystem",
    "FhirResourceMapping",
    "InboundVoiceCall",
    "IntegrationCredential",
    "ProviderSetting",
    "SecurityEventRecord",
]
