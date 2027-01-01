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
CHECKED = "2026-12-29"  # the day the list was last compared with its sources
ONLINE_URL = "https://raw.githubusercontent.com/nancy818181/nanzalatest/main/docs/law_updates.json"
AREAS = ("NSSF", "Payroll", "Salary tax", "VAT", "Tax")
STATUSES = ("in_force", "announced")
# The only settings a law of this list may propose, all of the dated Tax & NSSF periods
VALUES = ("employee_nssf_rate", "medical_rate", "family_rate", "end_service_rate", "employee_ceiling", "medical_ceiling", "family_ceiling",
          "end_service_ceiling", "minimum_wage", "family_allowance_spouse", "family_allowance_child", "family_allowance_cap", "tax_rounding",
          "single_allowance", "spouse_allowance", "child_allowance", "transport_daily_exempt")

LAWS = [
    {"id": "nssf-2027-01", "date": "2027-01-01", "status": "in_force", "area": "NSSF", "title": "Decree 4506 / Memo 866 - family allowances",
     "title_ar": "المرسوم 4506 / مذكرة 866 - التعويضات العائلية",
     "text": "From 01-01-2027: spouse 3,000,000, each child 1,600,000 (up to 5), at most 11,000,000 a month. The ceiling of the contributions does not change "
             "(family branch 28,000,000). The press on NSSF Memo 866 of 28-12-2026 gives no new ceiling; the owner of the program confirmed it.",
     "text_ar": "ابتداءً من 01-01-2027: الشريك 3,000,000، كل ولد 1,600,000 (حتى 5)، والحد الأقصى 11,000,000 شهرياً. سقف الاشتراكات لا يتغير "
                "(فرع التعويضات العائلية 28,000,000). لم يُذكر سقف جديد في خبر مذكرة الضمان 866 تاريخ 28-12-2026، وأكّده صاحب البرنامج.",
     "source": "NSSF Memo 866, 28-12-2026 (press)", "url": "https://elsiyasa.com/article/441118",
     "values": {"family_allowance_spouse": "3000000", "family_allowance_child": "1600000", "family_allowance_cap": "11000000"}},
    {"id": "transport-4021", "date": "2026-10-22", "status": "in_force", "area": "Payroll", "title": "Decree 4021 - transport: 5 litres of gasoline a day",
     "title_ar": "المرسوم 4021 - بدل النقل: 5 ليترات بنزين يومياً",
     "text": "A quarter of the average price of the 20-litre tin of the month (95 octane), between LBP 500,000 and 800,000 a day; it was 450,000. October 2026: 2,757,677 the tin = "
             "689,419 a day. The amount changes every month and is for the transport of the same month: enter it with Transport of the month.",
     "text_ar": "ربع متوسط سعر صفيحة البنزين (95 أوكتان، 20 ليتراً) للشهر، بين 500,000 و800,000 ل.ل. يومياً؛ كان 450,000. تشرين الأول 2026: 2,757,677 للصفيحة = 689,419 يومياً. "
                "يتغيّر المبلغ كل شهر وهو لبدل نقل الشهر نفسه: أدخله من زر بدل نقل الشهر.",
     "source": "ALDIC; Ministry of Energy, 03-11-2026", "url": "https://www.aldic.net/decree-4021-dated-14-oct-2026-increase-of-the-daily-transportation-allowance/",
     "values": {"transport_daily_exempt": "689419"}},
    {"id": "pension-319", "date": "", "status": "announced", "area": "NSSF", "title": "Law 319/2023 - pension instead of the end-of-service indemnity",
     "title_ar": "القانون 319/2023 - معاش تقاعدي بدل تعويض نهاية الخدمة",
     "text": "The NSSF board said it aims to start at the beginning of 2027. No start date is published, and the shares of the employee, the employer and the "
             "State wait for a decree. Until then the end-of-service contribution stays 8.5% on the employer. Do not change the payroll before the decree.",
     "text_ar": "أعلن مجلس إدارة الضمان أنه يسعى للبدء مطلع 2027. لم يُنشر تاريخ بدء، وحصص الأجير وصاحب العمل والدولة تنتظر مرسوماً. "
                "حتى ذلك الحين يبقى اشتراك نهاية الخدمة 8.5% على صاحب العمل. لا تغيّر الرواتب قبل صدور المرسوم.",
     "source": "IMLebanon, 24-08-2026", "url": "https://www.imlebanon.org/2026/08/24/pension-law/", "values": {}},
    {"id": "vat-art30", "date": "2026-02-10", "status": "in_force", "area": "VAT", "title": "Law 40 (Budget 2026), Art. 30 - VAT not recovered on utilities",
     "title_ar": "القانون 40 (موازنة 2026)، المادة 30 - ضريبة غير قابلة للحسم",
     "text": "The VAT on water, electricity, telephone, internet and gasoline is not deducted. Passenger cars: deducted on a price up to USD 30,000 only. The program chooses "
             "Utilities for these bills. The decree with the details was not found: check it with the tax adviser.",
     "text_ar": "لا تُحسم الضريبة على المياه والكهرباء والهاتف والإنترنت والبنزين. السيارات السياحية: تُحسم حتى سعر 30,000 دولار فقط. "
                "يختار البرنامج Utilities لهذه الفواتير. لم نجد المرسوم التطبيقي: راجع المستشار الضريبي.",
     "source": "ALDIC, March 2026", "url": "https://www.aldic.net/wp-content/uploads/2026/03/Summary-of-the-Law-40-Budget-2026-Tax-amendments.pdf", "values": {}},
    {"id": "vat-12", "date": "", "status": "announced", "area": "VAT", "title": "VAT from 11% to 12%", "title_ar": "رفع الضريبة على القيمة المضافة من 11% إلى 12%",
     "text": "Approved by the Council of Ministers on 16-02-2026. The rate changes only by a law of Parliament (Article 25 of the VAT law). The rate stays 11% until "
             "that law is published.",
     "text_ar": "أقرّه مجلس الوزراء في 16-02-2026. لا يتغيّر المعدل إلا بقانون من مجلس النواب (المادة 25 من قانون الضريبة). يبقى المعدل 11% حتى نشر القانون.",
     "source": "Maharat News, 18-02-2026", "url": "https://maharat-news.com/lebanese-government-TVA-taxes", "values": {}},
    {"id": "budget-2027", "date": "", "status": "announced", "area": "Tax", "title": "Budget 2027 (draft)", "title_ar": "موازنة 2027 (مشروع)",
     "text": "A draft: its articles on income tax and VAT apply only after Parliament votes it and it is published in the Official Gazette. "
             "On 29-12-2026 it was still in the Finance Committee, with a last session expected in January.",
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
    # 2.9.165: laws with nothing to set in the payroll periods, read on 29-12-2026
    {"id": "law-93", "date": "2026-12-17", "status": "in_force", "area": "Payroll", "title": "Law 93/2026 - maternity and paternity leave",
     "title_ar": "القانون 93/2026 - إجازة الأمومة والأبوة",
     "text": "Official Gazette 55 of 17-12-2026. Maternity 14 weeks (it was 10), at least 10 of them after the birth. Paternity 10 days with full pay, "
             "within a month of the birth. One paid hour a day for breastfeeding for one year. Childcare: a decree is awaited. The text read does not say "
             "what the NSSF pays back. Payroll > End of Service & Leave has both leaves.",
     "text_ar": "الجريدة الرسمية 55 تاريخ 17-12-2026. إجازة الأمومة 14 أسبوعاً (كانت 10)، منها 10 على الأقل بعد الولادة. إجازة الأبوة 10 أيام بأجر كامل خلال "
                "شهر من الولادة. ساعة رضاعة مدفوعة يومياً لمدة سنة. حضانة الأطفال: بانتظار مرسوم. النص المقروء لا يحدد ما يعوّضه الضمان. الإجازتان موجودتان "
                "في صفحة نهاية الخدمة والإجازات.",
     "source": "National Human Rights Commission, Law 93",
     "url": "https://nhrclb.org/en/archives/11129", "values": {}},
    {"id": "fines-2026-12", "date": "2026-12-01", "status": "in_force", "area": "Tax", "title": "MoF decisions 1024 and 956 - fines reduced until 30-12-2026",
     "title_ar": "قرارا وزارة المالية 1024 و956 - تخفيض الغرامات حتى 30-12-2026",
     "text": "Last day 30-12-2026 for the reduced fines on VAT and on the tax on salaries, for the assessments issued from 16-11-2022. The percentages are"
             " in the decisions: read them, or ask the tax adviser.",
     "text_ar": "آخر مهلة 30-12-2026 للاستفادة من تخفيض غرامات الضريبة على القيمة المضافة وضريبة الرواتب، للتكاليف الصادرة منذ 16-11-2022. النسب مذكورة في "
                "القرارين.",
     "source": "ALDIC",
     "url": "https://www.aldic.net/mof-decision-1024-dated-1st-dec-2026-extension-of-vat-penalties-reduction-till-30-dec-2026/", "values": {}},
    {"id": "customs-15", "date": "2026-09-15", "status": "in_force", "area": "Tax", "title": "MoF decision 801 - 1.5% at the customs on account of tax",
     "title_ar": "قرار وزارة المالية 801 - 1.5% في الجمارك على حساب الضريبة",
     "text": "Only for an importer who filed no income tax or VAT return in the three years before the import: 1.5% of the value at each import. It is an "
             "advance: it is deducted from the annual tax, or refunded.",
     "text_ar": "فقط للمستورد الذي لم يقدّم أي تصريح ضريبة دخل أو TVA في السنوات الثلاث السابقة: 1.5% من قيمة كل عملية استيراد. هي سلفة تُحسم من الضريبة "
                "السنوية أو تُسترد.",
     "source": "ALDIC",
     "url": "https://www.aldic.net/mof-decision-8011-dated-15-sep-2026-application-of-article-27-of-budget-law-2026-1-5-deposit-on-account-of-tax/", "values": {}},
    {"id": "nssf-fresh", "date": "2026-09-01", "status": "in_force", "area": "NSSF", "title": "Memo 844 - the NSSF is paid in Fresh only",
     "title_ar": "المذكرة 844 - تسديد الضمان بالأموال الجديدة فقط",
     "text": "From 01-09-2026 what is due to the NSSF is paid only with Fresh funds or Fresh checks. The amounts do not change.",
     "text_ar": "ابتداءً من 01-09-2026 تُسدّد مستحقات الضمان حصراً بأموال أو شيكات جديدة (Fresh). المبالغ لا تتغيّر.",
     "source": "ALDIC",
     "url": "https://www.aldic.net/nssf-memo-843-844-on-application-of-law-46-suspension-of-deadlines-and-payment-of-contributions-in-fresh/", "values": {}},
    {"id": "tax-usd-eur", "date": "2026-08-27", "status": "in_force", "area": "Tax", "title": "MoF decision 745 - taxes in LBP can be paid in USD or EUR",
     "title_ar": "قرار وزارة المالية 745 - تسديد الضرائب بالدولار أو اليورو",
     "text": "Taxes, fees and fines due in LBP can be paid in USD or EUR at the rate of the Central Bank. The tax itself stays calculated in LBP.",
     "text_ar": "يمكن تسديد الضرائب والرسوم والغرامات المتوجبة بالليرة بالدولار أو باليورو على سعر مصرف لبنان. تبقى الضريبة محتسبة بالليرة.",
     "source": "ALDIC",
     "url": "https://www.aldic.net/mof-decision-7451-dated-27-aug-2026-application-of-article-22-of-budget-law-2026-settlement-of-taxes-in-foreign-currencies/", "values": {}},
    {"id": "law-46", "date": "2026-07-30", "status": "in_force", "area": "Tax", "title": "Law 46/2026 - legal deadlines suspended",
     "title_ar": "القانون 46/2026 - تعليق المهل القانونية",
     "text": "The legal and tax deadlines were suspended from 01-03-2026 to 31-07-2026, and the tax administration has five months more to assess. The "
             "dates shown by the program are the ordinary ones.",
     "text_ar": "عُلّقت المهل القانونية والضريبية من 01-03-2026 حتى 31-07-2026، ومُدّدت مهلة مرور الزمن الضريبي خمسة أشهر. التواريخ في البرنامج هي التواريخ "
                "العادية.",
     "source": "ALDIC",
     "url": "https://www.aldic.net/law-46-dated-27-july-2026-on-suspension-of-deadlines/", "values": {}},
    {"id": "schooling-3402", "date": "2026-07-16", "status": "in_force", "area": "Payroll", "title": "Decree 3402 - schooling allowance",
     "title_ar": "المرسوم 3402 - المنح المدرسية",
     "text": "Official Gazette 30 of 16-07-2026. Public school or university: LBP 12,000,000 a child, at most 36,000,000. Private: 36,000,000 a child, at "
             "most 108,000,000. The program has these amounts (Payroll Entry > Schooling Law).",
     "text_ar": "الجريدة الرسمية 30 تاريخ 16-07-2026. التعليم الرسمي: 12,000,000 ل.ل. عن كل ولد وحتى 36,000,000. الخاص: 36,000,000 وحتى 108,000,000. المبالغ "
                "موجودة في البرنامج.",
     "source": "ALDIC",
     "url": "https://www.aldic.net/ministry-of-labor-decree-3402-dated-13-july-2026-temporary-schooling-allowances/", "values": {}},
    {"id": "vat-month", "date": "2026-02-10", "status": "in_force", "area": "VAT", "title": "Law 40 (Budget 2026) - one month to file the VAT",
     "title_ar": "القانون 40 (موازنة 2026) - مهلة شهر للتصريح عن TVA",
     "text": "The VAT return is filed within one month after the quarter (it was 20 days). The program shows the last day of the month. The Ministry can "
             "extend a quarter by a decision.",
     "text_ar": "يُقدّم تصريح TVA خلال شهر بعد نهاية الفصل (كانت 20 يوماً). يعرض البرنامج آخر يوم من الشهر. يمكن للوزارة تمديد المهلة بقرار.",
     "source": "Phoenix law firm",
     "url": "https://phoenix-lawfirm.com/lebanon-2026-budget-law-tax-fee-fine-changes/", "values": {}},
    {"id": "non-resident", "date": "2024-04-01", "status": "in_force", "area": "Tax", "title": "Tax on amounts paid to non-residents: 8.5% services, 3.4% goods",
     "title_ar": "ضريبة غير المقيمين: 8.5% خدمات و3.4% بضائع",
     "text": "Budget Law 2024. Withheld when the non-resident is paid, declared and paid each quarter within 15 days. A tax treaty can lower it. "
             "In the program: Quarterly VAT > Withholding Tax.",
     "text_ar": "قانون موازنة 2024. تُقتطع عند الدفع لغير المقيم وتُسدّد كل فصل خلال 15 يوماً. قد تخفّضها اتفاقية ضريبية. في البرنامج: صفحة TVA "
                "الفصلية > ضريبة الاقتطاع.",
     "source": "PwC, reviewed 01-07-2026",
     "url": "https://taxsummaries.pwc.com/lebanon/corporate/withholding-taxes", "values": {}},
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


def _key(item): return "|".join((item["id"], item["date"], item["status"], json.dumps(item["values"], sort_keys=True)))


def _state_file(folder): return Path(folder) / "law_alerts.json"


def _alert_state(folder):
    try: data = json.loads(_state_file(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return data if isinstance(data, dict) else {}


def _write_state(folder, data):
    try: _state_file(folder).write_text(json.dumps(data), encoding="utf-8")
    except OSError as exc: log.info("Law alerts not written: %s", exc)


def check_daily(folder, fetch=None, now=None):
    """2.9.165: read the list online at most once a day. Without internet the list already known is used (never an error)."""
    now = now or datetime.now(); data = _alert_state(folder)
    if data.get("checked_on") == now.strftime("%Y-%m-%d"): return False
    try: refresh(folder, fetch)
    except (OSError, ValueError) as exc: log.info("Law check skipped: %s", exc); return False
    _write_state(folder, {**data, "checked_on": now.strftime("%Y-%m-%d")}); return True


def transport_due(items, periods, today):
    """The last finished month (MM-YYYY) whose daily transport is not entered: the Ministry of Energy gives its average price in the first days
    of the next month. '' when nothing is due, or when the list already has the figure of that month (then it is an ordinary law)."""
    year, month = int(today[:4]), int(today[5:7]); year, month = (year, month - 1) if month > 1 else (year - 1, 12); due = f"{year:04d}-{month:02d}"
    if due <= TRANSPORT_FROM[:7]: return ""
    if not any(str(p.get("date_from") or "") >= TRANSPORT_FROM and float(p.get("transport_daily_exempt") or 0) >= TRANSPORT_LOW for p in periods):
        return ""  # the decree itself is not in the settings yet: that is told first
    if any(str(p.get("date_from") or "")[:7] == due for p in periods): return ""
    if any(item["date"][:7] == due and "transport_daily_exempt" in item["values"] for item in items): return ""
    return f"{due[5:]}-{due[:4]}"


def alerts(folder, company, periods, areas=AREAS, today=None):
    """What to tell about a company: {missing: laws in force whose figures are not in its periods, new: other laws that came after its first
    check, transport: the month to enter, tell: something was not told yet}. periods is None when the company or the user has no payroll."""
    today = today or datetime.now().strftime("%Y-%m-%d"); items = [item for item in current(folder)[0] if item["area"] in areas]
    missing = [item for item in items if periods and item["values"] and state(item, periods) == "missing"]
    seen = (_alert_state(folder).get("seen") or {}).get(str(company)); keys = {item["id"] for item in missing}
    new = [item for item in items if seen is not None and _key(item) not in seen and item["id"] not in keys and state(item, periods or []) != "applied"]
    month = transport_due(items, periods or [], today)
    told = set(seen or ()); tell = any("missing:" + _key(item) not in told for item in missing) or bool(new) or bool(month and "transport:" + month not in told)
    opened = (_alert_state(folder).get("opened") or {}).get(str(company), seen)  # 2.9.169: until Law Update is opened, not only until the message
    unread = [item for item in items if opened is not None and _key(item) not in opened and item["id"] not in keys and state(item, periods or []) != "applied"]
    return {"missing": sorted(missing, key=lambda item: item["date"]), "new": new, "transport": month, "tell": tell, "unread": unread}


def mark_opened(folder, company):
    """The user opened the list: its laws are read, for this company on this computer."""
    data = _alert_state(folder); opened = data.get("opened") if isinstance(data.get("opened"), dict) else {}
    _write_state(folder, {**data, "opened": {**opened, str(company): [_key(item) for item in current(folder)[0]]}})


def mark_seen(folder, company, found):
    data = _alert_state(folder); seen = data.get("seen") if isinstance(data.get("seen"), dict) else {}
    told = [_key(item) for item in current(folder)[0]] + ["missing:" + _key(item) for item in found["missing"]]
    if found["transport"]: told.append("transport:" + found["transport"])
    opened = data.get("opened") if isinstance(data.get("opened"), dict) else {}
    if str(company) not in opened:  # the first time: what was told before is read, what is new waits for Law Update
        new = {_key(item) for item in found.get("unread") or ()}
        data["opened"] = {**opened, str(company): [_key(item) for item in current(folder)[0] if _key(item) not in new]}
    _write_state(folder, {**data, "seen": {**seen, str(company): sorted(set(seen.get(str(company)) or ()) | set(told))}})


def state(item, periods):
    """'announced' / 'info' (nothing to set) / 'applied' / 'missing', against the Tax & NSSF periods of the company."""
    if item["status"] == "announced": return "announced"
    if not item["values"]: return "info"
    period = next((p for p in periods if str(p.get("date_from") or "") <= item["date"] and (not p.get("date_to") or p["date_to"] >= item["date"])), None)
    if period is None: return "missing"
    return "applied" if all(float(period.get(key) or 0) == float(value) for key, value in item["values"].items()) else "missing"


def periods_with(item, periods):
    """The periods to save so that this law applies from its date: a new one with the figures of that day and those of the law, then
    the later ones that still had the old figure (a later period with its own figure keeps it)."""
    if item["status"] != "in_force" or not item["values"]: raise ValueError("This text has no figure to apply")
    clean = lambda period: {key: value for key, value in period.items() if key not in ("id", "created_at", "created_by")}
    base = max((p for p in periods if str(p.get("date_from") or "") <= item["date"]), key=lambda p: p["date_from"], default=None)
    if base is None: raise ValueError("Load the payroll settings first")
    later = sorted((p for p in periods if str(p.get("date_from") or "") > item["date"]), key=lambda p: p["date_from"])
    result = [{**clean(base), **item["values"], "date_from": item["date"], "date_to": base.get("date_to") if later else None}]
    open_keys = set(item["values"])
    for period in later:
        open_keys = {key for key in open_keys if float(period.get(key) or 0) == float(base.get(key) or 0)}
        if not open_keys: break
        result.append({**clean(period), **{key: item["values"][key] for key in open_keys}})
    return result


TRANSPORT_FROM, TRANSPORT_LOW, TRANSPORT_HIGH = "2026-10-22", 500000, 800000  # Decree 4021


def transport_of_month(month, tin_price):
    """Decree 4021: the daily transport of a month (MM-YYYY) from the average price of the 20-litre tin, as a law to apply."""
    try: day = datetime.strptime(str(month).strip(), "%m-%Y").strftime("%Y-%m-%d"); price = float(str(tin_price).replace(",", "").strip())
    except ValueError: raise ValueError("Enter the month as MM-YYYY and the price of the tin in LBP") from None
    if day < "2026-10-01": raise ValueError("Decree 4021 starts on 22-10-2026")
    if not 100000 <= price <= 20000000: raise ValueError("Enter the average price of the 20-litre tin in LBP, for example 2,757,677")
    amount = round(min(TRANSPORT_HIGH, max(TRANSPORT_LOW, price / 4)))
    return {"id": f"transport-{day[:7]}", "date": max(day, TRANSPORT_FROM), "status": "in_force", "values": {"transport_daily_exempt": str(amount)}}
