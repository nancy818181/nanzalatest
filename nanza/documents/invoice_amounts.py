"""2.9.155: the three amounts of an invoice (before VAT, VAT, total) checked against every amount printed on the page.

Found on real supplier invoices: amounts in LBP taken as USD (two columns), the VAT registration number or a VAT in LBP taken as
the VAT, three decimals, labels after the figure (Arabic). A trio is only changed for printed figures that add up; a figure that
had to be calculated is named in `inferred`, so the screen asks to check it."""
from __future__ import annotations

import re

RATES = (1000, 200000)  # LBP for one unit of a foreign currency
OFFICIAL_RATE = 89500  # since February 2024
_AMOUNT = re.compile(r"(?<![\w.,/#])(\d{1,3}(?:,\d{3})+(?:\.\d{1,3})?|\d+\.\d{2,3})(?![\d/]|[.,]\d|\s*[%٪])")
_VAT = re.compile(r"\bvat\b|\btva\b|(?<![a-z])vat(?=[\d(])|ضريبة|القيمة المضافة|القيمه المضافه", re.I)
_TOTAL = re.compile(r"\btotal|\bdue\b|\bnet\b|\bamount\b|\bgross\b|\bmontant\b|المجموع|الاجمالي|الإجمالي|الصافي", re.I)
_NOT_MONEY = re.compile(r"\b(?:qty|quantity|weight|kgs?|pieces|capital)\b|الكميات", re.I)


def close(a, b, tolerance=0.011): return abs(a - b) <= tolerance


def printed(text):
    """{amount: {"vat", "total"}} - the kind of line each printed amount stands on."""
    found = {}
    for line in (text or "").splitlines():
        if _NOT_MONEY.search(line): continue
        kinds = {name for name, pattern in (("vat", _VAT), ("total", _TOTAL)) if pattern.search(line)}
        for token in _AMOUNT.findall(line):
            value = float(token.replace(",", ""))
            if value > 0: found.setdefault(round(value, 2), set()).update(kinds)
    return found


def adds_up(result):
    values = [result.get(key) for key in ("subtotal", "vat", "total")]
    if None in values or min(values) < 0: return False
    return close(values[0] + values[1], values[2], 0.05) and values[1] <= values[0] * 0.2


def _put(result, trio):
    result["subtotal"], result["vat"], result["total"] = trio; result["acquisition_cost"] = trio[0]


def foreign_column(result, amounts):
    """The amounts read are the LBP column of a USD / EUR invoice: the same three divided by one rate are printed too."""
    subtotal, vat, total = (result.get(key) for key in ("subtotal", "vat", "total"))
    if result.get("currency") in ("LBP", "", None) or not adds_up(result) or not vat or total < 1000: return False
    for value in sorted(amounts):
        rate = subtotal / value
        if not RATES[0] <= rate <= RATES[1]: continue
        tax = next((a for a in amounts if close(a, vat / rate, 0.02)), None)
        if tax is None: continue
        whole = next((a for a in amounts if close(a, value + tax)), round(value + tax, 2))
        _put(result, (value, tax, whole)); return True
    return False


def settle(result, text):
    """Correct the trio when it does not add up. Returns the names of the figures that were calculated, not read."""
    amounts = printed(text)
    if foreign_column(result, amounts) or adds_up(result): return []
    if len(amounts) > 400: return []
    best = None; ordered = sorted(amounts)
    for tax in ordered:
        if "vat" not in amounts[tax]: continue
        for whole in ordered:
            if whole <= tax * 5 or "total" not in amounts[whole]: continue
            before = round(whole - tax, 2)
            if tax > before * 0.1155: continue
            seen = next((a for a in ordered if close(a, before)), None); exact = close(before * 0.11, tax, 0.02)
            if seen is None and not exact: continue
            rank = (seen is not None and "total" in amounts[seen], exact, seen is not None, whole)
            if best is None or rank > best[0]: best = (rank, (seen if seen is not None else before, tax, whole), seen is None)
    if best:
        _put(result, best[1])
        if foreign_column(result, amounts): return []  # both columns add up: the one in the currency of the invoice
        return ["subtotal"] if best[2] else []
    # Only the VAT in LBP is readable ("14.12 USD (1,263,740 LBP)"): it proves the amount before VAT at the official rate
    for line in (text or "").splitlines():
        if not re.search(r"(?i)\blbp\b|l\.l|ل\.ل", line): continue
        for token in re.findall(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])|(?<![\d.,])\d{5,}(?![\d.,])", line):
            tax = float(token.replace(",", "")) / OFFICIAL_RATE
            before = next((a for a in ordered if a < 1000000 and close(a * 0.11, tax, 0.006)), None)
            if before:
                _put(result, (before, round(tax, 2), round(before + round(tax, 2), 2))); result["currency"] = "USD"; return ["vat", "total", "currency USD"]
    return []
