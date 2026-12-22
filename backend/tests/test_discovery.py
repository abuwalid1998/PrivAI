import io
import json

import pytest

from app.discovery import parsers
from app.discovery.fields import classify
from app.discovery.recognizers import find_patterns, normalize, scrub
from app.discovery.scanner import clean, lift_keys, scan


def kinds(text):
    return {s.entity_type for _, s in scan(normalize(text)).entities()}


@pytest.mark.parametrize("text,kind", [
    ("IBAN PS92PALS000000000400123456702", "IBAN"), ("pay with 4111 1111 1111 1111", "CREDIT_CARD"), ("write to a.b@bank.ps", "EMAIL"),
    ("password: Winter2026!", "PASSWORD"), ("كلمة المرور: secret99", "PASSWORD"), ("key AKIAIOSFODNN7EXAMPLE", "API_KEY"),
    ("postgres://svc:hunter22@db/x", "PASSWORD"), ("رقم الهوية ٤٠١٢٣٤٥٦٧", "NATIONAL_ID"), ("account 12\u200b3456\u200b789", "ACCOUNT_NUMBER"),
    ("call +970 599 123 456", "PHONE"), ("العميل محمد الخطيب اتصل", "PERSON"), ("Ahmad Khalil called", "PERSON"), ("ACCOUNT_12345678", "REFERENCE_ID"),
    ("born 12/04/1988", "DATE_OF_BIRTH"), ("Large deposit on 12/03/2026.", "DATE"), ("diagnosed with asthma.", "DIAGNOSIS"), ("an unexplained 48213377 appears", "REFERENCE_ID"),
])
def test_detects(text, kind):
    assert kind in kinds(text)


@pytest.mark.parametrize("text", ["Total deposits were 1,250,000 USD.", "Version 10.4.2 is installed.", "The password policy requires twelve characters.",
                                  "Balance of 45000000 ILS", "Open 08:00 to 15:00"])
def test_leaves_ordinary_text_alone(text):
    assert not [s for s in find_patterns(normalize(text))]


@pytest.mark.parametrize("name,kind", [
    ("customer_name", "PERSON"), ("CustomerName", "PERSON"), ("Customer", "PERSON"), ("Account", "ACCOUNT_NUMBER"), ("account_type", None),
    ("account_balance", "AMOUNT"), ("اسم العميل", "PERSON"), ("رقم الحساب", "ACCOUNT_NUMBER"), ("الرصيد", "AMOUNT"), ("product_name", None),
    ("nationalId", "NATIONAL_ID"), ("pwd", "PASSWORD"), ("dob", "DATE_OF_BIRTH"), ("transaction_date", "DATE"), ("email_address", "EMAIL"),
    ("ip_address", "IP_ADDRESS"), ("Country", "LOCATION"), ("customer_id", "REFERENCE_ID"), ("status", None), ("access_token", "API_KEY")])
def test_column_names(name, kind):
    assert classify(name) == kind


def test_name_hidden_in_a_key_is_scanned():
    data = lift_keys(clean({"Ahmad Khalil": 4500, "Sara Ahmad": 100}))
    assert "PERSON" in {s.entity_type for _, s in scan(data).entities()}
    assert "Ahmad Khalil" not in json.dumps([list(d) for d in data])


def test_unlabelled_columns_are_inferred():
    rows = [{"c1": n, "c2": 4400123400 + i} for i, n in enumerate(["Ahmad Khalil", "John Smith", "Sara Ahmad", "Mary Jones", "Xq Zz", "Omar Haddad"])]
    got = {(leaf.field, s.entity_type) for leaf, s in scan(rows).entities()}
    assert ("c1", "PERSON") in got and ("c2", "REFERENCE_ID") in got
    assert all(l.whole for l in scan(rows).leaves if l.field == "c1")


def test_scrub():
    assert "123456789" not in scrub("account 123456789 of a@b.ps") and "a@b.ps" not in scrub("mail a@b.ps")


def test_parsers():
    import docx
    from openpyxl import Workbook
    from reportlab.pdfgen.canvas import Canvas
    wb = Workbook(); wb.active.append(["Customer", "Account"]); wb.active.append(["Ahmad Khalil", 123456789]); b = io.BytesIO(); wb.save(b)
    assert parsers.parse("x.xlsx", b.getvalue()).data == [{"Customer": "Ahmad Khalil", "Account": 123456789}]
    assert parsers.parse("x.csv", "الاسم;الرصيد\nمحمد الخطيب;50\n".encode("cp1256")).data == [{"الاسم": "محمد الخطيب", "الرصيد": "50"}]
    d = docx.Document(); d.add_paragraph("Hello"); d.add_table(1, 1).cell(0, 0).text = "Cell"; b = io.BytesIO(); d.save(b)
    assert parsers.parse("x.docx", b.getvalue()).data == "Hello\nCell"
    b = io.BytesIO(); c = Canvas(b); c.drawString(50, 700, "Statement for Ahmad Khalil, thank you"); c.save()
    assert "Ahmad Khalil" in parsers.parse("x.pdf", b.getvalue()).data


def test_headerless_file_does_not_lose_its_first_row():
    p = parsers.parse("x.csv", b"Ahmad Khalil,123456789\nSara Ahmad,987654321\n")
    assert len(p.data) == 2 and "Ahmad Khalil" not in p.data[0]


@pytest.mark.parametrize("name,raw", [("x.exe", b"MZ"), ("x.xlsx", b"nope"), ("x.json", b"{"), ("x.csv", b""), ("x.pdf", b"%PDF-broken")])
def test_bad_files_are_refused_politely(name, raw):
    with pytest.raises(parsers.ParseError):
        parsers.parse(name, raw)


def test_zip_bomb_is_refused():
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"\0" * (201 * 1024 * 1024))
    with pytest.raises(parsers.ParseError, match="expands"):
        parsers.parse("x.xlsx", b.getvalue())


@pytest.mark.parametrize("text,name", [("Customer Ahmad Khalil\nAccount number 1", "Ahmad Khalil"), ("Dear Ahmad\nKhalil, thank you", "Ahmad\nKhalil"),
                                       ("Ahmad Hassan\nKhalil signed the loan papers today", "Ahmad Hassan\nKhalil"), ("Ahmad Khalil Balance 45", "Ahmad Khalil")])
def test_names_and_line_breaks(text, name):
    assert [leaf.value[s.start:s.end] for leaf, s in scan(text).entities() if s.entity_type == "PERSON"] == [name]
