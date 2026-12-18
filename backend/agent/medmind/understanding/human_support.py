"""Deterministic recognition of explicit requests to reach a person (WP-1A).

One matcher, one vocabulary and one normaliser, shared by:

* R1 - MedMindService.chat: an EXPLICIT request goes straight to the existing
  Front Desk handoff before the AI classifier runs. Tenant-aware mode only, and
  only when the tenant is entitled to human_support.transfer.
* R2 - ToolPlanValidator.validate: a planner choice of human_support.transfer
  during an active booking stage is not rejected as a contextual mismatch when
  the turn is marked entitled and the message is EXPLICIT or CUE.

Design: MEDMIND_WP1A_DETERMINISTIC_RULES_REVIEW_2026-11-13 (WP-1A-RD2).

Rules, in order:

1. A message containing a quotation mark is EXCLUDED: double quotation marks
   and guillemets anywhere, and single quotation marks unless they sit
   between two letters or digits, as an apostrophe does in "don't".
2. The message is normalised to tokens (normalize_human_support_tokens).
3. Courtesy words are stripped from both ends; "لو سمحت" is removed anywhere.
4. Exclusions, any one of which gives EXCLUDED: clinician, negation,
   hypothetical, reported speech, booking operation or sequence.
5. EXPLICIT: what remains is exactly a core phrase, or one request frame
   followed by a core phrase. Every core contains a verb asking to speak to,
   be connected to, or be called by a person; a bare noun such as "customer
   service" is never EXPLICIT on its own (WP-1A-IMPL-FIX1).
6. CUE: at most MAX_CUE_TOKENS tokens that contain a contact verb and a human
   target.
7. Otherwise NONE.

Inclusion is by whole token, or a contiguous run of whole tokens, never by
substring. Only the clinician and operation stems use substrings, and they can
only make a match less likely. Every vocabulary entry is written the way users
write it and passed through the same normaliser when this module loads, so the
stored and incoming forms cannot drift apart.

This module is pure: no I/O, no logging, no model calls, and no project
imports. It never routes anything itself; callers apply their own entitlement
and context rules.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum

# The understanding capability that the existing Front Desk handoff answers.
HUMAN_SUPPORT_CAPABILITY = "human_support.transfer"

# Understanding-context key that MedMindService sets to True only in
# tenant-aware mode when the tenant is entitled to HUMAN_SUPPORT_CAPABILITY.
# It is absent otherwise. compress_understanding_context does not forward it,
# so it never reaches a planner prompt.
HUMAN_SUPPORT_ESCAPE_CONTEXT_KEY = "human_support_escape_allowed"

# Longest message, after courtesy stripping, that can still be a CUE.
MAX_CUE_TOKENS = 12


class HumanSupportSignal(str, Enum):
    EXPLICIT = "explicit"
    CUE = "cue"
    NONE = "none"
    EXCLUDED = "excluded"


@dataclass(frozen=True, slots=True)
class HumanSupportClassification:
    signal: HumanSupportSignal
    # A short code such as "negation". Never message text.
    reason: str = ""


# ============================================================
# NORMALISATION (WP1A_NORMALIZATION_DESIGN.md section 2)
# ============================================================

# Step 0 is applied to the raw message, before step 7 turns every quotation
# mark into a space and the difference between a quotation and a request is
# lost.
#
# These are always quotation delimiters.
_QUOTE_CHARACTERS = frozenset(
    chr(code)
    for code in (
        0x0022,  # quotation mark
        0xFF02,  # fullwidth quotation mark
        0x201C,  # left double quotation mark
        0x201D,  # right double quotation mark
        0x201E,  # double low-9 quotation mark
        0x201F,  # double high-reversed-9 quotation mark
        0x00AB,  # left-pointing double angle quotation mark (guillemet)
        0x00BB,  # right-pointing double angle quotation mark (guillemet)
        0x2039,  # single left-pointing angle quotation mark
        0x203A,  # single right-pointing angle quotation mark
    )
)

# These also serve as apostrophes ("don't", "I'd", "Ahmed's"). One counts as a
# quotation delimiter unless it sits between two letters or digits. Marks are
# not paired: an unmatched delimiter still excludes the message, because the
# quotation context cannot then be established.
_SINGLE_QUOTE_CHARACTERS = frozenset(
    chr(code)
    for code in (
        0x0027,  # apostrophe
        0xFF07,  # fullwidth apostrophe
        0x2018,  # left single quotation mark
        0x2019,  # right single quotation mark (also the typographic apostrophe)
        0x201A,  # single low-9 quotation mark
        0x201B,  # single high-reversed-9 quotation mark
        0x02BC,  # modifier letter apostrophe
    )
)


def _has_quotation(
    raw: str,
) -> bool:
    for index, character in enumerate(raw):
        if character in _QUOTE_CHARACTERS:
            return True

        if character in _SINGLE_QUOTE_CHARACTERS:
            before = raw[index - 1] if index > 0 else ""
            after = raw[index + 1] if index + 1 < len(raw) else ""

            # An apostrophe sits inside a word; anything else is a delimiter.
            if not (before.isalnum() and after.isalnum()):
                return True

    return False


# Step 1: "don't" -> "do not", for every apostrophe form above, before step 7
# turns the apostrophe into a space and the negation would be lost.
_CONTRACTION = re.compile(
    "n["
    + "".join(
        re.escape(character)
        for character in sorted(_SINGLE_QUOTE_CHARACTERS)
    )
    + r"]t\b",
    re.IGNORECASE,
)

# Step 4.
_TATWEEL = chr(0x0640)  # Arabic tatweel (kashida)

# Step 5. Alef with hamza (أ إ آ) is already folded by step 2.
_LETTER_FOLDS = str.maketrans(
    {
        chr(0x0649): chr(0x064A),  # alef maqsura -> ya
        chr(0x0629): chr(0x0647),  # ta marbuta -> ha
        chr(0x0671): chr(0x0627),  # alef wasla -> alef
        chr(0x06CC): chr(0x064A),  # Persian ya -> ya
        chr(0x06A9): chr(0x0643),  # Persian kaf -> kaf
    }
)

# Step 7: anything that is neither a word character nor whitespace.
_NOT_WORD_OR_SPACE = re.compile(
    r"[^\w\s]"
)


def normalize_human_support_tokens(
    text: str,
) -> tuple[str, ...]:
    """Steps 1 to 8 of the reviewed pipeline. Deterministic and pure."""

    # 1. Contractions.
    text = _CONTRACTION.sub(
        " not",
        str(text or ""),
    )

    # 2. NFKD: harakat, shadda and sukun become combining marks, and hamza
    #    carriers split into a base letter plus a combining hamza.
    text = unicodedata.normalize(
        "NFKD",
        text,
    )

    # 2-4. Drop combining marks (Mn), format characters (Cf) such as ZWNJ and
    #      directional marks, and tatweel. Nothing is replaced with a space,
    #      so words are not split.
    text = "".join(
        character
        for character in text
        if character != _TATWEEL
        and unicodedata.category(character)
        not in ("Mn", "Cf")
    )

    # 5-6. Letter folds, then case folding.
    text = text.translate(
        _LETTER_FOLDS
    ).casefold()

    # 7. Punctuation, symbols and emoji become spaces.
    text = _NOT_WORD_OR_SPACE.sub(
        " ",
        text,
    )

    # 8. Whitespace tokens.
    return tuple(
        text.split()
    )


# ============================================================
# VOCABULARY (WP1A_R2_PHRASE_REVIEW_MATRIX.md,
#             WP1A_VALIDATOR_EXEMPTION_DESIGN.md section 3)
#
# Written as users write it; normalised once, here, at load.
# ============================================================

def _phrases(
    *texts: str,
) -> frozenset[tuple[str, ...]]:
    return frozenset(
        tokens
        for tokens in (
            normalize_human_support_tokens(text)
            for text in texts
        )
        if tokens
    )


def _stems(
    *texts: str,
) -> tuple[str, ...]:
    return tuple(
        " ".join(
            normalize_human_support_tokens(text)
        )
        for text in texts
    )


def _longest_first(
    phrases: frozenset[tuple[str, ...]],
) -> tuple[tuple[str, ...], ...]:
    return tuple(
        sorted(
            phrases,
            key=lambda phrase: (
                -len(phrase),
                phrase,
            ),
        )
    )


# Courtesy words: stripped from both ends of the message.
_COURTESY = _longest_first(
    _phrases(
        "please",
        "pls",
        "plz",
        "kindly",
        "thanks",
        "thank you",
        "لو سمحت",
        "لو سمحتي",
        "من فضلك",
        "بعد إذنك",
        "يا ريت",
        "هو",
        "طيب",
    )
)

# "لو سمحت" is removed anywhere, before the hypothetical check, so that a bare
# "لو" still signals a hypothetical.
_POLITE_IF = _longest_first(
    _phrases(
        "لو سمحت",
        "لو سمحتي",
    )
)

# At most one leading request frame, followed by a core phrase.
_FRAMES = _phrases(
    "i want to",
    "i would like to",
    "i'd like to",
    "i need to",
    "i wanna",
    "can i",
    "could i",
    "may i",
    "let me",
    "can",
    "could",
    "عايز",
    "عاوز",
    "عايزة",
    "عاوزة",
    "محتاج",
    "محتاجة",
    "ممكن",
    "ينفع",
    "حابب",
    "حابة",
)

# Whole-message core phrases (EXPLICIT).
_CORES = _phrases(
    # English
    "talk to a human",
    "speak to a human",
    "talk to someone",
    "speak to someone",
    "talk to somebody",
    "talk to a person",
    "speak to a person",
    "talk to a real person",
    "talk to an agent",
    "speak to an agent",
    "talk to staff",
    "talk to a staff member",
    "talk to reception",
    "talk to the receptionist",
    "talk to the front desk",
    "talk to customer service",
    "talk to a manager",
    "speak to a manager",
    "transfer me to reception",
    "transfer me to the front desk",
    "transfer me to customer service",
    "transfer me to a human",
    "connect me to reception",
    "connect me to the front desk",
    "connect me to a human",
    "someone call me back",
    # Egyptian Arabic
    "أكلم حد",
    "أتكلم مع حد",
    "أكلم موظف",
    "أكلم بني آدم",
    "أكلم إنسان",
    "أكلم إنسان حقيقي",
    "أكلم الاستقبال",
    "أكلم حد مسؤول",
    "أكلم حد مسئول",
    "أكلم المدير",
    "حولني لموظف",
    "حولني للاستقبال",
    "حولني على الاستقبال",
    "حولني لخدمة العملاء",
    "حولني لحد",
    "وصلني بالاستقبال",
    "وصلني بموظف",
    "وصلني بحد",
    "خلي حد يكلمني",
    "خلي حد من الفرع يكلمني",
    "حد يكلمني",
)

# Whole-message phrases that would count as EXPLICIT with no frame and no verb.
# Intentionally empty since WP-1A-IMPL-FIX1. The former entries ("human agent",
# "live agent", "real person", "customer service", "خدمة العملاء") only name a
# role, a person or a department and do not themselves ask to speak to anyone.
# They remain human targets for CUE, and the core phrases with a verb remain.
_STANDALONE: frozenset[tuple[str, ...]] = frozenset()

# CUE: a contact verb (base forms only for English) ...
_CONTACT_VERBS = _phrases(
    "talk",
    "speak",
    "chat",
    "connect",
    "transfer",
    "call",
    "contact",
    "reach",
    "أكلم",
    "كلم",
    "كلمني",
    "أتكلم",
    "نتكلم",
    "يكلمني",
    "تكلمني",
    "يكلموني",
    "تكلموني",
    "كلموني",
    "حولني",
    "حولوني",
    "تحولني",
    "تحولوني",
    "وصلني",
    "وصلوني",
    "توصلني",
    "توصلوني",
)

# ... and a human target. "لحد" (also "until") and "بحد" (as in "بحد أقصى")
# are deliberately absent; they appear only inside exact core phrases.
_HUMAN_TARGETS = _phrases(
    "human",
    "person",
    "someone",
    "somebody",
    "anyone",
    "anybody",
    "agent",
    "representative",
    "operator",
    "staff",
    "employee",
    "receptionist",
    "reception",
    "manager",
    "supervisor",
    "front desk",
    "customer service",
    "real person",
    "staff member",
    "حد",
    "موظف",
    "موظفة",
    "الموظف",
    "الموظفة",
    "لموظف",
    "بموظف",
    "إنسان",
    "بني آدم",
    "الاستقبال",
    "للاستقبال",
    "بالاستقبال",
    "استقبال",
    "خدمة العملاء",
    "لخدمة العملاء",
    "بخدمة العملاء",
    "مدير",
    "المدير",
    "للمدير",
    "مسؤول",
    "المسؤول",
    "مسئول",
    "المسئول",
)

# Exclusion: clinician. Stems match inside a token; short abbreviations match
# whole tokens only ("dr" is inside "address").
_CLINICIAN_STEMS = _stems(
    "doctor",
    "physician",
    "nurse",
    "dentist",
    "surgeon",
    "specialist",
    "consultant",
    "therapist",
    "dermatolog",
    "pediatric",
    "دكتور",
    "دكاتر",
    "طبيب",
    "أطبا",
    "استشاري",
    "أخصائي",
    "ممرض",
)

_CLINICIAN_TOKENS = _phrases(
    "dr",
    "doc",
)

# Exclusion: negation, by whole token, plus Arabic م...ش forms such as
# "ماعايزش", "متحولنيش", "محدش" and "مفيش".
_NEGATION_TOKENS = _phrases(
    "not",
    "no",
    "never",
    "cannot",
    "dont",
    "cant",
    "wont",
    "without",
    "stop",
    "nobody",
    "nothing",
    "مش",
    "مو",
    "ما",
    "لا",
    "بلاش",
    "مبلاش",
    "ولا",
)

_ARABIC_NEGATION_PREFIX = chr(0x0645)  # meem
_ARABIC_NEGATION_SUFFIX = chr(0x0634)  # sheen

# Arabic writes the conjunctions waw ("and") and feh ("so") joined to the next
# word, as in "ومش" or "فمش". For the negation check only, each token is also
# tried with one such prefix removed. This can only add exclusions.
_ARABIC_JOINED_CONJUNCTIONS = (
    chr(0x0648),  # waw
    chr(0x0641),  # feh
)

# Exclusion: hypothetical, by whole token.
_HYPOTHETICAL_TOKENS = _phrases(
    "if",
    "suppose",
    "supposing",
    "imagine",
    "hypothetically",
    "whether",
    "لو",
    "افرض",
    "افترض",
    "تخيل",
)

# Exclusion: reported speech or past reference, by whole token. Whole-token
# matching is required: "قبل" is inside "الاستقبال".
_REPORTED_TOKENS = _phrases(
    "asked",
    "said",
    "told",
    "mentioned",
    "earlier",
    "yesterday",
    "before",
    "already",
    "previously",
    "قلت",
    "قولت",
    "طلبت",
    "امبارح",
    "قبل",
)

# Exclusion: booking operation (stems match inside a token) ...
_OPERATION_STEMS = _stems(
    "book",
    "appointment",
    "reserv",
    "cancel",
    "reschedul",
    "slot",
    "حجز",
    "ميعاد",
    "معاد",
    "الغي",
    "الغا",
    "كمل",
)

# ... or a sequence, by whole token or run of tokens. "أجل" is whole-token
# only, because it is inside "عاجل" (urgent).
_OPERATION_SEQUENCES = _phrases(
    "then",
    "continue",
    "أجل",
    "أجله",
    "أجلها",
    "تأجيل",
    "بعدين",
    "وبعدين",
    "بعد كده",
)


# ============================================================
# MATCHING
# ============================================================

def _contains_sequence(
    tokens: tuple[str, ...],
    phrase: tuple[str, ...],
) -> bool:
    size = len(phrase)

    if size == 0 or size > len(tokens):
        return False

    return any(
        tokens[index:index + size] == phrase
        for index in range(
            len(tokens) - size + 1
        )
    )


def _contains_any_sequence(
    tokens: tuple[str, ...],
    phrases: frozenset[tuple[str, ...]],
) -> bool:
    return any(
        _contains_sequence(
            tokens,
            phrase,
        )
        for phrase in phrases
    )


def _contains_any_stem(
    tokens: tuple[str, ...],
    stems: tuple[str, ...],
) -> bool:
    return any(
        stem and stem in token
        for token in tokens
        for stem in stems
    )


def _remove_anywhere(
    tokens: tuple[str, ...],
    phrases: tuple[tuple[str, ...], ...],
) -> tuple[str, ...]:
    result = tokens
    changed = True

    while changed:
        changed = False

        for phrase in phrases:
            size = len(phrase)

            for index in range(
                len(result) - size + 1
            ):
                if result[index:index + size] == phrase:
                    result = (
                        result[:index]
                        + result[index + size:]
                    )
                    changed = True
                    break

            if changed:
                break

    return result


def _strip_courtesy(
    tokens: tuple[str, ...],
) -> tuple[str, ...]:
    result = _remove_anywhere(
        tokens,
        _POLITE_IF,
    )
    changed = True

    while changed and result:
        changed = False

        for phrase in _COURTESY:
            size = len(phrase)

            if size > len(result):
                continue

            if result[:size] == phrase:
                result = result[size:]
                changed = True
                break

            if result[-size:] == phrase:
                result = result[:-size]
                changed = True
                break

    return result


def _negation_forms(
    token: str,
) -> tuple[str, ...]:
    if (
        len(token) > 2
        and token[0] in _ARABIC_JOINED_CONJUNCTIONS
    ):
        return (token, token[1:])

    return (token,)


def _is_arabic_circumfix_negation(
    token: str,
) -> bool:
    return (
        len(token) >= 4
        and token.startswith(_ARABIC_NEGATION_PREFIX)
        and token.endswith(_ARABIC_NEGATION_SUFFIX)
    )


def _has_negation(
    tokens: tuple[str, ...],
) -> bool:
    if _contains_any_sequence(
        tokens,
        _NEGATION_TOKENS,
    ):
        return True

    return any(
        (form,) in _NEGATION_TOKENS
        or _is_arabic_circumfix_negation(form)
        for token in tokens
        for form in _negation_forms(token)
    )


def _is_explicit(
    tokens: tuple[str, ...],
) -> bool:
    if tokens in _STANDALONE or tokens in _CORES:
        return True

    for frame in _FRAMES:
        size = len(frame)

        if (
            len(tokens) > size
            and tokens[:size] == frame
            and tokens[size:] in _CORES
        ):
            return True

    return False


_NONE = HumanSupportClassification(
    signal=HumanSupportSignal.NONE,
)


def _excluded(
    reason: str,
) -> HumanSupportClassification:
    return HumanSupportClassification(
        signal=HumanSupportSignal.EXCLUDED,
        reason=reason,
    )


def classify_human_support_message(
    message: str,
) -> HumanSupportClassification:
    """Classify one user message. The same input always gives the same result."""

    raw = str(message or "")

    if _has_quotation(raw):
        return _excluded("quote")

    tokens = _strip_courtesy(
        normalize_human_support_tokens(raw)
    )

    if not tokens:
        return _NONE

    if (
        _contains_any_stem(tokens, _CLINICIAN_STEMS)
        or _contains_any_sequence(tokens, _CLINICIAN_TOKENS)
    ):
        return _excluded("clinician")

    if _has_negation(tokens):
        return _excluded("negation")

    if _contains_any_sequence(
        tokens,
        _HYPOTHETICAL_TOKENS,
    ):
        return _excluded("hypothetical")

    if _contains_any_sequence(
        tokens,
        _REPORTED_TOKENS,
    ):
        return _excluded("reported")

    if (
        _contains_any_stem(tokens, _OPERATION_STEMS)
        or _contains_any_sequence(tokens, _OPERATION_SEQUENCES)
    ):
        return _excluded("operation")

    if _is_explicit(tokens):
        return HumanSupportClassification(
            signal=HumanSupportSignal.EXPLICIT,
        )

    if not (
        _contains_any_sequence(tokens, _CONTACT_VERBS)
        and _contains_any_sequence(tokens, _HUMAN_TARGETS)
    ):
        return _NONE

    if len(tokens) > MAX_CUE_TOKENS:
        return HumanSupportClassification(
            signal=HumanSupportSignal.NONE,
            reason="too_long",
        )

    return HumanSupportClassification(
        signal=HumanSupportSignal.CUE,
    )
