"""2.9.157: the text of an invoice made readable before its fields are looked for: Arabic labels printed after their value, amounts on the
line above or under their label, the "before discount" lines, and the supplier's name printed beside other labels."""
from __future__ import annotations

import re

_MARKS = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_LABELS = ("رقم الفاتورة", "فاتورة رقم", "التاريخ", "العملة", "الرقم المالي", "رقم التسجيل", "السادة", "هاتف", "المالي")
_LABEL = re.compile(r"(?<![\u0621-\u064a])(" + "|".join(_LABELS) + r")\s*:")
_FIGURE = r"[-+]?\d[\d.,]*"
_MONEY = r"(?:USD|LBP|EUR|AED|SAR|L\.?L\.?|\$|€|ل\.ل\.?)"
_ONLY_AMOUNT = re.compile(rf"^\s*{_FIGURE}\s*{_MONEY}?\s*$", re.I)
_ALONE = re.compile(rf"^\W*(المجموع العام|الاجمالي العام|الإجمالي العام|المبلغ المستحق|grand total|total due|total ttc)\W*{_MONEY}?\W*$", re.I)
_VAT_ALONE = re.compile(r"القيمة المضافة\W*$|^\W*(?:vat|tva)\W*$", re.I)
_TOTALS = re.compile(r"(?i)total|\bvat\b|\btva\b|المجموع|ضريبة|القيمة المضافة")
_BEFORE_DISCOUNT = re.compile(r"(?i)\bbefore\s+(?:the\s+)?discount\b|\bavant\s+(?:remise|rabais)\b|قبل\s+(?:الحسم|الخصم)")


def _label_first(line):
    """'783/2026 رقم الفاتورة: CEDARS SARL السادة:' (a right-to-left line read from the left) -> each label with its value."""
    found = list(_LABEL.finditer(line))
    if not found or line[found[-1].end():].strip(" .|"): return line
    parts = []; start = 0
    for match in found:
        value = line[start:match.start()].strip(" .|"); start = match.end()
        if not value: return line
        parts.append(f"{match[1]}: {value}")
    return "\n".join(parts)


def tidy(text):
    """Run once on the whole page, after the letters themselves are in order."""
    text = _MARKS.sub("", text or "")
    text = re.sub(r"(?<![\d-])601\s*-\s*(\d{4,7})(?![\d-])", r"\1-601", text)  # the two halves of a tax number, turned on a right-to-left line
    lines = [part for line in text.splitlines() for part in _label_first(line).splitlines() or [""]]
    joined = []
    for line in lines:
        if _TOTALS.search(line): line = re.sub(r"(?<=\d):(?=\d{2}\W*$)", ".", line)  # "Total Due 235:23"
        previous = next((i for i in range(len(joined) - 1, -1, -1) if joined[i].strip()), None)
        if previous is not None:
            if _VAT_ALONE.search(joined[previous]) and re.match(rf"^\W*(?:%\s*11|11\s*%|\S{{0,2}}11\S?)\W+{_FIGURE}\W*$", line):  # "%11 37.32" under its label
                joined[previous] = f"{joined[previous].rstrip(' :')} 11% : {re.findall(_FIGURE, line)[-1]}"; continue
            if _ALONE.match(line) and _ONLY_AMOUNT.match(joined[previous]):  # the amount was read a little above its label
                joined[previous] = f"{line.strip(' :')} : {joined[previous].strip()}"; continue
        joined.append(line)
    return "\n".join(joined)


def amount_lines(text):
    """The lines an amount may come from: "Total before discount" is neither the amount before VAT nor the total."""
    return "\n".join(line for line in (text or "").splitlines() if not _BEFORE_DISCOUNT.search(line))


