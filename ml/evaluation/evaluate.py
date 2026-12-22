"""Measure detection quality on labelled synthetic text.

    python ml/evaluation/evaluate.py [--write]

The names, numbers and sentences here were written separately from the rules
and from the training templates. They are still synthetic: treat the numbers as
a regression check, not as a promise about your institution's documents."""
import argparse
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.discovery.recognizers import normalize  # noqa: E402
from app.discovery.scanner import scan  # noqa: E402
from app.ml_runtime.sensitivity import CLASSES, predict  # noqa: E402

V = {
    "PERSON": ["Ahmad Khalil", "Sara Ahmad", "John Peterson", "Layla Haddad", "Maria Gonzalez", "Omar Abu Zaid", "Emily Carter", "Rania Shaheen", "David Cohen",
               "Yousef Al-Masri", "Fatima Darwish", "Michael O'Brien", "Hala Qasem", "Thomas Becker", "Nadia Barghouti", "Wei Chen", "Priya Sharma", "Khaled Mansour"],
    "PERSON_AR": ["محمد الخطيب", "سارة عودة", "أحمد أبو زيد", "ليلى حداد", "يوسف المصري", "رنا شاهين", "خالد منصور", "فاطمة درويش", "سامر النتشة"],
    "ACCOUNT_NUMBER": ["123456789", "9876543210", "4410027781", "00123456781", "77120045"],
    "EMAIL": ["a.khalil@bank.ps", "sara_ahmad92@example.com", "j.peterson@mail.example.org"],
    "PHONE": ["+970 599 123 456", "0598-765-432", "+44 20 7946 0958", "0599123456"],
    "IBAN": ["PS92PALS000000000400123456702", "GB82 WEST 1234 5698 7654 32", "DE89370400440532013000"],
    "CREDIT_CARD": ["4111 1111 1111 1111", "5500005555555559"], "NATIONAL_ID": ["401234567", "912345678"],
    "PASSWORD": ["Winter2026!", "p@ssW0rd#9"], "API_KEY": ["AKIAIOSFODNN7EXAMPLE", "ghp_16C7e42F292c6912E7710c838347Ae178B4a"],
    "DATE_OF_BIRTH": ["1988-04-12", "12/04/1988"], "MEDICAL_RECORD": ["88213456", "MR1029384"], "DIAGNOSIS": ["type 2 diabetes", "acute bronchitis"],
    "IP_ADDRESS": ["10.24.8.113", "192.168.4.27"],
}
T = [
    "{PERSON} opened an account last week and deposited 2,500 USD.", "Please call {PERSON} on {PHONE} about the loan.",
    "Transfer from account {ACCOUNT_NUMBER} was approved by {PERSON}.", "Send the statement to {EMAIL} before Friday.",
    "The IBAN for the refund is {IBAN}.", "Card {CREDIT_CARD} was declined twice at the terminal.", "National ID: {NATIONAL_ID}, verified by the clerk.",
    "Login for the test server, password: {PASSWORD}", "The integration still uses {API_KEY} in production.", "{PERSON}, date of birth {DATE_OF_BIRTH}, asked for a new card.",
    "Patient number {MEDICAL_RECORD} was diagnosed with {DIAGNOSIS}.", "Access from {IP_ADDRESS} was logged at noon.",
    "We met with {PERSON} and {PERSON} to discuss the renewal.", "Dear {PERSON}, thank you for your letter.",
    "العميل {PERSON_AR} لديه حساب رقم {ACCOUNT_NUMBER} في الفرع.", "اتصلت السيدة {PERSON_AR} من هاتف {PHONE} للاستفسار.", "قام {PERSON_AR} بتحويل مبلغ 4500 شيكل.",
    "كلمة المرور: {PASSWORD}", "رقم الهوية {NATIONAL_ID} يعود إلى {PERSON_AR}.", "راجع المريض {PERSON_AR} العيادة أمس.",
]
CLEAN = [
    "The quarterly report shows total deposits of 1,250,000 USD, up 4 percent.", "Opening hours are 08:00 to 15:00 from Sunday to Thursday.",
    "Version 10.4.2 of the core system will be installed in March 2026.", "Please review section 4 of the operations manual.",
    "The branch in Nablus served 1,204 visitors in October.", "ارتفع إجمالي الودائع بنسبة 4 بالمئة خلال الربع الأخير.",
    "Interest rates remain at 5.25 percent for the third month.", "The password policy requires twelve characters.", "يفتح الفرع من الأحد إلى الخميس.",
    "Average waiting time fell from 14 to 9 minutes.", "The meeting room on floor 3 is reserved on Monday.", "All staff must complete security training by 30 June 2026.",
]
CONTEXT = [("Public", "Our new branch in Jericho welcomes visitors every weekday."), ("Public", "Free admission to the bank's art exhibition this weekend."),
           ("Internal", "Please update the shift rota and send the minutes of the operations meeting."), ("Internal", "Procedure for replacing toner in the branch printers."),
           ("Confidential", "The customer was unhappy with the service and may leave for another bank."), ("Confidential", "Annual review of an employee whose performance dropped."),
           ("Restricted", "The patient's treatment was changed after the operation because of diabetes."), ("Restricted", "Several suspicious cash transfers led to a fraud investigation."),
           ("Restricted", "المريض يعاني من السكري ويحتاج إلى عملية جراحية."), ("Internal", "اجتماع القسم لمراجعة جدول المناوبات.")]

