"""Name evidence for Arabic script and for Arabic names in Latin letters, which
general English NER models handle poorly. Precision comes from requiring a known
given name or an explicit label such as 'العميل' next to the candidate."""
from __future__ import annotations

import re

from .recognizers import Span

LATIN = set("""ahmad ahmed mohammad mohammed muhammad mohamed mahmoud mustafa mostafa omar umar ali hassan hasan hussein
hussain khaled khalid ibrahim ismail yousef yusuf youssef yaqoub sami samer samir tariq tareq ziad ziyad fadi hadi rami karim
kareem jamal kamal nabil nasser naser walid waleed majed majid maher mazen marwan moaz muath bilal bassam basel bashar bashir
adel adnan amjad anas ayman ayoub emad imad fares faris fahad fahed faisal ghassan haitham hamza hani hatem hisham husam ihab
issa jaber jihad laith luay loay mansour munir murad nidal nizar osama qais raed rashid rashed riyad saad saeed said salah saleh
salem salim salman shadi suleiman sulaiman tamer thaer wael wissam yaser yasser yahya zaid zayed zakaria abdullah abdallah
abdelrahman abdulrahman abdulaziz abdelaziz fatima fatma aisha aysha mariam maryam sara sarah layla leila laila noor nour noura
nora huda hoda hanan hala hana heba hiba iman eman amal amira aseel aya dalal dana dina farah ghada hanin haneen jumana lama lina
lubna maha mai maysoon manal mona muna nada nadia najwa nisreen rana rania rasha reem rima ruba safa salma samar samia sawsan
shireen suad suha tala wafa yasmin yasmeen zahra zainab zaynab""".split())

ARABIC = set("""أحمد احمد محمد محمود مصطفى عمر علي حسن حسين خالد إبراهيم ابراهيم إسماعيل اسماعيل يوسف يعقوب سامي سامر سمير طارق
زياد فادي هادي رامي كريم جمال كمال نبيل ناصر وليد ماجد ماهر مازن مروان معاذ بلال بسام باسل بشار بشير عادل عدنان أمجد امجد أنس انس أيمن
ايمن أيوب عماد فارس فهد فيصل غسان هيثم حمزة هاني حاتم هشام حسام إيهاب عيسى جهاد ليث لؤي منصور منير مراد نضال نزار أسامة اسامة قيس رائد
راشد رياض سعد سعيد صلاح صالح سالم سليم سلمان شادي سليمان تامر ثائر وائل وسام ياسر يحيى زيد زكريا عبدالله عبدالرحمن عبدالعزيز فاطمة
عائشة مريم سارة ليلى نور نورا هدى حنان هالة هناء هبة إيمان ايمان أمل امل أميرة اميرة أسيل آية دلال دانا دينا فرح غادة حنين جمانة لمى لينا
لبنى مها مي ميسون منال منى ندى نادية نجوى نسرين رنا رانيا رشا ريم ريما ربى صفاء سلمى سمر سامية سوسن شيرين سعاد سهى تالا وفاء ياسمين زهرة
زينب""".split())

_AR = r"[\u0621-\u064A]{2,}"
_STOP = set("""في من على الى إلى عن مع هذا هذه ذلك التي الذي هو هي كان كانت لديه لديها رقم حساب حسابه حسابها رصيد رصيده رصيدها مبلغ بتاريخ تاريخ
يوم قام قامت طلب طلبت يملك تملك يعاني تعاني تم قد لا لم لن أو او ثم بعد قبل عند هاتف هاتفه هاتفها هوية هويته بقيمة وهو وهي والذي والتي مريض عميل يسكن
تسكن يعمل تعمل دفع دفعت سحب سحبت أودع أودعت اودع اودعت حول حولت راجع راجعت زار زارت اتصل اتصلت ولديه ولديها وصل وصلت من فرع بنك مدينة""".split())
_LABEL = re.compile(rf"(?:السيدة|السيد|الدكتورة|الدكتور|الأستاذة|الأستاذ|العميلة|العميل|المريضة|المريض|الموظفة|الموظف|الزبون|المستفيد|اسمه|اسمها|الاسم)\s*:?\s+({_AR}(?:\s+{_AR}){{0,3}})")
_AR_RUN = re.compile(rf"{_AR}(?:\s+{_AR})*")
_LAT_WORD = re.compile(r"\b[A-Za-z][A-Za-z'’-]+")
_LAT_TAIL = re.compile(r"(?:\s+(?:(?:Al|El|al|el|Abu|abu|Bin|bin|Ibn|ibn)[ -]?)?[A-Z][A-Za-z'’-]+){1,3}")
# Words that start the next field of a form. A name stops before them and only before
# them: cutting at every line break would expose the rest of a name that wraps.
_FORM = re.compile(r"\s+(?:Account|Balance|Phone|Mobile|Email|Address|National|Passport|Customer|Client|Country|City|Branch|Date|Notes?|Amount|Name|"
                   r"Number|Status|Total|Department|Currency|Iban|IBAN|ID|Id|Dear|From|To|Subject)\b")


def _trim(words: list[str]) -> list[str]:
    out = []
    for w in words:
        if w in _STOP:
            break
        out.append(w)
    return out


def find_names(text: str, whole_value: bool = False) -> list[Span]:
    out: list[Span] = []
    if whole_value:  # a cell that is nothing but a name, whatever its case
        w = text.replace(".", " ").split()
        if 2 <= len(w) <= 5 and all(re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", x) for x in w) and (
                w[0].lower() in LATIN or w[0] in ARABIC):
            return [Span("PERSON", 0, len(text), .9, "names")]
    for m in _LAT_WORD.finditer(text):
        if m.group().lower() not in LATIN:
            continue
        tail = _LAT_TAIL.match(text, m.end()) if m.group()[0].isupper() else None
        if tail:
            cut = next((c.start() for c in _FORM.finditer(text, tail.start(), tail.end()) if c.start() > tail.start()), tail.end())
            out.append(Span("PERSON", m.start(), cut, .85, "names"))
        else:  # 'ahmad khalil': two known given names in a row, any case
            nxt = _LAT_WORD.match(text, m.end() + 1)
            if nxt and nxt.group().lower() in LATIN:
                out.append(Span("PERSON", m.start(), nxt.end(), .8, "names"))
    for m in _LABEL.finditer(text):
        kept = _trim(m.group(1).split())
        if kept:
            start = m.start(1)
            end = _advance(text, start, len(kept))
            out.append(Span("PERSON", start, end, .85, "names"))
    for run in _AR_RUN.finditer(text):
        toks = [(t.group(), run.start() + t.start(), run.start() + t.end()) for t in re.finditer(_AR, run.group())]
        i = 0
        while i < len(toks):
            word = toks[i][0]
            bare = word if word in ARABIC else word[1:] if word[0] in "ولب" and word[1:] in ARABIC else None
            if bare and i + 1 < len(toks):
                kept = _trim([t[0] for t in toks[i + 1:i + 4]])
                # stop after the second word unless the next ones are themselves names
                n = 0
                for j, k in enumerate(kept):
                    if j == 0 or k in ARABIC or k.startswith("ال"):
                        n = j + 1
                    else:
                        break
                if n:
                    out.append(Span("PERSON", toks[i][1] + (len(word) - len(bare)), toks[i + n][2], .8, "names"))
                    i += n + 1
                    continue
            i += 1
    return out


def _advance(text: str, start: int, count: int) -> int:
    end = start
    for t in list(re.finditer(r"\S+", text[start:]))[:count]:
        end = start + t.end()
    return end
