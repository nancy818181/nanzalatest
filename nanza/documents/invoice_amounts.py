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


_UNIT_ROW = re.compile(r"(?i)^\s*(?:(?P<code>\d{6,14})\s+)?(?P<name>\S.*?)\s+(?:(?P<qty>\d[\d,]*(?:\.\d+)?)\s*)?(?P<unit>pcs?|pieces?|box|ctn|kgs?|unit|set|roll|ltr|bag|pal)\.?\s+"
                       r"(?P<price>\d[\d,]*\.\d+)\s+(?P<discount>\d+(?:\.\d+)?)\s+(?P<total>\d[\d,]*\.\d+)\s*$")


def unit_rows(text, subtotal):
    """2.9.156: rows "code, description, quantity unit, price, discount %, total", the total with or without VAT. A quantity that the
    PDF does not give is worked out from the total. Nothing is returned unless the rows make the amount before VAT of the invoice."""
    printed_rows = [found for found in map(_UNIT_ROW.match, (text or "").splitlines()) if found and re.search(r"[^\W\d_]{2}", found["name"])]
    for rate in (1, 1.11):  # the total of a row without VAT, or with it
        rows = []
        for found in printed_rows:
            price, discount, total = (float(found[key].replace(",", "")) for key in ("price", "discount", "total"))
            net = price * (1 - discount / 100)
            if net <= 0: break
            worked = total / net / rate; quantity = float(found["qty"].replace(",", "")) if found["qty"] else float(round(worked))
            if quantity <= 0 or abs(worked - quantity) > max(0.005 * quantity if found["qty"] else 0, 0.005): break
            rows.append({"description": " ".join(found["name"].split())[:160], "quantity": quantity, "unit_price": round(net, 6), "total": round(quantity * net, 2), "unit": found["unit"].lower()})
        if rows and len(rows) == len(printed_rows) and subtotal and close(sum(row["total"] for row in rows), subtotal, 0.05): return rows
    return []


_SCANNED_ROW = re.compile(r"^\s*[|\[]*\s*(?P<name>\S.*?[^\W\d_]{3}.*?)[\s|]+(?:(?P<qty>\d{1,6}(?:\.\d+)?)[\s|]+)?(?P<price>\d[\d,]*(?:\.\d+)?)[\s|]+(?P<total>\d[\d,]*(?:\.\d+)?)[\s|]*$")
_ROWS_START = re.compile(r"(?i)\bdescription\b|\bqty\b|\bquantity\b|\bunit\s*price\b|\bd[ée]signation\b")
_ROWS_END = re.compile(r"(?i)\bsub-?\s*total\b|^\W*total\b|\bvat\b|\btva\b|\bdiscount\b")


def scanned_rows(text, subtotal):
    """2.9.157: item rows of a scan where OCR lost or changed the quantity ("Monthly fee 31 12.00 36.00" for 3): it is worked out from
    total / price. Used only when every quantity is whole and all the rows together make the amount before VAT."""
    if not subtotal: return []
    lines = (text or "").splitlines(); rows = []
    start = next((n for n, line in enumerate(lines) if len(_ROWS_START.findall(line)) >= 2), None)
    for line in lines[0 if start is None else start + 1:(start or 0) + 80]:
        if _ROWS_END.search(line): break
        found = _SCANNED_ROW.match(line)
        if not found: continue
        total = float(found["total"].replace(",", "")); prices = [found["price"].replace(",", "")]
        if re.search(r"\.\d\d[1Il]$", prices[0]): prices.append(prices[0][:-1])  # the rule of the table read as a last 1
        whole = [round(total / float(price)) for price in prices if float(price) > 0 and round(total / float(price)) >= 1
                 and abs(total / float(price) - round(total / float(price))) <= 0.0015 * round(total / float(price))]
        if not whole:
            if start is None: continue  # no heading was read: this line may be an address or a telephone number
            return []
        quantity = whole[-1]
        rows.append({"description": " ".join(found["name"].split())[:160], "quantity": float(quantity), "unit_price": round(total / quantity, 6), "total": round(total, 2), "unit": "unit"})
    return rows if rows and close(sum(row["total"] for row in rows), subtotal, 0.05) else []


_VAT_NUMBER = re.compile(r"(?<![\d.,])(\d{4,8})\s*[-/\u00b7.]\s*(601)(?!\d)")
_MOF_NUMBER = re.compile(r"(?i)\bM\.?O\.?F\b\.?\s*(?:No|N°|Reg\w*|#)?\.?\s*[:#]?\s*(\d{4,8})(?![\d.,])")
_BUYER_LINE = re.compile(r"(?i)\b(?:acct|account no|client|customer|sold|bill(?:ed)?|deliver|ship)\b|الزبون|السادة")


def tax_digits(value):
    """3885171 of "3885171-601": the same taxpayer, with or without the VAT suffix."""
    found = re.search(r"\d{4,8}", str(value or "")); return found[0].lstrip("0") if found else ""


def supplier_tax_number(text, mentions_buyer, own=()):
    """The MOF / VAT number of the supplier ("2822412-601"), never the one of the open company. Without the company's own number, only
    a number printed above the buyer's block is sure. Two different numbers left: none is chosen."""
    own = {tax_digits(value) for value in own} - {""}; found = {}; buyer_seen = False
    for line in (text or "").splitlines():
        buyer_seen = buyer_seen or bool(_BUYER_LINE.search(line)) or mentions_buyer(line)
        if buyer_seen and not own: break
        for match in _VAT_NUMBER.finditer(line): found[tax_digits(match[1])] = f"{match[1]}-{match[2]}"
        for match in _MOF_NUMBER.finditer(line): found.setdefault(tax_digits(match[1]), match[1])
    left = [number for digits, number in found.items() if digits not in own]
    return left[0] if len(left) == 1 else ""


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
