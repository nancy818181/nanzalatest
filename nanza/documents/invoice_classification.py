"""Expense category, expense account hint, issuer from e-mail and invoice type suggestion for a read invoice.

Moved unchanged from pdf_import.py (2.9.138 consolidation) - pdf_import re-exports every name, so
`pdf_import.expense_classification(...)` and `from pdf_import import suggest_invoice_type` keep working.
Every result is a suggestion for review, never a posting decision."""
from __future__ import annotations

import re


EXPENSE_ACCOUNT_HINTS = (  # 2.9.87: a starting point for the expense account (Lebanese chart); the user confirms it
    (r"\b(?:office\s+)?rent(?:al)?\b|loyer|إيجار", "6263.1"), (r"\bwater\b|مياه", "6263.3"),
    (r"maintenance|repair|entretien|صيانة", "6262"), (r"telephone|mobile\s+line|internet|telecom|courier|postage|اتصالات|هاتف", "6261.5"),
    (r"insurance|assurance|تأمين", "6268"), (r"advertis|publicit|marketing|إعلان", "6269.3"),
    (r"stationery|office\s+supplies|papeterie|قرطاسية", "6269.4"), (r"legal|lawyer|consult|audit\s+fee|accounting\s+fee|avocat|محام|استشار", "6265.3"),
    (r"travel|hotel|air\s*ticket|flight|accommodation|سفر|فندق", "6264.2"), (r"subscription|abonnement|اشتراك", "6266.2"),
    (r"bank\s+charges?|commission\s+bancaire", "6739"), (r"transport(?:ation)?|freight|shipping|clearance|customs\s+formalities|نقل|شحن", "6261.1"),
)
# 2.9.97: scored categories - every keyword found counts, the strongest category wins ("TRAVEL INSURANCE" on an air-ticket
# invoice is travel, not insurance). Each category has its 9-digit expense account, opened automatically when missing.
EXPENSE_CATEGORIES = (
    ("Travel", "6264.2", "626420000", "Travel & Accommodation Expenses",
     (r"\btravel", r"\btickets?\b", r"\bflights?\b", r"\bair(?:line|ways|\s*ticket)", r"\bhotel(?!\s*-?\s*dieu)", r"accommodation", r"\broom\s+(?:charge|rate|night)", r"\bvisa\b",
      r"\b[A-Z0-9]{2}-?\d{3,4}\b(?=.*\b[A-Z]{3}/[A-Z]{3})", r"\b[A-Z]{3}/[A-Z]{3}\b", r"سفر", r"تذكرة", r"فندق")),
    ("Electricity", "6263.4", "626340000", "Electricity Expenses",
     (r"electricit", r"électricit", r"\bEDL\b", r"ed[li]\W{0,2}[gq]ov", r"\bkwh\b", r"\bgenerator\b", r"\bampere", r"\btranches?\b", r"\bbranchement",
      r"\bconsommation\b", r"\bcompteur\b", r"\bmazout\b", r"كهرباء", r"مولد", r"مازوت", r"عداد", r"اشتراك\s+كهرباء")),
    ("Commissions", "6265.2", "626520000", "Commissions Paid to Agents",
     (r"\bcommissions?\b(?!\s+bancaire)", r"\baffiliate", r"\bbrokerage\b", r"\bcourtage", r"عمولة")),
    ("Rent", "6263.1", "626310000", "Rent Expenses", (r"\b(?:office\s+)?rent(?:al)?\b", r"\bloyer", r"[إا]يجار", r"\bبدل\s+[إا]جار")),
    ("Water", "6263.3", "626330000", "Water Expenses", (r"\bwater\b", r"مياه")),
    ("Telecom", "6261.5", "626150000", "Telephone, Internet & Postage", (r"telephone", r"mobile\s+line", r"internet", r"telecom", r"courier", r"postage", r"اتصالات", r"هاتف",
      r"\brecharge\s+cards?\b", r"\bprepaid\s+(?:line|card)", r"\bpostpaid\b", r"\b(?:DSL|fiber\s+optic)\b", r"تشريج",
      r"\bligne\s+(?:mobile|fixe|t[ée]l)", r"\bforfait\s+(?:internet|mobile|data)", r"\bmobile\s+(?:plan|bundle|data)", r"خليوي", r"[إا]نترنت", r"خط\s+(?:ثابت|هاتف)")),
    ("Maintenance", "6262", "626200000", "Maintenance & Repairs", (r"maintenance", r"\brepair", r"entretien", r"صيانة", r"تصليح", r"[إا]صلاح", r"بواجي", r"بوجي",
      r"\bcalibration\b", r"\bspare\s+parts?\s+(?:and|&|for)", r"\bgarage\b", r"معايرة", r"قطع\s+غيار")),
    ("Insurance", "6268", "626800000", "Insurance Premium", (r"insurance\s+(?:premium|policy)",
        r"\b(?:fire|motor|vehicle|car|life|liability|marine|compensation)\s+insurance\b", r"\bpolicy\s+no", r"\bassurance", r"تأمين")),
    ("Advertising", "6269.3", "626930000", "Advertising & Marketing",
        (r"advertis", r"publicit", r"marketing", r"\b(?:facebook|instagram|google|meta|tiktok|linkedin)\s+ads?\b", r"\bbillboards?\b", r"\bflyers?\b", r"\bbrochures?\b",
            r"[إا]علان", r"دعاي[ةه]", r"تسويق")),
    ("Stationery", "6269.4", "626940000", "Stationery & Office Supplies", (r"stationery", r"office\s+supplies", r"papeterie", r"قرطاسية", r"\bA4\b", r"\btoner\b", r"\b(?:ink\s+)?cartridges?\b",
      r"\bprinting\s+paper\b", r"\bpens?\b", r"\blibrairie\b", r"مكتبية", r"محبرة",
      r"\bpapier\s+(?:A4|A3|photocopie|imprimante)", r"\bstylos?\b", r"\bcartouches?\b", r"\bballpoint", r"(?<![\u0621-\u064a])حبر", r"[أا]قلام", r"ورق\s+(?:A4|تصوير|طباعة)")),
    ("Professional fees", "6265.3", "626530000", "Legal & Consulting Fees",
        (r"\blegal\b", r"lawyer", r"consult", r"\baudit(?:ing)?\s+(?:fee|service)", r"\baccounting\s+(?:fee|service)", r"avocat", r"محام", r"استشار",
      r"\blaw\s+(?:firm|office)", r"\bauditors?\b", r"تدقيق\s+حسابات", r"مسك\s+(?:ال)?دفاتر", r"[أا]تعاب",
      r"\bhonoraires?\b", r"\bjuridiques?\b", r"\bcomptable\b")),
    ("Subscriptions", "6266.2", "626620000", "Subscriptions", (r"subscription", r"abonnement", r"\bsoftware\b", r"\bweb\s*hosting\b", r"\bdomain\s+name\b")),
    ("Transport", "6261.1", "626110000", "Transport & Shipping", (r"\btransport(?:ation)?\b", r"freight", r"shipping", r"clearance", r"نقل", r"شحن")),
    ("Bank charges", "6739", "673900000", "Bank Commissions", (r"bank\s+charges?", r"commission\s+bancaire", r"swift\s+(?:fee|charge)", r"عمولة\s+مصرفية")),
    # 2.9.150: the other everyday expenses of a Lebanese company
    ("Vehicle fuel", "6261.2", "626120001", "Vehicle Fuel",
     (r"\bgasoline\b", r"\bdiesel\b(?!\s+generator)",
      r"\bpetrol\b", r"\bunleaded\b", r"\b9[58]\s*(?:oct|ron)", r"\bfuel\b", r"\bcarburants?\b", r"\bgas\s+station\b", r"بنزين", r"محروقات", r"\bessence\b", r"\bgasoil\b", r"[أا]وكتان")),
    ("Staff transport", "6261.2", "626120000", "Personnel Transportation", (r"\btaxi\b", r"\bparking\b", r"\bvalet\b", r"\buber\b", r"تاكسي", r"موقف\s+سيارات")),
    ("Entertainment", "6264.1", "626410000", "Entertainment Expenses",
     (r"\brestaurants?\b", r"\bcatering\b", r"\bcaf[eé]\b", r"\b(?:lunch|dinner|breakfast)\b", r"\bbeverages?\b", r"\bsweets\b", r"\bp[âa]tisserie\b", r"مطعم", r"ضيافة", r"حلويات",
      r"\bd[ée]jeuners?\b", r"\bd[îi]ners?\b", r"غداء", r"عشاء")),
    ("Medical", "6269.1", "626910000", "Medical Care", (r"\bhospital\b", r"\bclinic\b", r"\bpharmacy\b", r"\bpharmacie\b", r"\bmedical\s+(?:exam|test|care)", r"مستشفى", r"صيدلية")),
    ("Cleaning", "6263.5", "626350000", "Building Maintenance & Cleaning", (r"\bcleaning\b", r"\bnettoyage\b", r"\bpest\s+control\b", r"\bjanitor", r"تنظيف", r"تنظيفات")),
    ("Building charges", "6263.2", "626320000", "Condominium Charges", (r"\bcondominium\b", r"\bcommon\s+(?:charges|expenses)\b", r"\bsyndic\b", r"لجنة\s+(?:ال)?بناي[ةه]", r"خدمات\s+مشتركة")),
    ("Security", "6269.9", "626990001", "Security & Guarding", (r"\bsecurity\s+(?:guard|service)s?", r"\bguarding\b", r"\bgardiennage\b", r"حراسة")),
    ("Training", "6266.1", "626610000", "Training Fees", (r"\btraining\b", r"\btraining\s+course", r"\bseminars?\b", r"\bworkshop\b", r"تدريب", r"دورة\s+تدريبية")),
    ("Recruitment", "6265.4", "626540000", "Recruitment Fees", (r"\brecruitment\b", r"\brecrutement\b", r"توظيف")),
    ("Municipal taxes", "642", "642000000", "Municipal Taxes & Duties", (r"\bmunicipality\b", r"\bmunicipal\s+(?:tax|fee|dut)", r"\bmunicipalit[eé]\b", r"رسوم?\s+بلدي[ةه]", r"القيمة\s+التأجيرية")),
    # 2.9.156: accounts of the Lebanese chart that had no words
    ("Staff insurance", "6319.4", "631940000", "Personnel Medical & Other Insurance",
     (r"\b(?:medical|health|hospitali[sz]ation|staff|group\s+(?:medical|life))\s+insurance\b", r"\binsurance\s+(?:for\s+|of\s+)?(?:the\s+)?(?:staff|employees|personnel)\b",
      r"\bassurance\s+(?:maladie|m[ée]dicale|sant[ée])", r"تأمين\s+(?:صحي|طبي|استشفائي)", r"تأمين\s+(?:ال)?(?:موظفين|مستخدمين|أجراء)")),
    ("Staff meals", "6264.3", "626430000", "Personnel Meals Expenses",
     (r"\b(?:staff|employees?|personnel|workers?)\s+(?:meals?|lunch|food|catering)\b", r"\bmeals?\s+for\s+(?:the\s+)?(?:staff|employees|workers)", r"\brepas\s+du\s+personnel\b",
      r"وجبات?\s+(?:ال)?(?:موظفين|عمال|مستخدمين)", r"[إا]طعام")),
    ("Temporary staff", "6265.1", "626510000", "Interim Staff & Manpower Fees",
     (r"\b(?:temporary|interim)\s+(?:staff|workers?|labou?r)", r"\bmanpower\s+(?:supply|service|fee)", r"\bdaily\s+workers?\b", r"عمال\s+مؤقت", r"مستخدمين\s+مؤقت")),
    ("Subcontractors", "6212", "621200000", "Purchase of Services from Sub-Contractors", (r"\bsub-?\s*contract(?:or|ing|s)?\b", r"\bsous-?\s*traitance\b", r"ملتزم(?:ين)?\s+ثانوي")),
    ("Leasing & royalties", "6250", "625000000", "Leasing, Patent Fees & Royalties", (r"\broyalt(?:y|ies)\b", r"\bfranchise\s+fees?\b", r"\bleasing\b", r"\bpatent\s+fees?\b", r"\bredevances?\b")),
    ("Bank interest", "6736", "673600000", "Interest Due to Banks",
        (r"\b(?:debit|overdraft|loan)\s+interest\b", r"\binterest\s+(?:on\s+(?:loan|overdraft)|charged|debit)", r"\bint[ée]r[êe]ts\s+(?:d[ée]biteurs|bancaires)", r"فوائد\s+(?:مدينة|مصرفية)")),
    ("Fines", "6851.3", "685130000", "Fiscal & Penal Fines", (r"\b(?:traffic|parking)\s+(?:fine|ticket|violation)s?\b", r"\bfines?\s+(?:and|&)\s+penalt",
        r"\blate\s+(?:filing|payment)\s+penalt", r"غرام(?:ة|ات)", r"محضر\s+ضبط")),
    ("Donations", "6851.1", "685110000", "Gifts & Donations", (r"\bdonations?\b", r"\bcharity\b", r"\bdons?\s+(?:à|aux|pour)\b", r"تبرع(?:ات)?", r"هبة")),
    ("Registration & notary", "644", "644000000", "Registration & Notary Fees", (r"\bnotary\b", r"\bnotaire\b", r"كاتب\s+(?:ال)?عدل", r"السجل\s+التجاري")),
)
# 2.9.150: well-known issuers. The name of the company that made the document says more than one word in its lines.
ISSUER_WEIGHT = 3
EXPENSE_ISSUERS = (
    ("Electricity", (r"[ée]lectricit[ée]\s+du\s+liban", r"كهرباء\s+لبنان")),
    ("Water", (r"\beaux?\s+de\s+beyrouth", r"مؤسسة\s+مياه")),
    ("Telecom", (r"\bogero\b", r"أوجيرو", r"\bIDM\b", r"\bterranet\b", r"\bsodetel\b", r"\bcyberia\b", r"\binconet\b", r"\baramex\b", r"\bDHL\b", r"\bfedex\b",
                 r"\bliban\s*post\b", r"\bmobile\s+interim\s+company")),
    ("Vehicle fuel", (r"\bmedco\b", r"\bhypco\b", r"\bwardieh\b", r"\bcoral\s+oil\b", r"\bIPT\b", r"\btotalenergies\b", r"\btotal\s+liban\b", r"\buniterminals\b")),
    ("Bank charges", (r"\bbank\b[\s\S]{0,300}?\bdebit\s+advice\b",)),
    ("Travel", (r"\bmiddle\s+east\s+airlines\b", r"\bbooking\.com\b", r"\bairbnb\b")),
    ("Subscriptions", (r"\bmicrosoft\s+(?:365|ireland|corporation)", r"\badobe\b", r"\bgoogle\s+(?:workspace|cloud)", r"\bamazon\s+web\s+services\b", r"\bgodaddy\b")),
)


