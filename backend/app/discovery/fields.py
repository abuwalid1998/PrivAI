"""What a column or JSON key says about its values (English and Arabic)."""
from __future__ import annotations

import re
from functools import lru_cache

_AR = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", **{chr(c): None for c in range(0x64B, 0x653)}, "ـ": None})


@lru_cache(4096)
def words(name: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name).translate(_AR)
    return " ".join(re.sub(r"[^\w\u0600-\u06FF]+|_", " ", s).lower().split())


WHO = r"(?:customer|client|patient|employee|holder|account holder|card ?holder|beneficiary|owner|person|payee|payer|recipient|sender|applicant|insured|member|student|staff|guardian|spouse|father|mother|contact|doctor|physician|borrower|depositor|citizen|user)"
_NUM = r"(?:id|no|num|number|nr|ref|reference|code|#)"

RULES: list[tuple[str, re.Pattern]] = [(e, re.compile(p)) for e, p in [
    ("PASSWORD", r"\b(password|passwd|pwd|passcode|passphrase|pin|pin code|cvv|cvc|otp)\b|كلمه (المرور|السر)|الرقم السري"),
    ("API_KEY", r"\b(api key|access key|secret|client secret|(access|auth|refresh|session|bearer|api) token|token|credentials?)\b"),
    ("PRIVATE_KEY", r"\bprivate key\b"),
    ("BIOMETRIC", r"\b(finger ?prints?|(face|voice|iris) ?(embedding|print|template|scan|encoding)?s?|embeddings?|biometrics?)\b$|بصمه"),
    ("IP_ADDRESS", r"\bip( address)?\b"),
    ("EMAIL", r"\b(e ?mail|mail)\b|البريد|الايميل"),
    ("DATE_OF_BIRTH", r"\b(date of birth|dob|birth ?(date|day)|birth|born)\b|الميلاد"),
    ("NATIONAL_ID", r"\b(national (id|no|number|identity)|id (number|no|card)|identity( (number|no|card))?|ssn|social security.*|(citizen|civil) id|nid)\b|الهويه|هويه|الرقم الوطني"),
    ("PASSPORT", r"\bpassport\b|جواز"),
    ("IBAN", r"\biban\b|ايبان"),
    ("CREDIT_CARD", r"\b((credit|debit|payment) card|card (number|no|num)|pan)\b|^card$|رقم البطاقه|بطاقه"),
    ("MEDICAL_RECORD", rf"\b(patient {_NUM}|mrn|medical record( {_NUM})?|chart {_NUM})\b|رقم المريض|الملف الطبي"),
    ("DIAGNOSIS", r"\b(diagnos[ie]s|disease|medical (history|condition)|condition|treatment|medications?|prescriptions?|allerg(y|ies)|symptoms?|icd ?(10)?( code)?|lab results?)\b|تشخيص|المرض|العلاج|الدواء"),
    ("AMOUNT", r"\b(balance|amount|salary|income|wage|turnover|revenue|limit|deposits?|withdrawals?|price|fees?|cost|overdraft|instal?lment|premium|interest)\b|رصيد|المبلغ|مبلغ|راتب|الدخل|القيمه"),
    ("PERSON", rf"\b({WHO}|full|first|last|middle|family|given|sur|maiden|account|contact|legal|display) ?name\b|\bsurname\b|^names?$|^{WHO}s?$|^name (en|ar|english|arabic)$|^(الاسم|اسم|العميل|الزبون|المريض|الموظف|المستفيد|الطالب)( (الكامل|الاول|العايله|الرباعي))?$|اسم (العميل|الزبون|المريض|الموظف|المستفيد|الاب|الام|العايله|صاحب الحساب|الطالب)"),
    ("ACCOUNT_NUMBER", rf"\b(account|acct|acc)s?( {_NUM})?$|\b(from|to|debit|credit) (account|acct)\b|رقم الحساب|^الحساب$|^حساب$"),
    ("PHONE", r"\b(phone|mobile|tel|telephone|cell|cellphone|fax|whatsapp|msisdn)\b|هاتف|الجوال|جوال|موبايل"),
    ("ADDRESS", r"\b(address|street|po box|postal address)\b|العنوان|عنوان|الشارع"),
    ("REFERENCE_ID", rf"\b({WHO}|policy|claim|insurance|contract|transaction|txn|invoice|case|file|loan|cheque|check|order|record|document|licen[cs]e|vehicle|plate|tax|device) ?{_NUM}\b|^(id|uuid|guid|ref|reference|reference {_NUM}|serial( {_NUM})?|user ?name|login)$|رقم (العميل|المعامله|الملف|المرجع|العقد|المطالبه)"),
    ("SPECIAL_CATEGORY", r"\b(religion|ethnicity|race|political.*|sexual orientation|union member.*)\b|الديانه"),
    ("GENDER", r"\b(gender|sex)\b|الجنس"),
    ("AGE", r"^age( years)?$|^(customer|patient|client) age$|العمر"),
    ("MARITAL_STATUS", r"\bmarital\b|الحاله الاجتماعيه"),
    ("OCCUPATION", r"\b(occupation|profession|job( title)?|employer)\b|المهنه|الوظيفه"),
    ("LOCATION", r"\b(country|city|town|region|governorate|province|state|district|location|branch|nationality|zip|postcode|postal code)\b|الدوله|دوله|المدينه|مدينه|الفرع|المحافظه|الجنسيه"),
    ("DATE", r"\b(date|datetime|timestamp|time|created at|updated at|opened|closed at|last seen|since)\b|تاريخ"),
    ("AMOUNT", r"\b(total|sum|value|credit|debit|payment|paid|loan|spend|spent)$"),
]]
# Fields whose own name proves they hold plain descriptors, so numbers in them are not identifiers.
BENIGN = re.compile(r"\b(type|status|category|currency|count|quantity|qty|year|month|rate|score|percent(age)?|days|product|channel|department|segment|description|population|units?|index|rank|level)\b|العمله|النوع|الحاله|عدد|القسم")


@lru_cache(4096)
def classify(name: str) -> str | None:
    w = words(name)
    if not w:
        return None
    for etype, rx in RULES:
        if rx.search(w):
            if BENIGN.search(w) and etype in {"ACCOUNT_NUMBER", "PERSON", "REFERENCE_ID", "AMOUNT", "CREDIT_CARD", "DATE",
                                              "LOCATION", "PASSPORT", "NATIONAL_ID", "MARITAL_STATUS"} and etype != "MARITAL_STATUS":
                return None
            return etype
    return None


def benign(name: str) -> bool:
    return bool(BENIGN.search(words(name)))


def plausible(etype: str, value) -> str | None:
    """Does the value fit what the header claims? Returns the type to use."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    digits, letters = any(c.isdigit() for c in text), any(c.isalpha() for c in text)
    if etype == "PERSON":
        return "PERSON" if letters and not digits and "@" not in text else "REFERENCE_ID" if digits else None
    if etype in {"ACCOUNT_NUMBER", "CREDIT_CARD", "PHONE", "NATIONAL_ID", "IBAN"}:
        return etype if digits else None
    if etype == "AMOUNT":
        return etype if digits else None
    return etype
