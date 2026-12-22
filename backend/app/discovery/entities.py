"""The entity taxonomy: category, sensitivity level and identifying power."""
from __future__ import annotations

from dataclasses import dataclass

LEVELS = ["Public", "Internal", "Confidential", "Restricted", "Critical"]


@dataclass(frozen=True)
class Entity:
    category: str
    level: int
    role: str      # direct: names someone | quasi: narrows down | attribute | secret
    prefix: str    # token prefix
    label: str


E = Entity
ENTITIES: dict[str, Entity] = {
    "PERSON": E("Personal", 2, "direct", "PERSON", "Person name"),
    "EMAIL": E("Personal", 2, "direct", "EMAIL", "Email address"),
    "PHONE": E("Personal", 2, "direct", "PHONE", "Phone number"),
    "ADDRESS": E("Personal", 2, "direct", "ADDRESS", "Street address"),
    "IP_ADDRESS": E("Personal", 2, "direct", "IP", "IP address"),
    "ACCOUNT_NUMBER": E("Financial", 3, "direct", "ACCOUNT", "Account number"),
    "IBAN": E("Financial", 3, "direct", "IBAN", "IBAN"),
    "CREDIT_CARD": E("Financial", 3, "direct", "CARD", "Payment card"),
    "AMOUNT": E("Financial", 2, "attribute", "AMOUNT", "Amount or balance"),
    "MEDICAL_RECORD": E("Healthcare", 3, "direct", "PATIENT", "Patient or record number"),
    "DIAGNOSIS": E("Healthcare", 3, "attribute", "DIAGNOSIS", "Diagnosis or treatment"),
    "NATIONAL_ID": E("Identity", 3, "direct", "NATID", "National ID"),
    "PASSPORT": E("Identity", 3, "direct", "PASSPORT", "Passport number"),
    "DATE_OF_BIRTH": E("Identity", 2, "quasi", "BIRTHDATE", "Date of birth"),
    "PASSWORD": E("Authentication", 4, "secret", "SECRET", "Password"),
    "API_KEY": E("Authentication", 4, "secret", "SECRET", "API key or token"),
    "PRIVATE_KEY": E("Authentication", 4, "secret", "SECRET", "Private key"),
    "BIOMETRIC": E("Biometric", 4, "direct", "BIOMETRIC", "Biometric data"),
    "INSTITUTIONAL_TERM": E("Institutional", 2, "attribute", "TERM", "Institution-defined term"),
    "REFERENCE_ID": E("Institutional", 2, "direct", "REF", "Reference or unknown number"),
    "ORGANIZATION": E("Institutional", 1, "attribute", "ORG", "Organisation"),
    "SPECIAL_CATEGORY": E("Personal", 3, "attribute", "PRIVATE", "Religion, ethnicity or politics"),
    "GENDER": E("General", 1, "quasi", "GENDER", "Gender"),
    "AGE": E("General", 1, "quasi", "AGE", "Age"),
    "OCCUPATION": E("General", 1, "quasi", "JOB", "Occupation"),
    "MARITAL_STATUS": E("General", 1, "quasi", "MARITAL", "Marital status"),
    "LOCATION": E("General", 0, "quasi", "PLACE", "Country, city or branch"),
    "DATE": E("General", 0, "quasi", "DATE", "Date"),
}
SECRETS = {k for k, v in ENTITIES.items() if v.role == "secret"}


def info(entity_type: str) -> Entity:
    return ENTITIES.get(entity_type) or ENTITIES["INSTITUTIONAL_TERM"]
