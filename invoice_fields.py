"""Identify invoice fields using shared English labels and text alignment."""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
import re


LABELS = {
    "vendor_name": ("vendor name", "vendor", "supplier name", "supplier", "seller", "issued by", "from"),
    "invoice_number": ("invoice number", "invoice no.", "invoice no", "invoice #", "invoice id", "invoice ref"),
    "invoice_date": ("invoice date", "issue date", "date issued", "issued on"),
    "currency": ("invoice currency", "currency"),
    "balance": ("balance due", "outstanding balance", "outstanding amount", "remaining balance"),
    "due": ("total amount due", "amount due", "total due", "total payable", "amount payable"),
    "total": ("grand total", "invoice total", "total"),
}

LABEL = re.compile(
    r"^(" + "|".join(
        re.escape(label)
        for label in sorted((item for group in LABELS.values() for item in group), key=len, reverse=True)
    ) + r")(?=$|[:\s]|(?<=#))\s*:?\s*(.*)$",
    re.IGNORECASE,
)
FIELD_BY_LABEL = {label: field for field, labels in LABELS.items() for label in labels}
NUMBER = re.compile(r"[A-Za-z0-9][A-Za-z0-9./_-]*")
NUMERIC_DATE = re.compile(r"([0-9]{1,2})([/.-])([0-9]{1,2})\2([0-9]{4})")
DATE_IN_TEXT = re.compile(r"(?<![0-9/.-])[0-9]{1,2}[/.-][0-9]{1,2}[/.-][0-9]{4}(?![0-9/.-])")
COMPANY = re.compile(
    r"\b(?:LLC|LLP|Inc\.?|Ltd\.?|Limited|Corp\.?|Corporation|PLC|GmbH)\s*$",
    re.IGNORECASE,
)
RECIPIENT = re.compile(r"\b(?:bill(?:ed)? to|ship to|sold to|customer|recipient)\b", re.I)
SELLER_SIGNOFF = re.compile(r"thank you for your (?:business|purchase)[.!]?", re.I)
STREET_ADDRESS = re.compile(r"[0-9]+[A-Za-z]?\s+.*[A-Za-z].*")
FOOTER_METADATA = re.compile(
    r"(?:tel\.?|telephone|phone)\s*:?\s*\+?[0-9][0-9 ().-]+"
    r"|page\s+[0-9]+(?:\s*(?:of|/)\s*[0-9]+)?",
    re.I,
)
PAYMENT_HANDLER = re.compile(
    r"(?:payments? (?:handled|processed) by|payment processor)\s*:?\s+(.+)", re.I
)
CODES = frozenset(
    "AED ARS AUD BDT BGN BHD BRL CAD CHF CLP CNY COP CZK DKK EGP EUR GBP GHS HKD "
    "HUF IDR ILS INR ISK JPY KES KRW KWD LKR MAD MXN MYR NGN NOK NZD OMR PEN PHP "
    "PKR PLN QAR RON RSD RUB SAR SEK SGD THB TRY TWD UAH USD VND XAF XOF ZAR".split()
)
SYMBOLS = {
    "US$": "USD", "CA$": "CAD", "C$": "CAD", "AU$": "AUD", "A$": "AUD",
    "NZ$": "NZD", "HK$": "HKD", "S$": "SGD", "€": "EUR", "£": "GBP", "₹": "INR",
}
MONEY = re.compile(
    r"(?P<sign>-)?\s*(?P<prefix>[A-Za-z]{3}(?![A-Za-z])|[A-Za-z]{0,2}\$|[€£₹¥])?\s*"
    r"(?P<number>-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?)"
    r"\s*(?P<suffix>[A-Za-z]{3}|[A-Za-z]{0,2}\$|[€£₹¥])?",
)


def unique(values):
    """Return a value only when all supplied candidates agree."""
    candidates = set(values)
    return candidates.pop() if len(candidates) == 1 else None


def labeled_rows(text):
    for row in text.splitlines():
        cells = re.split(r"\s{2,}", row.strip())
        for index, cell in enumerate(cells):
            match = LABEL.fullmatch(cell)
            if not match:
                continue
            label, value = match.groups()
            if not value and index + 1 < len(cells):
                neighbor = cells[index + 1]
                if not LABEL.fullmatch(neighbor):
                    value = neighbor
            yield FIELD_BY_LABEL[label.lower()], value.strip()