# 2.9.156: what every invoice prints is not its subject: "Telephone: 01 234567" is not a telephone expense, "bank charges on the
# customer" is not a bank commission, "prices exclude freight, insurance" is neither freight nor insurance.
_CONTACT = re.compile(r"(?i)(?<!\w)(?:tele?phones?|t[ée]l[ée]phones?|phone|mobile|cell|fax|هاتف|تلفون|خليوي|فاكس)\b\.?(?:\s*[/&,-]\s*(?:fax|mobile|phone|فاكس))*"
                      r"\s*(?:no\.?|number|n°|رقم)?\s*(?::|(?=[+(]?\s*\d{2,}[\s\d()/.-]{4,}))")
_FORM_LABEL = re.compile(r"(?i)\b(?:shipping|shipment|transport|delivery|clearance|insurance)\s*(?:to|address|date|method|details|mode|via)?\s*:")
_BUYER_PART = re.compile(r"(?i)(?:\b(?:bill(?:ed)?|sold|deliver(?:ed)?|ship(?:ped)?|invoice[d]?)\s*to\b|\b(?:client|customer)\s*(?:name\b|:)|السادة|الزبون).*?(?=\s{3,}|$)")
_TERMS = re.compile(r"(?i)\bexclud|\bnot\s+includ|\bincoterms?\b|\biban\b|\bswift\s*(?:code|:|[A-Z]{6})|\bpayment\s+(?:terms?|mode|details|by|upon|method|should|is|in)\b|\bpayable\b"
                    r"|\b(?:on|by|to)\s+(?:the\s+)?(?:customer|buyer|client|sender|beneficiary)|\bborne\b|\bwarranty\b|\bterms\s+(?:and|&)|\bgoods\s+(?:sold|stated|mentioned)|\bfollow\s+us\b")
