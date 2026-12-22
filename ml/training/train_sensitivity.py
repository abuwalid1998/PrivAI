"""Train the contextual sensitivity classifier on synthetic text.

    python ml/training/train_sensitivity.py --version 1.1.0

Writes JSON weights to ml/registry/ and adds a registry entry as CANDIDATE.
A person must change the status to APPROVED before PrivAI will load it.

All training text is generated from templates: no institutional data is used.
Replace or extend CORPUS with approved, de-identified text to adapt it."""
import argparse
import hashlib
import json
import random
import sys
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.ml_runtime.sensitivity import CLASSES, ngrams  # noqa: E402

# class -> sentence templates; {x} slots are filled from SLOTS
CORPUS = {
    "Public": [
        "Our {place} branch is open from Sunday to Thursday, eight to three.", "The bank announces the opening of a new branch in {place}.",
        "Visit our website to learn about our {product} offers.", "Press release: annual results will be published in {month}.",
        "The hospital invites the public to a free health awareness day in {place}.", "Download our mobile app from the store.",
        "We are hiring. See open positions on our careers page.", "The exhibition is open to all visitors and admission is free.",
        "Holiday notice: all branches will be closed on the first of {month}.", "Frequently asked questions about {product}.",
        "يفتح فرع {aplace} أبوابه من الأحد إلى الخميس.", "يعلن البنك عن افتتاح فرع جديد في {aplace}.", "تفضلوا بزيارة موقعنا الإلكتروني للتعرف على عروضنا.",
        "بيان صحفي: سيتم نشر النتائج السنوية قريبا.", "ندعو الجمهور لحضور يوم توعية صحية مجاني.", "إعلان: العطلة الرسمية لجميع الفروع."],
    "Internal": [
        "The {team} team meets every Monday to review the rota.", "Please submit your timesheets before the end of {month}.",
        "Operating procedure: restart the queue printer when the light is red.", "Staff training on the new {product} process starts in {month}.",
        "The internal helpdesk moved to the third floor.", "Meeting minutes: the {team} team agreed on next quarter's priorities.",
        "Checklist for opening the {place} branch each morning.", "The canteen menu and parking arrangements for employees have changed.",
        "Workflow for handling returned mail in the {team} department.", "Draft agenda for the {team} planning workshop.",
        "يجتمع فريق العمل كل يوم اثنين لمراجعة جدول المناوبات.", "إجراءات التشغيل الداخلية لفتح الفرع صباحا.", "يرجى تسليم سجلات الدوام قبل نهاية الشهر.",
        "محضر اجتماع القسم وأولويات الربع القادم.", "تعميم داخلي للموظفين بخصوص مواقف السيارات.", "ورشة تدريب الموظفين على النظام الجديد."],
    "Confidential": [
        "The customer complained about the service at the {place} branch and asked for a call back.", "Employee performance review: needs improvement in {team}.",
        "Client contact details were updated after the visit.", "The employee requested leave for family reasons.", "Supplier contract terms and negotiated prices for {product}.",
        "The customer wants to close the {product} and move to another bank.", "Salary adjustment proposal for the {team} team.", "Notes from the interview with the job applicant.",
        "Unpublished financial forecast for the coming year, not for distribution.", "The client's address and family situation were discussed.",
        "اشتكى العميل من الخدمة في فرع {aplace} وطلب معاودة الاتصال.", "تقييم أداء الموظف يحتاج إلى تحسين.", "تم تحديث بيانات الاتصال الخاصة بالعميل.",
        "مقترح تعديل رواتب الموظفين في القسم.", "ملاحظات المقابلة مع المتقدم للوظيفة.", "يرغب الزبون في إغلاق خدماته والانتقال إلى بنك آخر."],
    "Restricted": [
        "The patient was admitted with chest pain and prescribed {drug}.", "Medical history: diabetes, hypertension and a previous operation.",
        "The account was frozen after suspicious transfers were reported.", "Suspicious activity report concerning several cash deposits and wire transfers.",
        "The patient tested positive and started treatment with {drug}.", "Loan default: the borrower has missed five payments and collateral will be seized.",
        "Fraud investigation into card transactions made abroad.", "Psychiatric evaluation and treatment plan for the patient.",
        "Insurance claim for surgery rejected because of a pre-existing condition.", "Money laundering alert raised on the customer's account.",
        "تم إدخال المريض بسبب ألم في الصدر ووصف له الدواء.", "التاريخ المرضي يشمل السكري وارتفاع ضغط الدم وعملية جراحية سابقة.", "تم تجميد الحساب بعد حوالات مشبوهة.",
        "تحقيق في احتيال على البطاقة ومعاملات خارجية.", "تقرير نشاط مشبوه حول إيداعات نقدية متكررة.", "تعثر المقترض عن السداد وسيتم الحجز على الضمان."],
}
SLOTS = {"place": ["Ramallah", "Nablus", "Amman", "Hebron", "Dubai", "main", "downtown"], "aplace": ["رام الله", "نابلس", "عمان", "الخليل"],
         "product": ["savings account", "mortgage", "credit card", "health plan", "current account"], "month": ["January", "March", "June", "October"],
         "team": ["operations", "compliance", "nursing", "claims", "IT"], "drug": ["insulin", "antibiotics", "aspirin", "warfarin"]}


def fill(t, rnd):
    for k, v in SLOTS.items():
        t = t.replace("{" + k + "}", rnd.choice(v))
    return t


def dataset(per_class, seed):
    rnd, X, y = random.Random(seed), [], []
    for k, name in enumerate(CLASSES):
        for _ in range(per_class):
            X.append(" ".join(fill(t, rnd) for t in rnd.sample(CORPUS[name], rnd.randint(1, 3))))
            y.append(k)
    return X, y


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--approve", action="store_true", help="mark as APPROVED (initial build only)")
    args = ap.parse_args()
    X, y = dataset(700, seed=7)
    vec = TfidfVectorizer(analyzer=ngrams, sublinear_tf=True, min_df=3, max_features=6000)
    clf = LogisticRegression(C=8, max_iter=2000).fit(vec.fit_transform(X), y)
    model = {"classes": CLASSES, "vocab": {k: int(v) for k, v in vec.vocabulary_.items()}, "idf": np.round(vec.idf_, 4).tolist(),
             "coef": np.round(clf.coef_, 4).tolist(), "intercept": np.round(clf.intercept_, 4).tolist()}
    reg, name = ROOT / "ml" / "registry", f"context-sensitivity-{args.version}.json"
    raw = json.dumps(model, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    (reg / name).write_bytes(raw)
    path = reg / "registry.json"
    doc = json.loads(path.read_text()) if path.exists() else {"models": []}
    doc["models"] = [m for m in doc["models"] if not (m["name"] == "context-sensitivity" and m["version"] == args.version)]
    doc["models"].append({"name": "context-sensitivity", "version": args.version, "file": name, "sha256": hashlib.sha256(raw).hexdigest(),
                          "status": "APPROVED" if args.approve else "CANDIDATE", "dataset": "synthetic-templates-v1", "trained": date.today().isoformat(), "metrics": {}})
    path.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"wrote {name} ({len(raw) // 1024} KB)")
