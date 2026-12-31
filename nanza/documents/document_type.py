"""2.9.167 (owner): what a document is - an asset, an expense or goods - with the account of the chart and the reason.
A suggestion for review, never a posting decision. The supplier's last saved entry comes before it (Entry rules).

The line between an asset and an expense: ordinary maintenance is an expense; what adds value to a building, a machine or equipment
is capitalised and depreciated (PwC Worldwide Tax Summaries, Lebanon - Corporate - Deductions, read 31-12-2026). The kinds of assets
follow the depreciation list of the same page and the accounts are those of the Lebanese chart (class 22)."""
from __future__ import annotations

import re

from invoice_classification import _subject, expense_classification, suggest_invoice_type

ASSETS = (  # (kind, account, words)
    ("Computer equipment", "2262.2", (r"\blaptops?\b", r"\bnotebook\s+(?:pc|computer)", r"\bmacbook",
        r"\bdesktop\s+(?:pc|computer)", r"\bcomputers?\b", r"\bordinateurs?\b",
        r"\b(?:web\s*)?servers?\b(?!\s*:)", r"\bprinters?\b", r"\bimprimantes?\b",
        r"\bscanners?\b", r"\bmonitors?\b", r"\b[ée]crans?\b", r"\bprojectors?\b", r"\bipads?\b", r"\btablets?\b(?!\s*\d*\s*mg)",
        r"\bphotocopiers?\b", r"كمبيوتر", r"حاسوب", r"لابتوب", r"طابعة", r"ماسح\s+ضوئي", r"شاشة")),
    ("Passenger vehicle", "2251", (r"\b(?:passenger\s+)?cars?\b", r"\bautomobiles?\b", r"\bvoitures?\b", r"\bsuv\b", r"\bsedan\b", r"\bchassis\s*(?:no|number|n°)", r"سيارة")),
    ("Transport vehicle", "2252", (r"\btrucks?\b", r"\bpick-?\s*up\s+truck", r"\bcamions?\b", r"\bvans?\b", r"\bfork-?\s*lifts?\b", r"\bpallet\s+trucks?\b", r"شاحنة", r"رافعة\s+شوكية")),
    ("Industrial machine", "2243", (r"\bmachin(?:es?|ery)\b", r"\bcompressors?\b",
        r"\bgenerators?\s+(?:set\s+)?\d+\s*kva\b", r"\b\d+\s*kva\s+(?:diesel\s+)?generators?\b", r"\bgroupe\s+[ée]lectrog[èe]ne",
        r"ماكين(?:ة|ات)", r"معدات\s+صناعية", r"مولد\s+كهرباء\s+\d+\s*kva")),
    ("Furniture", "2263", (r"\bfurnitures?\b", r"\boffice\s+chairs?\b",
        r"\bdesks?\b", r"\bcabinets?\b", r"\bsofas?\b", r"\bshelv(?:es|ing)\b", r"\bmobilier\b", r"\bmeubles?\b", r"\barmoires?\b",
        r"أثاث", r"مفروشات", r"كراسي", r"خزانة")),
    ("Installation / improvement", "2261", (r"\bair\s*-?\s*condition(?:er|ers|ing\s+units?)\b", r"\bclimatiseurs?\b", r"\bsolar\s+(?:panels?|system)\b", r"\bpanneaux\s+solaires\b", r"\bcctv\b",
        r"\bsecurity\s+cameras?\b", r"\belevators?\b", r"\bdecoration\s+works?\b", r"مكيف(?:ات)?", r"[أا]لواح\s+شمسية", r"كاميرات\s+مراقبة", r"مصعد")),
)
# A line with one of these is not the asset itself: work on it, its rent, its supplies or an accessory.
NOT_THE_ASSET = re.compile(r"(?i)maintenance|repair|entretien|r[ée]paration|\brent(?:al|ed|ing)?\b|\bhire\b|\bleas(?:e|ing)\b|location\s+de|\bloyer|spare|\bparts?\b|pi[èe]ces?|service"
                           r"|insurance|assurance"
                           r"|\btoner|\bink\b|cartridge|cartouche|\bbags?\b|\bcases?\b|\bcovers?\b|\bcables?\b|\bchargers?\b|adapt[eo]r|\bbatter(?:y|ies)\b"
                           r"|\bmouse\b|\bfilters?\b|\boil\b|\bt[iy]res?\b|\bwash"
                           r"|cleaning|nettoyage|subscription|licen[cs]e|\bhosting\b|\btransport|\bdelivery\b|\bfuel\b"
                           r"|صيانة|تصليح|[إا]صلاح|[إا]يجار|قطع|تأمين|حبر|زيت|دواليب|[إا]طارات|غسيل|تنظيف|اشتراك|نقل")