_COLUMN = re.compile(r"(?i)\b(?:description|d[ée]signation|details|qty|qt[ée]|quantity|quantit[ée]|unit\s*price|u\.?\s*p(?:rice)?|price|prix|amount"
                      r"|montant|total|items?)\b|البيان|الوصف|الصنف|الكمية|السعر|المبلغ")
_LINES_END = re.compile(r"(?i)^\W*(?:sub\s*-?\s*total|total|grand|net\s+(?:due|total|amount)|gross\s+value|vat\b|tva\b|discount|page\b|note\b)"
                      r"|\b(?:sub-?total|net\s+total|amount\s+due)\b|المجموع|الاجمالي|الإجمالي|ضريبة")
SUBJECT_WEIGHT = 2
SPECIFIC = {"Insurance": "Staff insurance", "Bank charges": "Bank interest", "Entertainment": "Staff meals"}


def _subject(text):
    """(the text without contact, buyer and terms lines, the item lines and the name at the top, whether item lines were found)"""
    lines = []
    for line in (text or "").splitlines():
        line = _BUYER_PART.sub(" ", _FORM_LABEL.sub(" ", _CONTACT.sub(" ", line)))
        if line.strip() and not _TERMS.search(line): lines.append(line)
    start = next((n for n, line in enumerate(lines) if len({word.casefold() for word in _COLUMN.findall(line)}) >= 2), None)
    if start is None: return "\n".join(lines), "", False
    rows = []
    for line in lines[start + 1:start + 60]:
        if _LINES_END.search(line): break
        rows.append(line)
    return "\n".join(lines), "\n".join(lines[:1] + rows), any(re.search(r"[^\W\d_]{3}", row) for row in rows)


