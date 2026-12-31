"""Decide locally whether a complaint is about buying. Runs before any credentials or I/O."""

import re

UNSUPPORTED = (
    "I test buying: the cart, coupons, payment and placing an order. "
    "Tell me which of those fails. No investigation ran."
)
ON_DEMAND = "Back up and check now"
LINK = re.compile(
    r"[a-z]+://|\bwww\.|\b[\w-]+\.(?:com|net|org|io|co|in|shop|store|dev|app|example|test|uk|eu|de)\b",
    re.IGNORECASE,
)
# Unambiguous buying words. They count even when email or login is also mentioned.
BUYING = re.compile(
    r"\b(check[\s-]?(?:ing )?out|coupons?|vouchers?|discounts?|promo(?:tion(?:al)?)?s?(?: codes?)?|"
    r"pay|pays|paying|paid|payments?|buy|buys|buying|bought|purchas\w+|cart|basket|"
    r"(?:place|complete|submit|finish)\w* (?:an |my |the |their |any )?orders?|cash on delivery)\b",
    re.IGNORECASE,
)
# Weaker words. An order can also be tracked, emailed or refunded.
ORDERING = re.compile(
    r"\b(?<!in )(orders?|ordering|ordered|totals?|prices?|receipts?|sales)\b",
    re.IGNORECASE,
)
TOPICS = (
    r"newsletters?|blog|e-?mails?|smtp|seo|refund\w*|tracking|login|log(?:ged|ging)? in|"
    r"passwords?|order status|analytics|dashboard|colou?rs?|logo|font|layout|css|"
    r"translations?|payouts?|images?|photos?|menu|speed|banner"
)
OTHER = re.compile(rf"\b(?:{TOPICS})\b", re.IGNORECASE)
# "Coupon newsletter" and "order emails" name the other topic, not a purchase.
COMPOUND = re.compile(
    rf"\b(?:check[\s-]?out|coupons?|discounts?|promo\w*|orders?|payments?|purchase|cart|receipts?)"
    rf"(?: (?:page|confirmation|status))? (?:{TOPICS})\b|\brefund\w* (?:payments?|orders?)\b",
    re.IGNORECASE,
)
FAILING = re.compile(
    r"\b(fail\w*|broken?|breaks?|can(?:no|')?t|cannot|won'?t|unable|errors?|stuck|reject\w*|"
    r"not|n't|\w+n'?t|stop\w*|wrong|missing|block\w*|nothing|nobody|no one|lost|invalid|"
    r"declin\w*|crash\w*|hang\w*|loading|empty|duplicat\w*|doubl\w*|twice|disappear\w*|down|"
    r"refus\w*|ignored?|vanish\w*)\b",
    re.IGNORECASE,
)
# "My website broke" names no buying step, so checkout is the closest supported test.
SITE = re.compile(
    r"\b(web\s?sites?|sites?|web\s?shop|shop|store|storefront|woocommerce)\b",
    re.IGNORECASE,
)
TROUBLE = re.compile(
    r"\b(problems?|issues?|trouble|messed up|acting up|went wrong)\b", re.IGNORECASE
)
# SAVE10, save10 or SPRING-26, but not PHP8, HTTP500 or 24hrs.
CODE = re.compile(
    r"\b(?!(?:PHP|HTTPS?|HTML|CSS|IE|WP|WC|WOO\w*|ERR|ERROR|UTF|SHA|MP|IOS|TLS|SSL)[-_]?\d)"
    r"(?=[A-Z0-9_-]*\d)[A-Z][A-Z0-9_-]{3,30}\b",
    re.IGNORECASE,
)


def coupon_code(text):
    """A code-shaped word in the owner's text, or None."""
    match = CODE.search(text)
    return match.group(0) if match else None


def site_wide(text):
    """The owner says the whole shop is failing without naming a buying step."""
    text = text.replace("’", "'")
    return bool(
        SITE.search(text)
        and (FAILING.search(text) or TROUBLE.search(text))
        and not (
            OTHER.search(text)
            or BUYING.search(text)
            or ORDERING.search(text)
            or coupon_code(text)
        )
    )


def preflight(text):
    text = text.replace("’", "'")
    if text == ON_DEMAND:
        return None
    if LINK.search(text):
        return "Use Check a website for a URL. No connected store was tested."
    if not OTHER.search(text):
        if BUYING.search(text) or ORDERING.search(text) or site_wide(text):
            return None
        # A bare code can describe a coupon. A device, campaign or post
        # identifier alongside an unrelated complaint cannot establish intent.
        code = coupon_code(text)
        if (
            code
            and FAILING.search(text)
            and text.strip().casefold().startswith(code.casefold())
        ):
            return None
        return UNSUPPORTED
    # Another topic is present. Require a failure while actually buying.
    rest = COMPOUND.sub(" ", text)
    if BUYING.search(rest) and FAILING.search(rest):
        return None
    return UNSUPPORTED
