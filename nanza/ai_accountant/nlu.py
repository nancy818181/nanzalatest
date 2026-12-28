"""Deterministic multilingual intents and filters for the local accountant assistant.

2.9.150: whole words are matched ("rent" is no longer found inside "current"), Lebanese written in Latin letters is
understood (rebe7, mabi3at, sandou2 ...) and the period can be a year, a quarter or a named month.
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta

from nanza.ai_accountant import question_words

ACCOUNT_KEYWORDS = {
    "fuel": ("fuel", "petrol", "gasoline", "diesel", "carburant", "essence", "banzin", "benzin", "mazout",
             "بنزين", "مازوت", "وقود", "محروقات"),
    "rent": ("rent", "rental", "loyer", "ejar", "ajar", "إيجار", "الايجار", "الإيجار"),
    "salary": ("salary", "salaries", "payroll", "wage", "wages", "staff",
               "personnel", "salaire", "salaires", "ma3ash", "ma3ashet", "rawatib", "rawateb",
               "رواتب", "راتب", "أجور", "معاش"),
    **{name: words for name, (_prefixes, words) in question_words.EXPENSES.items()},  # 2.9.157
}
PERIOD_KEYWORDS = {
    "last_month": ("last month", "previous month", "le mois dernier", "mois precedent", "shaher l madi", "shahr l madi",
                   "shaher el madi", "shahr el madi", "shaher lmadi", "shaher l fet", "shaher lfet", "shahr l fet", "الشهر الفائت", "الشهر الماضي", "الشهر السابق"),
    "this_month": ("this month", "current month", "ce mois", "hal shaher", "hal shahr", "hayda l shaher", "haida l shaher",
                   "هيدا الشهر", "هذا الشهر", "هالشهر"),
    "last_quarter": ("last quarter", "previous quarter", "dernier trimestre", "trimestre precedent", "الربع الماضي", "الربع السابق",
                     "الفصل الماضي", "fasl l madi", "fasl el madi", "fasel l madi"),
    "this_quarter": ("this quarter", "current quarter", "ce trimestre", "hal fasl", "hal fasel", "هالفصل", "هذا الربع", "هذا الفصل", "الربع الحالي"),
    "last_year": ("last year", "previous year", "annee derniere", "an dernier", "sene l madye", "sene l madiye", "sene lmadye", "sene l fetet", "l3am l madi",
                  "السنة الماضية", "السنة السابقة", "العام الماضي"),
    "this_year": ("this year", "current year", "cette annee", "year to date", "ytd", "hal sene", "hayde l sene", "haydi l sene", "de l'annee", "had l sene", "hal sine", "la hal sene",
                  "هذه السنة", "هالسنة", "هذا العام", "السنة الحالية"),
}
MONTHS = {
    1: ("january", "jan", "janvier", "kanoun l tene", "kanoun l teni", "kenoun l tene", "kanun l tene", "jenvier", "كانون الثاني", "يناير"),
    2: ("february", "feb", "fevrier", "shbat", "shubat", "sbat", "chbat", "شباط", "فبراير"),
    3: ("march", "mars", "azar", "adar", "2azar", "آذار", "مارس"),
    4: ("april", "apr", "avril", "nisan", "nissan", "nisen", "نيسان", "أبريل"),
    5: ("may", "mai", "ayar", "ayyar", "2ayar", "أيار", "مايو"),
    6: ("june", "jun", "juin", "hzayran", "hzeiran", "7zeiran", "hzeran", "7zeran", "7zayran", "حزيران", "يونيو"),
    7: ("july", "jul", "juillet", "tammouz", "tammuz", "tamuz", "tamouz", "تموز", "يوليو"),
    8: ("august", "aug", "aout", "ab", "2ab", "aab", "آب", "أغسطس"),
    9: ("september", "sep", "sept", "septembre", "ayloul", "aylol", "aylool", "eylul", "eyloul", "أيلول", "سبتمبر"),
    10: ("october", "oct", "octobre", "teshrin l awal", "teshrin l awwal", "tishrin l awal", "tishrin l awwal", "تشرين الأول", "أكتوبر"),
    11: ("november", "nov", "novembre", "teshrin l tene", "teshrin l teni", "tishrin l tene", "tishrin l teni", "تشرين الثاني", "نوفمبر"),
    12: ("december", "dec", "decembre", "kanoun l awal", "kanoun l awwal", "kenoun l awal", "kanun l awal", "كانون الأول", "ديسمبر"),
}
# The first intent whose words are found wins: the precise questions come before the general ones.
INTENT_KEYWORDS = {
    "ar_aging": ("ar aging", "ar ageing", "receivables aging", "receivables ageing", "aged receivables", "accounts receivable aging",
                 "customer ageing", "customer aging", "customers ageing", "customers aging",
                 "créances échues", "balance agee client", "balance agee clients",
                 "أعمار الذمم المدينة", "ذمم العملاء", "اعمار ديون العملاء"),
    "ap_aging": ("ap aging", "ap ageing", "payables aging", "payables ageing", "aged payables", "accounts payable aging",
                 "supplier ageing", "supplier aging", "suppliers ageing", "suppliers aging",
                 "dettes fournisseurs", "balance agee fournisseur", "balance agee fournisseurs",
                 "أعمار الذمم الدائنة", "ذمم الموردين", "اعمار ديون الموردين"),
    "cash_forecast": ("cash forecast", "cashflow", "cash flow", "13 week cash", "week cash forecast",
                      "prévision de trésorerie", "prevision de tresorerie",
                      "prévision de cash", "توقع التدفق النقدي", "التدفق النقدي", "توقعات النقد"),
    "duplicate_check": ("duplicate", "duplicates", "duplicate invoice", "duplicate check", "possible duplicates", "mkarrar", "mkarar",
                        "doublon", "doublons", "facture en double", "factures en double",
                        "فاتورة مكررة", "فواتير مكررة", "كشف التكرار"),
    "profit_why": ("why profit", "why did profit", "why is profit", "why the profit", "profit decline", "profit down", "profit change",
                   "why loss", "why a loss", "baisse du bénéfice", "leish l rebe7", "lesh l rebe7", "leish rebe7", "lesh rebe7",
                   "baisse du benefice", "pourquoi le résultat", "pourquoi le resultat", "pourquoi le benefice",
                   "لماذا انخفض الربح", "سبب انخفاض الربح", "سبب الخسارة", "ليش الربح"),
    "vat_summary": ("vat", "tva", "value added tax", "dariba", "daribe", "الضريبة", "ضريبة", "ضريبة القيمة المضافة", "القيمة المضافة", "tva due"),
    "stock_value": ("stock", "inventory", "stock value", "makhzoun", "bda3a", "boda3a", "inventaire", "المخزون", "البضاعة", "بضاعة"),
    "top_customers": ("top customer", "top customers", "top client", "top clients", "best customer", "best customers", "best clients",
                      "biggest customers", "biggest clients", "meilleurs clients", "akbar zboun", "akbar zabeyen",
                      "أكبر العملاء", "أهم العملاء", "أكبر الزبائن", "أهم الزبائن"),
    "top_suppliers": ("top supplier", "top suppliers", "top vendors", "biggest suppliers", "biggest vendors", "meilleurs fournisseurs",
                      "akbar mwarred", "akbar mwardin", "أكبر الموردين", "أهم الموردين"),
    "overdue": ("overdue", "late invoices", "late payment", "late payments", "past due", "unpaid", "not paid", "en retard", "impaye",
                "impayes", "factures impayees", "met2akher", "met2akhra", "ma ndafa3", "ma dafa3", "ma dafa3o",
                "متأخرة", "متأخر", "غير مدفوعة", "المستحقات المتأخرة", "ما دفع"),
    "net_profit": ("income statement", "p&l", "pnl", "profit", "net profit", "net result", "net loss", "loss", "are we making money", "benefice", "resultat net", "resultat",
                   "rebe7", "ribe7", "rebeh", "rebhna", "rbe7na", "rebe7na", "rbehna", "marbou7", "kheserna", "khsara", "khesara", "khserna", "الربح", "أرباح", "ربح", "خسارة", "النتيجة"),
    "sales_total": ("sales", "sale", "revenue", "turnover", "ventes", "vente", "chiffre d affaires", "chiffre d'affaires", "mabi3at", "mabee3at",
                    "mbi3at", "be3na", "bi3na", "mabi3aat", "mabi3et", "bay3na", "المبيعات", "مبيعات", "بعنا"),
    "purchases_total": ("purchase", "purchases", "achats", "achat", "mashtarayet", "moshtarayet", "mushtarayat", "meshtarayet", "meshtareyet", "mishtarayet",
        "moushtarayet", "shtarayna", "shtareyna", "shtrayna",
                        "المشتريات", "مشتريات", "اشترينا"),
    "expense_report": ("expense", "expenses", "spend", "spent", "cost", "costs", "dépense", "dépenses", "charges", "masarif", "masareef",
                       "msarif", "masrouf", "sarafna", "srafna", "sarfna", "depenser", "nefa2at", "نفقات", "مصاريف", "مصروف", "صرفنا"),
    "cash_balance": ("cash", "bank", "banks", "bank balance", "cash balance", "tresorerie", "banque", "caisse", "sandou2", "sandouk", "bnouke",
                     "bnouk", "masari", "massari", "masare", "maseri", "الرصيد النقدي", "رصيد الصندوق", "رصيد البنك", "نقد", "الصندوق", "صندوق", "البنك", "بنك", "السيولة", "مصاري"),
    "account_balance": ("balance", "owe", "owes", "owed", "solde", "raseed", "rasid", "statement", "releve", "7sab", "hseb", "7seb",
                        "رصيد", "حساب", "كشف"),
}
_ARABIC = re.compile(r"[\u0600-\u06ff]")


def _normalize(text):
    folded = str(text or "").casefold().replace("’", "'")
    folded = "".join(character for character in unicodedata.normalize("NFD", folded)
                     if unicodedata.category(character) != "Mn")
    return re.sub(r"\s+", " ", folded.replace("ـ", ""))


def contains_word(text, word):
    """Is `word` in `text` as a word? Both already normalized or not. Arabic words may carry a prefix (ال / ب / و / ل)."""
    text, word = _normalize(text), _normalize(word)
    if not word: return False
    if _ARABIC.search(word):
        return re.search(r"(?<![\u0600-\u06ff])(?:[وبلف]{0,2}(?:ال)?)" + re.escape(word), text) is not None
    return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None


def _found(text, groups):
    return [key for key, words in groups.items() if any(contains_word(text, word) for word in words)]


def _month_range(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _period_dates(name, day):
    """First and last day of a period named in the question, seen from `day`."""
    first = day.replace(day=1)
    quarter = date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)
    if name == "last_month":
        end = first - timedelta(days=1); return end.replace(day=1), end
    if name == "this_month": return first, day
    if name == "this_quarter": return quarter, day
    if name == "last_quarter":
        end = quarter - timedelta(days=1); return date(end.year, end.month - 2, 1), end
    if name == "this_year": return date(day.year, 1, 1), day
    if name == "last_year": return date(day.year - 1, 1, 1), date(day.year - 1, 12, 31)
    return None


def _named_period(text, day):
    """'Q2', 'Q2 2026', 'March', 'mars 2026', '2025': (label, from, to) or None."""
    year_match = re.search(r"(?<!\d)(20\d{2})(?!\d)", text)
    year = int(year_match.group(1)) if year_match else day.year
    quarter = re.search(r"(?<![a-z0-9])(?:q|t|quarter|trimestre)\s?([1-4])(?!\d)", text) or re.search(r"(?<![a-z0-9])([1-4])(?:st|nd|rd|th|er|e|eme)?\s(?:quarter|trimestre)", text)
    if len(set(re.findall(r"(?<![a-z0-9])[qt]\s?([1-4])(?!\d)", text))) > 1: return None  # two quarters: _several_periods
    if quarter or question_words.quarter_of(text):
        number = int(quarter.group(1)) if quarter else question_words.quarter_of(text); start = date(year, 3 * number - 2, 1)
        return f"q{number}_{year}", start, _month_range(year, 3 * number)[1]
    # "may" is also a verb ("may I see ..."): the month needs a preposition or a year beside it
    months = [number for number, words in MONTHS.items() if any(contains_word(text, word) for word in words if word != "may")]
    if re.search(r"(?<![a-z])(?:in|of|for|during)\smay(?![a-z])|(?<![a-z])may\s20\d{2}", text): months.append(5)
    if len(months) == 1:
        start, end = _month_range(year, months[0])
        return f"{year}-{months[0]:02d}", start, end
    if year_match and not months: return str(year), date(year, 1, 1), date(year, 12, 31)
    return None


def _several_periods(text, day):
    """'march and april', 'q1 vs q2': [(name, from, to)], the latest first; 'may' alone is a verb and does not count."""
    year_match = re.search(r"(?<!\d)(20\d{2})(?!\d)", text); year = int(year_match.group(1)) if year_match else day.year
    months = [number for number, words in MONTHS.items() if any(contains_word(text, word) for word in words if word != "may")]
    if len(months) > 1: return [(f"{year}-{number:02d}", *_month_range(year, number)) for number in sorted(months, reverse=True)]
    years = sorted({int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", text)}, reverse=True)
    if len(years) > 1: return [(str(y), date(y, 1, 1), date(y, 12, 31)) for y in years]
    quarters = sorted({int(q) for q in re.findall(r"(?<![a-z0-9])[qt]\s?([1-4])(?!\d)", text)}, reverse=True)
    if len(quarters) > 1: return [(f"q{q}_{year}", date(year, 3 * q - 2, 1), _month_range(year, 3 * q)[1]) for q in quarters]
    return []


def _order(text):
    """Does the question ask to do something ('delete invoice S1', 'please post the entry')? Only its first word after the polite ones counts."""
    words = [word.strip("?!.,:;'\"") for word in text.split()]
    polite = {"please", "can", "could", "you", "i", "want", "to", "need", "fik", "fike", "baddeh", "baddi", "badde", "pls", "plz", "tfaddal", "svp", "peux", "tu", "je", "veux", "بدي", "فيك", "ممكن"}
    while words and words[0] in polite: words = words[1:]
    return bool(words) and words[0] in {_normalize(word) for word in question_words.ORDERS}


def _without_shorter(text, accounts):
    """'bank charges' is not also 'bank'; a word that is only a part of the words of another subject does not count."""
    phrases = {name: max((word for word in ACCOUNT_KEYWORDS[name] if contains_word(text, word)), key=len) for name in accounts}
    return [name for name in accounts if not any(other != name and contains_word(phrases[other], phrases[name]) and phrases[other] != phrases[name] for other in accounts)]


_KNOWN = set()


def unknown_words(text):
    """The words of the question that the assistant does not know: a name, a project, a subject it must not leave out in silence."""
    if not _KNOWN:
        for groups in (ACCOUNT_KEYWORDS, PERIOD_KEYWORDS, INTENT_KEYWORDS, MONTHS):
            for phrases in groups.values(): _KNOWN.update(word for phrase in phrases for word in re.findall(r"\w+", _normalize(phrase)))
        _KNOWN.update(re.findall(r"\w+", _normalize(question_words.COMMON)))
    found = []
    for word in re.findall(r"\w+", _normalize(text)):
        if len(word) < 3 or any(ch.isdigit() for ch in word) and not re.search(r"[a-z]{2}", word) or word in _KNOWN or word in found: continue
        if _ARABIC.search(word):
            bare = re.sub(r"^(?:[وبلف]?(?:ال)|لل|[وبلف])", "", word)
            if bare in _KNOWN or "ال" + bare in _KNOWN or len(bare) < 3: continue
        elif word.endswith("s") and word[:-1] in _KNOWN: continue
        found.append(word)
    return found


def parse_question(text, today=None):
    normalized = _normalize(text).strip()
    if not normalized:
        return {"intent": "unknown", "entities": {}, "unsupported": ["empty question"]}
    accounts = _found(normalized, ACCOUNT_KEYWORDS)
    periods = _found(normalized, PERIOD_KEYWORDS)
    intent = next(iter(_found(normalized, INTENT_KEYWORDS)), None)
    if any(contains_word(normalized, word) for word in question_words.INCOME_TAX): return {"intent": "income_tax", "entities": {}, "unsupported": ["income tax"]}
    if _order(normalized): return {"intent": "order", "entities": {}, "unsupported": ["the assistant only reads the books"]}
    if intent != "cash_forecast" and any(contains_word(normalized, word) for word in question_words.FUTURE):
        return {"intent": "future", "entities": {}, "unsupported": ["a time that has not come"]}
    if len(accounts) > 1: accounts = _without_shorter(normalized, accounts)
    if intent in (None, "account_balance", "cash_balance", "purchases_total") and accounts:
        intent = "expense_report"  # "how much for fuel", "cash paid for rent"
    if intent == "net_profit" and set(periods) == {"this_month", "last_month"}: intent = "profit_why"  # this month against last month
    intent = intent or "unknown"
    entities = {}
    if len(accounts) == 1:
        entities["account"] = accounts[0]
    elif len(accounts) > 1:
        entities["account"] = accounts
    if len(periods) == 1:
        entities["period"] = periods[0]
    elif len(periods) > 1:
        entities["period"] = periods
    # Explicit, bounded project/vendor phrase extraction; database-name matching
    # is performed by the query layer before any SQL is executed.
    after = r"(?:\s+(?:(?:in\s+)?(?:last|this)\s+(?:month|quarter|year)|in\s+[a-z]+|20\d{2}).*)?$"
    for kind, patterns in (
        ("project", (r"\bproject\s+(.+?)" + after, r"مشروع\s+(.+)$")),
        ("vendor", (r"\bvendor\s+(.+?)" + after, r"fournisseur\s+(.+)$",
                    r"مورد\s+(.+)$")),
    ):
        match = next((re.search(pattern, normalized) for pattern in patterns
                      if re.search(pattern, normalized)), None)
        if match:
            entities[kind] = match.group(1).strip(" .?!")
    reference_day = today or date.today()
    if not isinstance(reference_day, date):
        reference_day = date.fromisoformat(str(reference_day)[:10])
    dates = _period_dates(entities.get("period"), reference_day) if isinstance(entities.get("period"), str) else None
    if dates is None and not periods:
        # 2.9.157: written days, today, last week, last 3 months; two months or quarters are two ranges, never the whole year
        named = question_words.exact_range(normalized, reference_day) or _named_period(normalized, reference_day)
        if named: entities["period"], dates = named[0], named[1:]
        else:
            ranges = _several_periods(normalized, reference_day)
            if ranges: entities["period"], entities["ranges"] = [name for name, *_days in ranges], [(name, *(d.isoformat() for d in days)) for name, *days in ranges]
    elif isinstance(entities.get("period"), list):
        ranges = sorted(((name, *_period_dates(name, reference_day)) for name in periods), key=lambda item: item[1], reverse=True)
        entities["ranges"] = [(name, *(d.isoformat() for d in days)) for name, *days in ranges]
    if dates:
        entities["date_from"], entities["date_to"] = dates[0].isoformat(), dates[1].isoformat()
    return {"intent": intent, "entities": entities, "unsupported": []}
