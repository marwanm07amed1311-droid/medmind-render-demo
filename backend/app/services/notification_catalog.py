"""The neutral notification templates seeded by migration k5f7b9d1e3a4 (same rows, same ids).

Wording rule (gap analysis 5.7): no values, diagnoses, identifiers or links; the
CHECK constraint CK_notification_templates_neutral refuses '{' and 'http'.
"""

from __future__ import annotations

from uuid import UUID, uuid5

from sqlalchemy.orm import Session

NAMESPACE = UUID("5d0c1b3e-6f2a-4c55-9a1e-6d3b2f0a9e11")
CHANNELS = ("in_app", "push", "sms", "whatsapp", "email")
TEMPLATES = [
    ("lab_report_ready", "lab.report.released", "ar", "تقرير المعمل جاهز", "تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه."),
    ("lab_report_ready", "lab.report.released", "en", "Laboratory report ready", "Your laboratory report is ready. Sign in to MedMind to view it."),
    ("radiology_report_ready", "radiology.report.released", "ar", "تقرير الأشعة جاهز", "تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه."),
    ("radiology_report_ready", "radiology.report.released", "en", "Imaging report ready", "Your imaging report is ready. Sign in to MedMind to view it."),
    ("report_amended", "report.amended", "ar", "تم تحديث تقرير", "تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه."),
    ("report_amended", "report.amended", "en", "A report was updated", "One of your reports was updated. Sign in to MedMind to view it."),
    ("medical_record_released", "service.released", "ar", "سجل طبي جديد", "يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه."),
    ("medical_record_released", "service.released", "en", "New medical record", "A new medical record is available. Sign in to MedMind to view it."),
]


def template_id(code: str, channel: str, locale: str) -> UUID:
    return uuid5(NAMESPACE, f"tpl:{code}:{channel}:{locale}")


def seed_templates(session: Session) -> None:
    from app.models.messaging import NotificationTemplate

    for code, event, locale, title, body in TEMPLATES:
        for channel in CHANNELS:
            tid = template_id(code, channel, locale)
            if session.get(NotificationTemplate, tid) is None:
                session.add(NotificationTemplate(
                    id=tid, code=code, event_type=event, channel=channel, locale=locale, title_text=title, body_text=body, is_active=True,
                ))
    session.commit()
