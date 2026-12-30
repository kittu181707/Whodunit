"""Shared shape of the lab's pinned cart and browser observations. No store I/O."""

import re
import unicodedata
from urllib.parse import urlsplit

BASE = "http://127.0.0.1:8080"
NO_PRODUCT = "No usable product was found in the latest backup."
STEPS = (
    "Add to cart",
    "Guest details",
    "Check cart total",
    "Apply coupon",
    "Check total",
    "Place order",
)


def stages(choice):
    return [step for step in STEPS if step != "Apply coupon" or choice["coupon"]]


def checked_choice(choice):
    if not isinstance(choice, dict) or set(choice) != {
        "product",
        "name",
        "shipping",
        "coupon",
        "checkout",
        "store",
    }:
        raise ValueError("Invalid checkout selection")
    if (
        type(choice["product"]) is not int
        or choice["product"] < 1
        or type(choice["shipping"]) is not bool
    ):
        raise ValueError("Invalid product")
    for field, limit in (
        ("name", 512),
        ("store", 512),
        ("checkout", 2048),
        ("coupon", 256),
    ):
        value = choice[field]
        if field == "coupon" and value is None:
            continue
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > limit
            or any(unicodedata.category(c) in ("Cc", "Cs") for c in value)
        ):
            raise ValueError("Invalid cart field")
    url = urlsplit(choice["checkout"])
    if (
        not choice["checkout"].startswith(BASE + "/")
        or url.fragment
        or "\\" in choice["checkout"]
    ):
        raise ValueError("Checkout must be on loopback")
    return choice


def amount(text):
    """Compare WooCommerce's rendered amounts without assuming a currency or precision."""
    if not isinstance(text, str) or len(text) > 100 or not re.search(r"\d", text):
        raise ValueError("Invalid money field")
    s = unicodedata.normalize("NFKC", text)
    return " ".join(s.split()).replace("–", "-").replace("−", "-")


def checked_totals(choice, totals):
    keys = {"before", "total", "receipt"}
    if choice["coupon"]:
        keys.add("discount")
    if not isinstance(totals, dict) or set(totals) != keys:
        raise ValueError("Missing control totals")
    clean = {key: amount(value) for key, value in totals.items()}
    if clean["receipt"] != clean["total"]:
        raise ValueError("Receipt total differs from checkout")
    if not choice["coupon"] and clean["before"] != clean["total"]:
        raise ValueError("Cart total changed without a coupon")
    if choice["coupon"] and (
        clean["before"] == clean["total"] or not re.search("[1-9]", clean["discount"])
    ):
        raise ValueError("Coupon did not produce a discount")
    return clean


def observe(observations, key, text, expected):
    """Called by the browser verifier at the point of observation."""
    actual = amount(text)
    observations[key] = actual
    if expected is not None and actual != expected[key]:
        raise AssertionError(f"{key} differs from control")