_BESIDE = re.compile(r"(?i)(?<![A-Za-z\u0621-\u064a])(?:inv(?:oice)?\.?\s*(?:n[o°]\.?|#|number)|n[o°]\.?\s*facture|facture\s*n[o°]\.?"
                     r"|n[o°]\.?\s*mof|mof\s*n[o°]\.?|currency|devise|date|tel|رقم الفاتورة|التاريخ|العملة|الرقم المالي|هاتف)"
                     r"\s*:\s*(?:\d{2}\s\d{3}\s\d{3}|[\w/.\-]+)?")
_TITLES = re.compile(r"(?i)^\W*(?:tax\s+)?(?:invoice|facture|فاتورة|تورة|credit\s+note|avoir)\W*$")


def beside_labels(segment):
    """What is left of a line when its labels and their values are taken away: the supplier printed beside them."""
    if not _BESIDE.search(segment): return segment
    left = _BESIDE.sub("   ", segment)
    return max((part.strip(" -:|,.") for part in re.split(r"\s{3,}", left)), key=len, default="")


def arabic_name(text, own):
    """The supplier's Arabic name at the top of the page: a line of Arabic words without a label or a figure, before the table."""
    names = []
    page = [line for line in (text or "").splitlines() if line.strip()][:14]
    for line in [column for line in page for column in re.split(r"\s{25,}", line.strip())]:  # the blocks at the left and at the right of the page
        if re.search(r"البيان|الكمية|description|designation", line, re.I): break
        if re.search(r"السادة|الزبون|العميل", line): continue
        parts = [part for part in re.split(r"\s{3,}", line.strip()) if part]
        if len(parts) > 1 and all(re.search(r"[\u0621-\u064a]", part) and ":" not in part for part in parts): line = " ".join(reversed(parts))  # drawn from the left
        clean = beside_labels(line).strip(" -:|,")
        words = [w for w in clean.split() if re.search(r"[\u0621-\u064a]", w)]
        if len(words) < 2 or re.search(r"\d", clean) or ":" in clean or _TITLES.match(clean) or re.search(r"[A-Za-z]{3}", clean) or own(clean): continue
        words = [w for w in words if w not in ("فاتورة", "تورة", "إيصال")]
        if len(words) < 2: continue
        names.append(" ".join(words))
    names = [re.sub(r"^(?:م\.?\s?م\.?\s?ش|ل\.?\s?م\.?\s?ش)\.?\s+(.*)$", r"\1 ش.م.م", n) if re.match(r"م", n) else n for n in names]  # drawn from the left
    names = [re.sub(r"(ش\.?\s?م\.?\s?[ملن])\b.*$", r"\1", n) for n in names]
    names = [re.sub(r"(?:\s+[\u0621-\u064a]{1,2})+$", "", n) if not re.search(r"ش\.?\s?م\.?\s?[ملن]$", n) else n for n in names]  # specks at the end of the line
    formal = [n for n in names if re.search(r"ش\.?\s?م\.?\s?[ملن]|شركة|مؤسسة|مكتب|محل|مطعم|محطة|مكتبة", n)]
    return (formal or names or [""])[0][:60]


def arabic_sum(result, amount_after):
    """An Arabic bill calls the amount before VAT "المجموع" and the total "المجموع العام": the first is not the total when the VAT is 11% of it."""
    vat = result.get("vat")
    if result.get("subtotal") is not None or not vat: return []
    lines = "\n".join(line for line in result["text"].splitlines() if not re.search(r"العام|الكلي|المستحق|القيمة|ضريبة", line) and not _BEFORE_DISCOUNT.search(line))
    amount = amount_after(lines, ("المجموع",))
    if not amount: return []
    near = lambda value: abs(value - amount * 0.11) <= (1 if amount > 100000 else 0.02)
    if not near(vat):
        if not near(vat / 100): return []
        vat = round(vat / 100, 2)  # 102.58 read as 10258
    result["subtotal"], result["vat"] = amount, vat; result["acquisition_cost"] = amount
    if result.get("total") in (None, amount):
        result["total"] = round(amount + vat, 2); return ["total"]
    return []
