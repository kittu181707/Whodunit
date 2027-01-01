"""Turn plugin file changes and PHP errors into short clues. No source code leaves this file."""

import re

HOOK = re.compile(rb"\bwoocommerce_[a-z0-9_]{3,60}\b")
CODE_FILES = (".php", ".js", ".inc", ".html", ".json")
AREAS = {
    "coupon": re.compile(r"coupon|discount|voucher"),
    "cart": re.compile(r"cart|fee"),
    "price": re.compile(r"price|total|tax|currency"),
    "payment": re.compile(r"payment|gateway"),
    "checkout": re.compile(r"checkout|order|registration|login|guest|billing|field"),
    "shipping": re.compile(r"shipping"),
}
# What each verifier step exercises.
RELEVANT = {
    "Add to cart": {"cart", "checkout"},
    "Guest details": {"checkout", "shipping", "payment"},
    "Check cart total": {"price", "cart", "shipping"},
    "Apply coupon": {"coupon"},
    "Check total": {"coupon", "price", "cart"},
    "Place order": {"checkout", "payment"},
}
WINDOW = 8
MAX_BYTES = 8_000_000


def files(snapshot, slug):
    root = f"wp-content/plugins/{slug}"
    return {
        path: data
        for path, data in getattr(snapshot, "members", {}).items()
        if (path.startswith(root + "/") or path == root + ".php")
        and path.lower().endswith(CODE_FILES)
    }


def touched_hooks(old, new):
    """Hook names on or near changed lines. Names only, never the lines themselves."""
    found = {}
    spent = 0
    for path in sorted(old.keys() | new.keys()):
        before, after = old.get(path, b""), new.get(path, b"")
        if before == after:
            continue
        spent += len(before) + len(after)
        if spent > MAX_BYTES:
            break
        a, b = before.splitlines(), after.splitlines()
        for lines, other in ((a, set(b)), (b, set(a))):
            near = set()
            for i, line in enumerate(lines):
                if line not in other:
                    near.update(range(max(0, i - WINDOW), i + WINDOW + 1))
            for i in near:
                if i < len(lines):
                    for name in HOOK.findall(lines[i]):
                        key = name.decode()
                        found[key] = found.get(key, 0) + 1
    return found


def areas(hooks):
    return sorted(k for k, rule in AREAS.items() if any(rule.search(h) for h in hooks))


def php_errors(log, slug):
    """Count log lines that point into one plugin's own directory."""
    rows = [
        line
        for line in log.splitlines()
        if re.search(rf"/plugins/{re.escape(slug)}(?:/|\.php)", line)
    ]
    fatal = sum(bool(re.search(r"PHP (?:Fatal|Parse)", line)) for line in rows)
    return len(rows), fatal


def collect(cards, good, current, step, log=""):
    """Attach a clue, a score and an owner-readable motive to every changed plugin."""
    relevant = RELEVANT.get(step, set())
    for card in cards:
        hooks = touched_hooks(files(good, card["slug"]), files(current, card["slug"]))
        close = [h for h in hooks if set(areas([h])) & relevant]
        ranked = sorted(hooks, key=lambda h: (h not in close, -hooks[h], h))
        errors, fatal = php_errors(log, card["slug"])
        card["clue"] = {
            "php_errors": errors,
            "fatal": bool(fatal),
            "areas": areas(hooks),
            "hooks": ranked[:4],
        }
        card["score"] = (
            (100 if card.get("prior") else 0)
            + (20 if fatal else 0)
            + min(errors, 5)
            + (6 if close else 0)
            + (1 if hooks else 0)
        )
        if fatal:
            motive = (
                "Its code crashed with a PHP fatal error during the failed checkout."
            )
        elif close:
            motive = (
                f"Its changed code touches {close_area(close, relevant)} ({ranked[0]})."
            )
        elif errors:
            motive = "It logged PHP warnings during the failed checkout."
        elif hooks:
            motive = f"Its changed code touches WooCommerce ({ranked[0]})."
        else:
            motive = "No link to checkout found in its changed files."
        card["motive"] = motive


def close_area(hooks, relevant):
    names = {
        "coupon": "coupon rules",
        "cart": "the cart",
        "price": "prices and totals",
        "payment": "payments",
        "checkout": "the checkout",
        "shipping": "shipping",
    }
    return names[next(a for a in areas(hooks) if a in relevant)]


def lead(cards):
    """The one plugin a fatal error points at, if there is exactly one."""
    named = [c for c in cards if c.get("clue", {}).get("fatal")]
    return named[0] if len(named) == 1 else None