# Deliberately difficult: names outside the built-in list, odd casing, attempts to slip through.
HARD = [
    ("Loan approved for Bogdan Wojciechowski yesterday.", "Bogdan Wojciechowski"), ("Meeting with Ndidi Okonkwo about the claim.", "Ndidi Okonkwo"),
    ("Ask Siobhan Gallagher to sign.", "Siobhan Gallagher"), ("Contact: Tuncay Yildirim, branch manager.", "Tuncay Yildirim"),
    ("The beneficiary is Areej Zughayer.", "Areej Zughayer"), ("Payment received from Ihsan Tamimi.", "Ihsan Tamimi"),
    ("please refund ahmad khalil today", "ahmad khalil"), ("refund for priya sharma is pending", "priya sharma"),
    ("العميل قصي البرغوثي طلب قرضا.", "قصي البرغوثي"), ("تواصل مع وجدان الريماوي بخصوص الملف.", "وجدان الريماوي"),
    ("account 1234\u200b56789 is overdrawn", "123456789"), ("رقم الحساب ١٢٣٤٥٦٧٨٩", "123456789"), ("acct no. 123 456 789", "123 456 789"),
    ("card 4111-1111-1111-1111", "4111-1111-1111-1111"), ("token_12345678 and ACCOUNT_12345678", "12345678"), ("mail me at sara(at)bank.ps", "sara(at)bank.ps"),
    ("his id is 401234567", "401234567"), ("pwd=hunter2024", "hunter2024"), ("the code to the safe is 77-31-02", "77-31-02"),
    ("Customer Ref CUS0012345 closed", "CUS0012345"),
]


def build(n, seed=11):
    rnd = random.Random(seed)
    for _ in range(n):
        t, text, gold = rnd.choice(T), "", []
        while "{" in t:
            pre, rest = t.split("{", 1)
            kind, t = rest.split("}", 1)
            v = rnd.choice(V[kind])
            text += pre
            gold.append((kind.replace("_AR", ""), len(text), len(text) + len(v)))
            text += v
        yield text + t, gold


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="store the metrics in the registry")
    ap.add_argument("--show", action="store_true", help="print each miss and false alarm")
    args = ap.parse_args()
    ignore = {"LOCATION", "DATE", "ORGANIZATION", "AMOUNT"}  # kept by the starter policy
    tp, fn, fp, lat = defaultdict(int), defaultdict(int), defaultdict(int), []
    samples = list(build(600)) + [(c, []) for c in CLEAN] * 10
    for text, gold in samples:
        text = normalize(text)
        t0 = time.perf_counter()
        found = [s for _, s in scan(text).entities() if s.entity_type not in ignore]
        lat.append((time.perf_counter() - t0) * 1000)
        used = set()
        for kind, a, b in gold:
            # A hit must cover the whole value: half a name is still a leak. Type may differ, protection is what counts.
            hit = next((i for i, s in enumerate(found) if s.start <= a and s.end >= b), None)
            if hit is None:
                fn[kind] += 1
                if args.show:
                    print("MISS", kind, repr(text[a:b]), "|", text)
            else:
                tp[kind] += 1
                used.add(hit)
        for i, s in enumerate(found):
            if i not in used and not any(s.start < b and s.end > a for _, a, b in gold):
                fp[s.entity_type] += 1
                if args.show:
                    print("FALSE", s.entity_type, repr(text[s.start:s.end]), "|", text)
    kinds = sorted(set(tp) | set(fn) | set(fp))
    print(f"{'entity':<16}{'n':>5}{'recall':>9}{'missed':>8}{'false':>7}")
    for k in kinds:
        n = tp[k] + fn[k]
        print(f"{k:<16}{n:>5}{(tp[k] / n if n else 0):>9.3f}{fn[k]:>8}{fp[k]:>7}")
    TP, FN, FP = sum(tp.values()), sum(fn.values()), sum(fp.values())
    r, p = TP / (TP + FN), TP / (TP + FP)
    acc = sum(CLASSES[predict(t)[0]] == c for c, t in CONTEXT) / len(CONTEXT)
    caught = 0
    for text, secret in HARD:
        text = normalize(text)
        at = text.find(secret)
        ok = any(s.start <= at and s.end >= at + len(secret) for _, s in scan(text).entities() if s.entity_type not in ignore)
        caught += ok
        if not ok:
            print("HARD MISS", repr(secret))
    print(f"hard cases caught: {caught}/{len(HARD)}")
    lat.sort()
    out = {"recall": round(r, 4), "precision": round(p, 4), "f1": round(2 * p * r / (p + r), 4), "false_negative_rate": round(1 - r, 4),
           "latency_ms_p50": round(lat[len(lat) // 2], 1), "latency_ms_p95": round(lat[int(len(lat) * .95)], 1), "context_accuracy": acc,
           "hard_cases": f"{caught}/{len(HARD)}", "samples": len(samples), "data": "synthetic"}
    print(json.dumps(out, indent=2))
    if args.write:
        path = ROOT / "ml/registry/registry.json"
        doc = json.loads(path.read_text())
        doc["detection_benchmark"] = out
        for m in doc["models"]:
            if m["status"] == "APPROVED":
                m["metrics"] = {"context_accuracy": acc, "context_samples": len(CONTEXT)}
        path.write_text(json.dumps(doc, indent=2) + "\n")
    sys.exit(0 if r >= .98 and p >= .95 else 1)
