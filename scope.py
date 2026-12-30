"""Preflight runs before credentials, backup or browser access."""

import re

UNSUPPORTED = "I can only test checkout and coupon failures. No investigation ran."
FOCUS = re.compile(
    r"\b(check[\s-]?out|coupons?|vouchers?|discounts?|promo(?:tional)? codes?|payments?|paying|place (?:an |my |the )?orders?|orders? (?:fail\w*|won.t go through)|cart total|(?:my |order )?total (?:is |looks )?wrong|back up and check now)\b",
    re.IGNORECASE,
)
OTHER = re.compile(
    r"\b(newsletter|blog|emails?|smtp|seo|refunds?|tracking|login|log in|password|order status|analytics|dashboard|colors?|colours?|logo|font|layout|css|translations?|payouts?)\b",
    re.IGNORECASE,
)


def preflight(text):
    if re.search(r"(?:[a-z]+://|www\.|\b[\w-]+\.[a-z]{2,}\b)", text, re.IGNORECASE):
        return "Use Check a website for a URL. No connected store was tested."
    if not FOCUS.search(text) or OTHER.search(text):
        return UNSUPPORTED
    return None
