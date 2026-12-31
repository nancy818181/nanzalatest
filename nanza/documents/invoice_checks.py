"""2.9.168: checks found on real invoices read from photos and scans (31-12-2026): the total written in words, the three amounts found in
several readings of one photo, the pages of one invoice, and an invoice the open company issued itself. Nothing here is a decision: the
user reviews the original before Save."""
from __future__ import annotations

import re

from invoice_amounts import printed

_UNITS = {word: n for n, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                             "thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {word: 10 * n for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SCALE = {"thousand": 1000, "million": 1000000, "billion": 1000000000}
_WORDS = {**_UNITS, **_TENS, "fourty": 40, "ninty": 90}


def _value(words):
    """The number of a run of English number words, or None when the run is not a well-formed number."""
    total = group = 0; seen = False; last_scale = None
    for word in words:
        if word in _WORDS: group += _WORDS[word]; seen = True
        elif word == "hundred" and 0 < group < 100: group *= 100
        elif word in _SCALE and group and (last_scale is None or _SCALE[word] < last_scale):
            total += group * _SCALE[word]; group = 0; last_scale = _SCALE[word]
        else: return None
        if group >= 1000: return None
    return total + group if seen else None


def amount_in_words(text):
    """The total written in English words ("Forty-One Thousand ... US Dollars and Sixty-Two Cents"), or None. Only one of 100 or more."""
    clean = re.sub(r"[^a-z0-9/]+", " ", (text or "").casefold()); tokens = clean.split(); best = None; index = 0
    known = lambda token: token in _WORDS or token == "hundred" or token in _SCALE
    while index < len(tokens):
        if tokens[index] not in _WORDS: index += 1; continue
        run = []; start = index
        while index < len(tokens) and (known(tokens[index]) or tokens[index] == "and" and index + 1 < len(tokens) and known(tokens[index + 1])
                                       or run and _filler(tokens, index, known)):
            if known(tokens[index]): run.append(tokens[index])
            index += 1
        value = _value(run)
        if value is None or value < 100 or not any(word in ("hundred", *_SCALE) for word in run): index = max(index, start + 1); continue
        after = " ".join(tokens[index:index + 8]); cents = re.match(r"(?:us |united states |lebanese |usd |only )*(?:dollars?|pounds?|euros?|usd|eur)?\s*(?:and )?(\d{1,2}|xx|00)\s*/\s*100", after)
        extra = 0
        if cents and cents[1].isdigit(): extra = int(cents[1]) / 100
        elif cents is None:
            named = re.match(r"(?:us |united states )*(?:dollars?|usd|euros?|eur) and ((?:\w+ ){1,2})cents?", " ".join(tokens[index:index + 9]) + " ")
            if named: extra = (_value(named[1].split()) or 0) / 100
        best = round(value + extra, 2)  # the last one on the page: the total is written at the end
    return best


def one_figure_apart(written, read):
    """True when the total read differs from the total in words by ONE figure (38,409 / 35,409). Otherwise words may be missing: no conclusion."""
    if not written or not read: return False
    first, second = str(int(written)), str(int(read))
    return len(first) == len(second) and sum(a != b for a, b in zip(first, second)) == 1


def agreed_number(text, numbers):
    """The reading chosen, with the invoice number most readings of the photo agree on (714200 three times, 714100 once)."""
    own = numbers and next((number for number in numbers if number and number in text and len(number) >= 4), "")
    votes = {number: numbers.count(number) for number in set(numbers) if len(number) >= 4 and re.search(r"\d{3}", number)}
    if not votes or not own: return text
    best = max(votes, key=votes.get)
    if votes[best] < 2 or votes[best] <= votes.get(own, 0) or len(best) != len(own): return text
    return text.replace(own, best)


def _filler(tokens, index, known):
    """"THE SUM OF" printed between the two lines of the amount: "... SEVEN HUNDRED | THE SUM OF: | TWENTY-SIX"."""
    label = ("the", "sum", "of", "total", "amount", "only", "in", "words")
    if tokens[index] not in label: return False
    ahead = index
    while ahead < len(tokens) and tokens[ahead] in label and ahead - index < 5: ahead += 1
    return ahead < len(tokens) and tokens[ahead] in _TENS


def exact_trio(texts):
    """(before VAT, VAT, total) printed somewhere in the readings of ONE photo, when the VAT is 11% of the first to the cent and the
    three add up. Amounts under 20 are left out: small figures meet by chance."""
    amounts = {value for text in texts for value in printed(text) if value >= 20}; found = set()
    for before in amounts:
        tax, total = round(before * 0.11, 2), round(before * 1.11, 2)
        vat = next((value for value in amounts if abs(value - tax) <= 0.011), None)
        if vat is None or before < 200: continue
        whole = next((value for value in amounts if abs(value - before - vat) <= 0.011), None)
        if whole is not None and abs(whole - total) <= 0.02: found.add((before, vat, whole))
    return max(found, key=lambda trio: trio[2]) if len(found) == 1 else None


_PAGE = re.compile(r"(?i)\bpage\s*:?\s*(\d{1,2})\s*(?:of|/|sur|de)\s*(\d{1,2})\b")


def continues(text, before):
    """True when this page says "Page 3 of 3" and the pages before it are the first ones of the same invoice."""
    here = _PAGE.search(text or ""); first = _PAGE.findall(before or "")
    if not here or not 1 < int(here[1]) <= int(here[2]): return False
    return any(count == here[2] and int(number) < int(here[1]) for number, count in first)


_FROM = re.compile(r"(?i)^\W*(?:from|seller|supplier|company)\b\s*:?")
_TO = re.compile(r"(?i)\b(?:bill(?:ed)?|sold|invoice[d]?|deliver(?:ed)?|ship(?:ped)?)\s*to\b|\bdue\s+from\b|\b(?:client|customer)\b|السادة|الزبون")


def issued_by_us(text, is_ours):
    """True when the open company issued the invoice: its name is above the customer's block, and that block names somebody else."""
    lines = [line for line in (text or "").splitlines() if line.strip()]
    split = next((n for n, line in enumerate(lines) if _TO.search(line)), None)
    if split is None: return False
    return is_ours("\n".join(lines[:split])) and not is_ours("\n".join(lines[split:split + 5]))