def expense_classification(text):
    """Explain keyword evidence. Scores rank suggestions; they are not accuracy probabilities.
    2.9.156: a word of the item lines or of the name at the top weighs more than one elsewhere on the page. When the item lines were
    read and say nothing, a single word elsewhere is not enough: the choice is left to the user."""
    candidates = []; text, subject, itemised = _subject(text);
    for category in EXPENSE_CATEGORIES:
        evidence = [match.group(0) for pattern in category[4]
                    if (match := re.search(pattern, text or "", re.I))]
        issuer = [match.group(0) for name, patterns in EXPENSE_ISSUERS if name == category[0] for pattern in patterns
                  if (match := re.search(pattern, text or "", re.I))][:1]
        close = sum(1 for pattern in category[4] if subject and re.search(pattern, subject, re.I))
        weight = len(evidence) + SUBJECT_WEIGHT * close + ISSUER_WEIGHT * len(issuer); evidence += issuer
        if evidence and not (category[0] == "Travel" and weight < 2):
            candidates.append({"category": category[:4], "score": weight,
                               "evidence": list(dict.fromkeys(evidence)), "sure": bool(close or issuer or not itemised)})
    found = {item["category"][0] for item in candidates}  # 2.9.156: "medical insurance for the staff" is not "insurance" as well
    candidates = [item for item in candidates if not (SPECIFIC.get(item["category"][0]) in found
                                                      and not any(re.search(r"(?i)charge|commission|fee|premium", word) for word in item["evidence"]))]
    candidates.sort(key=lambda item: item["score"], reverse=True)
    ambiguous = len(candidates) > 1 and candidates[0]["score"] == candidates[1]["score"] or bool(candidates) and not candidates[0]["sure"]
    return {"status": "ambiguous" if ambiguous else "suggested" if candidates else "unknown",
            "category": candidates[0]["category"] if candidates and not ambiguous else None,
            "candidates": candidates, "review_required": True}


