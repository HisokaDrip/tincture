import colorsys
import math
import re
from functools import lru_cache

RGB = tuple[int, int, int]
Vec = tuple[float, float, float]

NAMED = {
    "black": "#000000",
    "white": "#ffffff",
    "red": "#ff0000",
    "green": "#008000",
    "lime": "#00ff00",
    "blue": "#0000ff",
    "yellow": "#ffff00",
    "cyan": "#00ffff",
    "magenta": "#ff00ff",
    "gray": "#808080",
    "grey": "#808080",
    "orange": "#ffa500",
    "purple": "#800080",
    "teal": "#008080",
    "navy": "#000080",
}

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"


def to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def from_linear(c: float) -> float:
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * c ** (1 / 2.4) - 0.055


def linear(rgb: RGB) -> Vec:
    r, g, b = rgb
    return (to_linear(r / 255), to_linear(g / 255), to_linear(b / 255))


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(hi, max(lo, x))


def quantize_linear(values: Vec) -> RGB:
    # Python's round() uses bankers' rounding; use half-up for channel values.
    r, g, b = (math.floor(from_linear(clamp(c)) * 255 + 0.5) for c in values)
    return (r, g, b)


def to_hex(rgb: RGB) -> str:
    return "#" + "".join(f"{c:02x}" for c in rgb)


@lru_cache(maxsize=16384)
def to_oklab(rgb: RGB) -> Vec:
    r, g, b = linear(rgb)
    # Björn Ottosson's OKLab matrices (2021 revision).
    l = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def oklab_to_linear(l: float, a: float, b: float) -> Vec:
    ll = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
    mm = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
    ss = (l - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * ll - 3.3077115913 * mm + 0.2309699292 * ss,
        -1.2684380046 * ll + 2.6097574011 * mm - 0.3413193965 * ss,
        -0.0041960863 * ll - 0.7034186147 * mm + 1.7076147010 * ss,
    )


@lru_cache(maxsize=16384)
def to_oklch(rgb: RGB) -> Vec:
    l, a, b = to_oklab(rgb)
    c = math.hypot(a, b)
    if c < 1e-6:
        return (clamp(l), 0.0, 0.0)
    return (clamp(l), c, math.degrees(math.atan2(b, a)) % 360)


def _lch_linear(l: float, c: float, h: float) -> Vec:
    angle = math.radians(h)
    return oklab_to_linear(l, c * math.cos(angle), c * math.sin(angle))


def _in_gamut(rgb: Vec) -> bool:
    return all(-1e-7 <= c <= 1 + 1e-7 for c in rgb)


def from_oklch(l: float, c: float, h: float) -> RGB:
    """Convert to sRGB, reducing chroma while holding lightness and hue."""
    if not all(math.isfinite(v) for v in (l, c, h)):
        raise ValueError("OKLCH values must be finite numbers")
    if c < 0:
        raise ValueError("OKLCH chroma cannot be negative")
    if l <= 0:
        return (0, 0, 0)
    if l >= 1:
        return (255, 255, 255)

    rgb = _lch_linear(l, c, h)
    if not _in_gamut(rgb):
        lo, hi = 0.0, c
        for _ in range(20):
            mid = (lo + hi) / 2
            if _in_gamut(_lch_linear(l, mid, h)):
                lo = mid
            else:
                hi = mid
        rgb = _lch_linear(l, lo, h)
    return quantize_linear(rgb)


def out_of_gamut(l: float, c: float, h: float) -> bool:
    return not _in_gamut(_lch_linear(l, c, h))


def delta_e(a: RGB, b: RGB) -> float:
    # OKLab distance × 100; values below about 2 are hard to distinguish.
    return math.dist(to_oklab(a), to_oklab(b)) * 100


def _component(token: str, maximum: float) -> float:
    if token.endswith("%"):
        number = token[:-1]
        scale = maximum / 100
    else:
        number = token
        scale = 1.0
    if not re.fullmatch(NUMBER, number):
        raise ValueError(f"Invalid color component: {token!r}")
    value = float(number) * scale
    if not math.isfinite(value):
        raise ValueError("Color components must be finite")
    return value


@lru_cache(maxsize=4096)
def parse_color(value: str) -> RGB:
    if not isinstance(value, str):
        raise ValueError("Color must be a string")
    text = value.strip().lower()
    if not text or len(text) > 100:
        raise ValueError("Enter a color such as #3b6ea8")
    text = NAMED.get(text, text)

    digits = text[1:] if text.startswith("#") else text
    if re.fullmatch(r"[0-9a-f]{3}|[0-9a-f]{6}", digits):
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))

    match = re.fullmatch(r"(rgb|hsl|oklch)\((.*)\)", text)
    if match:
        kind, body = match.groups()
        body = body.strip()
        if "/" in body:
            raise ValueError("Transparent colors are not supported; use an opaque color")
        parts = re.split(r"\s*,\s*|\s+", body) if body else []
        if len(parts) != 3:
            raise ValueError(f"{kind}() needs exactly three opaque components")

        if kind == "rgb":
            channels = [_component(p, 255) for p in parts]
            if any(c < 0 or c > 255 for c in channels):
                raise ValueError("RGB channels must be between 0 and 255")
            r, g, b = (math.floor(c + 0.5) for c in channels)
            return (r, g, b)

        if kind == "hsl":
            hue = _component(parts[0].removesuffix("deg"), 360)
            sat, light = _component(parts[1], 100), _component(parts[2], 100)
            if not (0 <= sat <= 100 and 0 <= light <= 100):
                raise ValueError("HSL saturation and lightness must be between 0 and 100")
            channels = colorsys.hls_to_rgb((hue % 360) / 360, light / 100, sat / 100)
            r, g, b = (math.floor(c * 255 + 0.5) for c in channels)
            return (r, g, b)

        # Bare OKLCH lightness follows CSS: 0–1, or a percentage.
        light = _component(parts[0], 1)
        chroma = _component(parts[1], 0.4)
        hue = _component(parts[2].removesuffix("deg"), 360)
        if not 0 <= light <= 1 or not 0 <= chroma <= 1:
            raise ValueError("OKLCH needs lightness between 0 and 1 and chroma between 0 and 1")
        return from_oklch(light, chroma, hue)

    raise ValueError(
        f"Cannot read color {value!r}. Use hex, rgb(), hsl(), oklch(), or a basic color name."
    )


def describe(rgb: RGB) -> dict:
    l, c, h = to_oklch(rgb)
    return {
        "hex": to_hex(rgb),
        "rgb": list(rgb),
        "oklch": [round(l, 4), round(c, 4), round(h, 2)],
    }