GOODS = re.compile(r"(?i)\b(?:for\s+resale|merchandise|marchandises?|raw\s+materials?|mati[èe]res?\s+premi[èe]res?)\b|بضاع(?:ة|ه)|بضائع|مواد\s+[أا]ولية")
_NOT_A_LINE = re.compile(r"(?i)^\W*(?:sub\s*-?\s*total|total|vat|tva|discount|delivery|transport)\b")


def _rows(text, items):
    names = [str(item.get("description") or "").strip() for item in items or ()]
    names = [name for name in names if re.search(r"[^\W\d_]{2}", name) and not _NOT_A_LINE.search(name)]
    if names: return names, True
    _clean, subject, itemised = _subject(text)
    lines = subject.splitlines()[1:] if itemised else []
    return [line for line in lines if re.search(r"[^\W\d_]{3}", line) and not _NOT_A_LINE.search(line)], itemised


def asset_kind(line):
    """(kind, account, word found) of an item line that is an asset, or None."""
    if NOT_THE_ASSET.search(line or ""): return None
    for kind, account, words in ASSETS:
        for word in words:
            found = re.search(word, line or "", re.I)
            if found: return kind, account, found.group(0)
    return None


def document_type(text, items=()):
    """{type: Assets / Expenses / Purchases / '', account, account_9, kind, why}. Empty type: the user decides."""
    nothing = {"type": "", "account": "", "account_9": "", "kind": ""}
    rows, read = _rows(text or "", items); found = [asset_kind(row) for row in rows]; assets = [one for one in found if one]
    stated = suggest_invoice_type(text)
    if GOODS.search(text or "") and stated in ("", "Purchases"):
        return {**nothing, "type": "Purchases", "kind": "Goods", "why": f"Goods: '{GOODS.search(text).group(0)}' is written on it"}
    if assets and len(assets) == len(rows):
        accounts = {one[1] for one in assets}; one = assets[0]
        why = f"Asset: {one[0].lower()} ('{one[2]}'). If you buy it to sell it, choose Purchases"
        return {**nothing, "type": "Assets", "account": one[1] if len(accounts) == 1 else "", "kind": one[0], "why": why}
    if assets:
        return {**nothing, "why": f"An asset ({assets[0][0].lower()}) and other things are on one invoice: choose the Type, or enter it in two parts"}
    if stated == "Assets" and not read: return {**nothing, "type": "Assets", "why": "Asset: written on the document"}
    category = expense_classification(text)["category"]
    if category:
        return {**nothing, "type": "Expenses", "account": category[1], "account_9": category[2], "kind": category[0], "why": f"Expense: {category[0].lower()}"}
    if any(item.get("quantity") and (item.get("unit_price") or item.get("total")) for item in items or ()):
        return {**nothing, "type": "Purchases", "kind": "Goods", "why": "Goods: lines with a quantity and a price, and no word of an expense or an asset"}
    return {**nothing, "why": "Not clear from the document"}


def chart_account(result, accounts):
    """The suggested account as it exists in this company's chart (active, not a heading), or ''."""
    codes = {str(a.get("code") or "") for a in accounts or () if a.get("is_active", 1) not in (0, False, "0") and a.get("is_posting", 1) not in (0, False, "0")}
    for code in (result.get("account_9"), result.get("account")):
        if code and code in codes: return code
    plain = str(result.get("account") or "").replace(".", "")
    if not plain: return ""
    below = sorted(code for code in codes if code.replace(".", "").startswith(plain))
    return below[0] if len(below) == 1 else ""


def web_question(text, items=()):
    """The words of a search on the internet for one document: its item only - no name, number, date or amount."""
    rows, _read = _rows(text or "", items); line = rows[0] if rows else ""
    words = [word for word in re.findall(r"[^\W\d_]{3,}", line) if word.casefold() not in ("usd", "lbp", "eur", "unit", "pcs", "ltd", "sarl", "sal")][:6]
    return f"{' '.join(words)} fixed asset or expense accounting example" if words else ""