def vat_not_recovered(text, category, day=""):
    """2.9.157: consumption of electricity, water, telephone, internet and gasoline: no VAT recovery from 10-02-2026 (Budget Law 2026, Art. 30).
    Couriers and post, bottled water and diesel are not on that list: they are left to the user. `day`: YYYY-MM-DD."""
    from vat_return import BUDGET_2026_FROM
    if not category or str(day or "") < BUDGET_2026_FROM: return False
    text = text or ""
    if category == "Electricity": return True
    if category == "Water": return not re.search(r"(?i)\bmineral\b|\bspring\b|\bgallons?\b|\bbottles?\b|عبو(?:ة|ات)|غالون", text)
    if category == "Telecom":
        shipping = re.search(r"(?i)\bcourier\b|\bshipment\b|\bparcel\b|\bregistered\s+mail\b|\bpostage\b|\baramex\b|\bDHL\b|\bfedex\b|\bliban\s*post\b", text)
        return not shipping
    return category == "Vehicle fuel" and bool(re.search(r"(?i)\bgasoline\b|\bpetrol\b|\bunleaded\b|\bessence\b|\b9[58]\s*(?:oct|ron)|بنزين",
        text)) and not re.search(r"(?i)\bdiesel\b|\bmazout\b|مازوت", text)


