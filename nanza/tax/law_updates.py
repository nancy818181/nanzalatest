"""2.9.153: the list behind the button "Law Update": Lebanese payroll (NSSF, salary tax) and VAT rules with their dates.

The list comes with the program and can be refreshed from the project page (docs/law_updates.json, the same content). It never
changes a rate by itself: a text in force with figures can be added to the Tax & NSSF periods by the administrator, a text only
announced cannot. Each entry was read in the source written with it; the official text decides."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger("saber.law")
CHECKED = "2026-12-27"  # the day the list was last compared with its sources
ONLINE_URL = "https://raw.githubusercontent.com/nancy818181/nanzalatest/main/docs/law_updates.json"
AREAS = ("NSSF", "Salary tax", "VAT", "Tax")
STATUSES = ("in_force", "announced")
# The only settings a law of this list may propose, all of the dated Tax & NSSF periods
VALUES = ("employee_nssf_rate", "medical_rate", "family_rate", "end_service_rate", "employee_ceiling", "medical_ceiling", "family_ceiling",
          "end_service_ceiling", "minimum_wage", "family_allowance_spouse", "family_allowance_child", "family_allowance_cap", "tax_rounding",
          "single_allowance", "spouse_allowance", "child_allowance", "transport_daily_exempt")
OFFICIAL = {"NSSF": "https://www.cnss.gov.lb/", "Salary tax": "https://www.finance.gov.lb/", "VAT": "https://www.finance.gov.lb/", "Tax": "https://www.finance.gov.lb/"}

LAWS = [
    {"id": "pension-319", "date": "", "status": "announced", "area": "NSSF", "title": "Law 319/2023 - pension instead of the end-of-service indemnity",
     "title_ar": "القانون 319/2023 - معاش تقاعدي بدل تعويض نهاية الخدمة",
     "text": "The NSSF board said it aims to start at the beginning of 2027. No start date is published, and the shares of the employee, the employer and the "
             "State wait for a decree. Until then the end-of-service contribution stays 8.5% on the employer. Do not change the payroll before the decree.",
     "text_ar": "أعلن مجلس إدارة الضمان أنه يسعى للبدء مطلع 2027. لم يُنشر تاريخ بدء، وحصص الأجير وصاحب العمل والدولة تنتظر مرسوماً. "
                "حتى ذلك الحين يبقى اشتراك نهاية الخدمة 8.5% على صاحب العمل. لا تغيّر الرواتب قبل صدور المرسوم.",
     "source": "IMLebanon, 24-08-2026", "url": "https://www.imlebanon.org/2026/08/24/pension-law/", "values": {}},
    {"id": "vat-12", "date": "", "status": "announced", "area": "VAT", "title": "VAT from 11% to 12%", "title_ar": "رفع الضريبة على القيمة المضافة من 11% إلى 12%",
     "text": "Approved by the Council of Ministers on 16-02-2026. The rate changes only by a law of Parliament (Article 25 of the VAT law). The rate stays 11% until "
             "that law is published.",
     "text_ar": "أقرّه مجلس الوزراء في 16-02-2026. لا يتغيّر المعدل إلا بقانون من مجلس النواب (المادة 25 من قانون الضريبة). يبقى المعدل 11% حتى نشر القانون.",
     "source": "Maharat News, 18-02-2026", "url": "https://maharat-news.com/lebanese-government-TVA-taxes", "values": {}},
    {"id": "budget-2027", "date": "", "status": "announced", "area": "Tax", "title": "Budget 2027 (draft)", "title_ar": "موازنة 2027 (مشروع)",
     "text": "A draft: its articles on income tax and VAT apply only after Parliament votes it and it is published in the Official Gazette.",
     "text_ar": "مشروع: مواده عن ضريبة الدخل والضريبة على القيمة المضافة لا تُطبّق إلا بعد إقراره في مجلس النواب ونشره في الجريدة الرسمية.",
     "source": "Ministry of Finance - draft budget 2027",
     "url": "https://finance.gov.lb/en-us/Finance/BI/ABDP/Annual%20Budget%20Documents%20and%20Process/2027%20General%20Budget%20Draft.pdf", "values": {}},
    {"id": "nssf-law-47", "date": "2026-07-30", "status": "in_force", "area": "NSSF", "title": "Law 47/2026 - NSSF debts of employers (Memo 846)",
     "title_ar": "القانون 47/2026 - ديون أصحاب العمل للضمان (مذكرة 846)",
     "text": "85% off the late-payment surcharges on debts due up to 31-12-2025, or payment over up to 5 years at 5% a year. The deadline to pay or to apply is 30-07-2027. "
             "The monthly contributions do not change.",
     "text_ar": "تخفيض 85% على زيادات التأخير للديون المستحقة حتى 31-12-2025، أو تقسيط حتى 5 سنوات بفائدة 5% سنوياً. آخر مهلة للدفع أو تقديم الطلب 30-07-2027. "
                "الاشتراكات الشهرية لا تتغيّر.",
     "source": "NNA / Kataeb, 14-09-2026", "url": "https://dailybeirut.com/%D9%84%D8%A8%D9%86%D8%A7%D9%86/%D8%A5%D8%B9%D9%81%D8%A7%D8%A1%D8%A7%D8%AA-"
     "%D9%88%D8%AA%D9%82%D8%B3%D9%8A%D8%B7-%D9%85%D8%A7%D8%B0%D8%A7-%D8%A3%D8%B9%D9%84%D9%86-%D8%A7%D9%84%D8%B6%D9%85%D8%A7%D9%86/", "values": {}},
    {"id": "nssf-2026-05", "date": "2026-05-01", "status": "in_force", "area": "NSSF", "title": "Decree 2923 / Memo 831 - family allowances",
     "title_ar": "المرسوم 2923 / مذكرة 831 - التعويضات العائلية",
     "text": "Ceiling of the family branch LBP 28,000,000 a month. Spouse 2,100,000, each child 1,155,000 (up to 5), at most 7,875,000.",
     "text_ar": "سقف فرع التعويضات العائلية 28,000,000 ل.ل. شهرياً. الشريك 2,100,000، كل ولد 1,155,000 (حتى 5)، والحد الأقصى 7,875,000.",
     "source": "Ad-Dawra, 05-05-2026", "url": "https://www.ad-dawra.com/2026/05/05/79010/",
     "values": {"family_ceiling": "28000000", "family_allowance_spouse": "2100000", "family_allowance_child": "1155000", "family_allowance_cap": "7875000"}},
    {"id": "nssf-2025-08", "date": "2025-08-01", "status": "in_force", "area": "NSSF", "title": "Decree 887 / Memo 805 - sickness and maternity ceiling",
     "title_ar": "المرسوم 887 / مذكرة 805 - سقف المرض والأمومة",
     "text": "Ceiling of the sickness and maternity branch LBP 120,000,000 a month (employee 3%, employer 8%). Minimum wage LBP 28,000,000.",
     "text_ar": "سقف فرع المرض والأمومة 120,000,000 ل.ل. شهرياً (الأجير 3%، صاحب العمل 8%). الحد الأدنى للأجور 28,000,000 ل.ل.",
     "source": "NSSF", "url": "https://www.cnss.gov.lb/", "values": {"employee_ceiling": "120000000", "medical_ceiling": "120000000", "minimum_wage": "28000000"}},
    {"id": "nssf-2025-07", "date": "2025-07-01", "status": "in_force", "area": "NSSF", "title": "Decree 422 / Memo 793 - family allowances",
     "title_ar": "المرسوم 422 / مذكرة 793 - التعويضات العائلية",
     "text": "Ceiling of the family branch LBP 18,000,000 a month. Spouse 1,200,000, each child 660,000, at most 4,500,000.",
     "text_ar": "سقف فرع التعويضات العائلية 18,000,000 ل.ل. شهرياً. الشريك 1,200,000، كل ولد 660,000، والحد الأقصى 4,500,000.",
     "source": "NSSF", "url": "https://www.cnss.gov.lb/",
     "values": {"family_ceiling": "18000000", "family_allowance_spouse": "1200000", "family_allowance_child": "660000", "family_allowance_cap": "4500000"}},
    {"id": "tax-rounding", "date": "2024-11-25", "status": "in_force", "area": "Salary tax", "title": "MoF decision 1195 - tax rounded up to LBP 10,000",
     "title_ar": "قرار وزارة المالية 1195 - تدوير الضريبة إلى 10,000 ل.ل.", "text": "The salary tax and the VAT payable are rounded up to LBP 10,000.",
     "text_ar": "تُدوّر ضريبة الرواتب والضريبة على القيمة المضافة المتوجبة إلى 10,000 ل.ل. صعوداً.", "source": "Ministry of Finance", "url": "https://www.finance.gov.lb/",
     "values": {"tax_rounding": "10000"}},
]


def valid(items):
    """The entries of a list from outside that can be shown; anything else in it is left out."""
    result = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("status") not in STATUSES or item.get("area") not in AREAS: continue
        if not all(isinstance(item.get(key), str) for key in ("id", "date", "title", "text", "source", "url")) or not item["id"] or not item["title"]: continue
        if not item["url"].startswith("https://"): continue
        try:
            if item["date"]: datetime.strptime(item["date"], "%Y-%m-%d")
            elif item["status"] == "in_force": continue
            [float(value) for value in (item.get("values") or {}).values()]  # a figure that is not a number
            values = {key: str(value) for key, value in (item.get("values") or {}).items() if key in VALUES}
        except (ValueError, TypeError, AttributeError): continue
        if any(float(value) < 0 or (key.endswith("_rate") and float(value) >= 1) for key, value in values.items()): continue
        result.append({**{key: item[key] for key in ("id", "date", "status", "area", "title", "text", "source", "url")},
                       "title_ar": str(item.get("title_ar") or item["title"]), "text_ar": str(item.get("text_ar") or item["text"]),
                       "values": values if item["status"] == "in_force" else {}})
    return result


def _saved(folder): return Path(folder) / "law_updates.json"


def current(folder):
    """(entries, day checked): the list last read online when it is newer than the one of the program."""
    try:
        data = json.loads(_saved(folder).read_text(encoding="utf-8")); items = valid(data.get("laws"))
        if items and str(data.get("checked") or "") > CHECKED: return items, str(data["checked"])
    except (OSError, ValueError, AttributeError): pass  # never read online
    return valid(LAWS), CHECKED


def refresh(folder, fetch=None):
    """Read the list online: (entries, day checked, the new or changed ones). Raises OSError / ValueError when it cannot be read."""
    before = {item["id"]: item for item in current(folder)[0]}
    if fetch is None:
        from urllib.request import Request, urlopen
        with urlopen(Request(ONLINE_URL, headers={"User-Agent": "NanzaAccounting"}), timeout=10) as response: body = response.read(2_000_000).decode("utf-8")
    else: body = fetch(ONLINE_URL)
    data = json.loads(body)
    if not isinstance(data, dict) or not valid(data.get("laws")): raise ValueError("The list online cannot be read")
    if str(data.get("checked") or "") > CHECKED: _saved(folder).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    items, checked = current(folder)
    return items, checked, [item["id"] for item in items if before.get(item["id"]) != item]


def state(item, periods):
    """'announced' / 'info' (nothing to set) / 'applied' / 'missing', against the Tax & NSSF periods of the company."""
    if item["status"] == "announced": return "announced"
    if not item["values"]: return "info"
    period = next((p for p in periods if str(p.get("date_from") or "") <= item["date"] and (not p.get("date_to") or p["date_to"] >= item["date"])), None)
    if period is None: return "missing"
    return "applied" if all(float(period.get(key) or 0) == float(value) for key, value in item["values"].items()) else "missing"


def period_with(item, periods):
    """The new period that applies this law from its date: the figures in force on that day with the figures of the law."""
    if item["status"] != "in_force" or not item["values"]: raise ValueError("This text has no figure to apply")
    if any(str(p.get("date_from") or "") > item["date"] for p in periods):
        raise ValueError("A later period exists: correct the periods by hand in Tax & NSSF Settings")
    base = max((p for p in periods if str(p.get("date_from") or "") <= item["date"]), key=lambda p: p["date_from"], default=None)
    if base is None: raise ValueError("Load the payroll settings first")
    return {**{key: value for key, value in base.items() if key not in ("id", "created_at", "created_by")}, **item["values"], "date_from": item["date"], "date_to": None}
