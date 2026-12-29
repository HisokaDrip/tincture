import math
from functools import lru_cache

from .color import RGB, describe, from_oklch, linear, to_oklch

LEVELS = {
    "aa-large": 3.0,
    "aa": 4.5,
    "aaa": 7.0,
}


@lru_cache(maxsize=16384)
def luminance(rgb: RGB) -> float:
    r, g, b = linear(rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def wcag(fg: RGB, bg: RGB) -> float:
    a, b = luminance(fg), luminance(bg)
    light, dark = max(a, b), min(a, b)
    return (light + 0.05) / (dark + 0.05)


@lru_cache(maxsize=16384)
def _apca_y(rgb: RGB) -> float:
    r, g, b = ((c / 255) ** 2.4 for c in rgb)
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    if y <= 0.022:
        y += (0.022 - y) ** 1.414
    return y


def apca(fg: RGB, bg: RGB) -> float:
    """SAPC APCA 0.0.98G-4g. Positive for dark text on a light background."""
    text, back = _apca_y(fg), _apca_y(bg)
    if abs(back - text) < 0.0005:
        return 0.0
    if back > text:
        raw = (back ** 0.56 - text ** 0.57) * 1.14
        return 0.0 if raw < 0.1 else (raw - 0.027) * 100
    raw = (back ** 0.65 - text ** 0.62) * 1.14
    return 0.0 if raw > -0.1 else (raw + 0.027) * 100


def format_ratio(ratio: float) -> str:
    rounded = round(ratio, 2)
    # Don't display a failing ratio as if it met a WCAG threshold.
    if any(ratio < threshold <= rounded for threshold in (3.0, 4.5, 7.0)):
        return f"{math.floor(ratio * 100) / 100:.2f}"
    return f"{rounded:.2f}"


def grade(ratio: float) -> str:
    if ratio >= 7:
        return "AAA"
    if ratio >= 4.5:
        return "AA"
    if ratio >= 3:
        return "AA large"
    return "Fail"


def compare(fg: RGB, bg: RGB) -> dict:
    ratio = wcag(fg, bg)
    return {
        "wcag": ratio,
        "display": format_ratio(ratio),
        "apca": round(apca(fg, bg), 2),
        "grade": grade(ratio),
        "passes": {level: ratio >= threshold for level, threshold in LEVELS.items()},
    }


def _candidate(fg: RGB, bg: RGB, target: float, direction: int) -> dict | None:
    l, c, h = to_oklch(fg)
    end = 0.0 if direction < 0 else 1.0

    def at(lightness: float) -> RGB:
        return from_oklch(lightness, c, h)

    def passes(lightness: float) -> bool:
        # Require the requested polarity too; otherwise the two directions
        # could report the same side of the background.
        color = at(lightness)
        if wcag(color, bg) < target:
            return False
        if direction < 0:
            return luminance(color) <= luminance(bg)
        return luminance(color) >= luminance(bg)

    if not passes(end):
        return None

    # Quantization makes contrast stepwise. Scan in small increments first to
    # find the first passing bracket, then refine that bracket.
    steps = 64
    failing = l
    passing = end
    for i in range(1, steps + 1):
        probe = l + (end - l) * i / steps
        if passes(probe):
            passing = probe
            break
        failing = probe

    for _ in range(16):
        mid = (failing + passing) / 2
        if passes(mid):
            passing = mid
        else:
            failing = mid

    color = at(passing)
    change = to_oklch(color)[0] - l
    return {
        **describe(color),
        "direction": "darker" if direction < 0 else "lighter",
        "delta_l": round(change, 4),
        "distance": abs(change),
        **compare(color, bg),
    }


def suggest(fg: RGB, bg: RGB, level: str = "aa") -> dict:
    if level not in LEVELS:
        raise ValueError(f"Unknown contrast level {level!r}; choose from {', '.join(LEVELS)}")
    target = LEVELS[level]
    initial = compare(fg, bg)
    if initial["wcag"] >= target:
        current = {
            **describe(fg),
            "direction": "unchanged",
            "delta_l": 0.0,
            "distance": 0.0,
            **initial,
        }
        return {"level": level, "target": target, "nearest": current, "darker": None, "lighter": None}

    darker = _candidate(fg, bg, target, -1)
    lighter = _candidate(fg, bg, target, 1)
    options = [option for option in (darker, lighter) if option is not None]
    nearest = min(options, key=lambda option: option["distance"]) if options else None

    result = {
        "level": level,
        "target": target,
        "nearest": nearest,
        "darker": darker,
        "lighter": lighter,
    }
    if nearest is None:
        result["message"] = (
            f"No foreground can reach {target:g}:1 against this background. "
            "Change the background instead."
        )
    return result


def best_text(bg: RGB) -> RGB:
    black, white = (0, 0, 0), (255, 255, 255)
    return black if wcag(black, bg) >= wcag(white, bg) else white