def expense_category(text):
    """Return a single supported category; ties require a choice by the user."""
    return expense_classification(text)["category"]


def suggest_expense_account(text):
    classification = expense_classification(text)
    if classification["status"] == "ambiguous": return ""
    found = classification["category"]
    if found: return found[1]
    text = _subject(text)[0]
    for pattern, code in EXPENSE_ACCOUNT_HINTS:
        if re.search(pattern, text, re.I): return code
    return ""


_GENERIC_MAIL = {"info", "support", "sales", "admin", "contact", "accounts", "accounting", "billing", "noreply", "no-reply", "office", "mail", "hello", "finance"}


def supplier_from_email(text):
    """2.9.97: the issuer of the document from its e-mail address ('Pegasus@pegasuslb.com' -> Pegasus, 'support@eaugroup.co' ->
    the 'EAU Group' written in the text). The name printed in the header is often the CUSTOMER (the buyer's company)."""
    for local, domain in re.findall(r"([A-Za-z0-9._-]+)@([A-Za-z0-9-]+)\.", text or ""):
        if domain.lower() in ("gmail", "hotmail", "yahoo", "outlook", "icloud", "live"): continue
        if local.lower() not in _GENERIC_MAIL and len(local) >= 3 and local.isalpha(): return local[0].upper() + local[1:]
        squashed = domain.lower().replace("-", "")
        tokens = re.findall(r"[A-Za-z&]+", re.sub(r"\S+@\S+|www\.\S+|https?://\S+", " ", text))  # not the address itself
        for size in range(1, 5):  # every run of 1-4 words, overlapping ('EAU Group' inside 'EAU Group Affiliate')
            for start in range(len(tokens) - size + 1):
                words = tokens[start:start + size]
                if re.sub(r"[^a-z]", "", "".join(words).lower()) == squashed: return " ".join(words)
        return domain[0].upper() + domain[1:]
    return ""


def suggest_invoice_type(text):
    """Conservative PDF category suggestion, never a posting decision.

    An invoice alone does not establish whether an expense has been paid or
    whether goods are held for resale. Conflicting or weak clues need review.
    """
    clues = {
        "Assets": (
            r"\bfixed assets?\b", r"\bcapital (?:asset|expenditure)\b",
            r"\boffice (?:furniture|equipment)\b", r"أصول ثابتة", r"موجودات ثابتة",
            r"immobilisation(?:s)?",
        ),
        "Purchases": (
            r"\b(?:goods|stock) for resale\b", r"\braw materials?\b",
            r"\bmerchandise\b", r"بضاعة", r"مواد أولية", r"marchandises",
        ),
        "Expenses": (
            r"\b(?:office|monthly) rent\b", r"\belectricity\b", r"\binternet service\b",
            r"\bconsulting (?:fee|service)\b", r"\bmaintenance (?:fee|service)\b",
            r"إيجار", r"كهرباء", r"اشتراك انترنت", r"loyer", r"électricité",
        ),
    }
    found = [category for category, patterns in clues.items()
             if any(re.search(pattern, text or "", re.I) for pattern in patterns)]
    return found[0] if len(found) == 1 else ""