def numeric_order(text):
    hints = set()
    for match in DATE_IN_TEXT.finditer(text):
        first, _, second, _ = NUMERIC_DATE.fullmatch(match[0]).groups()
        if 12 < int(first) <= 31 and 1 <= int(second) <= 12:
            hints.add("DMY")
        if 12 < int(second) <= 31 and 1 <= int(first) <= 12:
            hints.add("MDY")
    for first, second in re.findall(r"\b([DM]{2})[/.-]([DM]{2})[/.-]YYYY\b", text.upper()):
        if (first, second) in {("DD", "MM"), ("MM", "DD")}:
            hints.add("DMY" if first == "DD" else "MDY")
    return unique(hints) or "DMY"


def normalize_date(value, order):
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            return date.fromisoformat(value).isoformat()
        match = NUMERIC_DATE.fullmatch(value)
        if match:
            first, _, second, year = match.groups()
            day, month = (int(first), int(second))
            if int(second) > 12 or (int(first) <= 12 and order == "MDY"):
                day, month = month, day
            return date(int(year), month, day).isoformat()
    except ValueError:
        return None

    value = value.replace(",", "")
    for pattern in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_money(value):
    match = MONEY.fullmatch(value)
    if not match:
        return None
    sign, prefix, number, suffix = match.groups()
    if sign and number.startswith("-"):
        return None
    tokens = {token for token in (prefix, suffix) if token}
    if any(token.upper() not in CODES and token.upper() not in SYMBOLS and token not in {"$", "¥"} for token in tokens):
        return None
    amount = Decimal((sign or "") + number.replace(",", ""))
    places = max(2, -amount.as_tuple().exponent)
    return format(amount, f".{places}f"), tokens


def identify_currency(tokens):
    explicit = {token.upper() for token in tokens if token.upper() in CODES}
    explicit.update(SYMBOLS[token.upper()] for token in tokens if token.upper() in SYMBOLS)
    if explicit:
        return unique(explicit)
    return "USD" if "$" in tokens and "¥" not in tokens else None


def vendor_name(candidates, text):
    if candidates:
        return unique(name for name in candidates if any(char.isalpha() for char in name))

    pages = [page for page in text.split("\f") if page.strip()]
    if not pages:
        return None

    # The heading before the recipient and the invoice's sign-off can each
    # identify the issuer. Conflicting legal names require manual review.
    headings = []
    for row in pages[0].splitlines():
        if RECIPIENT.search(row):
            break
        if row.strip():
            headings.append(row.strip())
        if len(headings) == 5:
            break
    names = {
        cell for row in headings for cell in re.split(r"\s{2,}", row)
        if COMPANY.search(cell) and not LABEL.fullmatch(cell)
    }

    closing_rows = [row.strip() for row in pages[-1].splitlines() if row.strip()]
    while closing_rows and FOOTER_METADATA.fullmatch(closing_rows[-1]):
        closing_rows.pop()
    if len(closing_rows) >= 3:
        signoff, name, address = closing_rows[-3:]
        handlers = {
            " ".join(match[1].split()).rstrip(".").casefold()
            for row in text.splitlines()
            for cell in re.split(r"\s{2,}", row.strip())
            if (match := PAYMENT_HANDLER.fullmatch(cell))
        }
        if (
            SELLER_SIGNOFF.fullmatch(signoff)
            and COMPANY.search(name)
            and not RECIPIENT.search(name)
            and not LABEL.fullmatch(name)
            and STREET_ADDRESS.fullmatch(address)
            and " ".join(name.split()).rstrip(".").casefold() not in handlers
        ):
            names.add(name)

    return unique(names)


def identify_fields(text):
    candidates = defaultdict(list)
    for field, value in labeled_rows(text):
        if value:
            candidates[field].append(value)

    money = []
    for field in ("balance", "due", "total"):
        if candidates[field]:
            money = [item for value in candidates[field] if (item := normalize_money(value))]
            break

    total = unique(amount for amount, _ in money)
    currency_tokens = set(candidates["currency"])
    if total is not None:
        for _, tokens in money:
            currency_tokens.update(tokens)

    order = numeric_order(text)
    return {
        "vendor_name": vendor_name(candidates["vendor_name"], text),
        "invoice_number": unique(
            number for number in candidates["invoice_number"] if NUMBER.fullmatch(number)
        ),
        "invoice_date": unique(
            parsed for value in candidates["invoice_date"]
            if (parsed := normalize_date(value, order))
        ),
        "currency": identify_currency(currency_tokens),
        "total_amount_due": total,
    }
