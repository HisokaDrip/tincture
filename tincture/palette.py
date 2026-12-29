import re

from .color import RGB, from_oklch, out_of_gamut, parse_color, to_hex, to_oklch

STEPS: dict[str, float] = {
    "50": 0.975,
    "100": 0.945,
    "200": 0.885,
    "300": 0.805,
    "400": 0.715,
    "500": 0.625,
    "600": 0.535,
    "700": 0.455,
    "800": 0.375,
    "900": 0.295,
    "950": 0.225,
}

# Taper chroma toward white and black before the sRGB boundary forces it down.
CHROMA = {
    "50": 0.18,
    "100": 0.32,
    "200": 0.52,
    "300": 0.73,
    "400": 0.90,
    "500": 1.00,
    "600": 1.00,
    "700": 0.94,
    "800": 0.82,
    "900": 0.66,
    "950": 0.48,
}


def number(value, label: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    if not lo <= value <= hi:
        raise ValueError(f"{label} must be between {lo:g} and {hi:g}")
    return float(value)


def validate_name(name: str) -> str:
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name):
        raise ValueError(
            "Palette name must start with a lowercase letter and contain up to 32 "
            "lowercase letters, digits, hyphens, or underscores"
        )
    if name in ("__proto__", "constructor", "prototype"):
        raise ValueError("This palette name is reserved; choose another")
    return name


def generate(
    seed: str = "#386b8e",
    chroma: float = 1.0,
    hue_shift: float = 0.0,
    preserve_seed: bool = True,
    neutrals: bool = False,
    endpoints: bool = True,
) -> list[dict]:
    rgb = parse_color(seed)
    seed_l, seed_c, seed_h = to_oklch(rgb)
    chroma = number(chroma, "Chroma multiplier", 0, 2)
    hue_shift = number(hue_shift, "Hue shift", -60, 60)
    for label, flag in (
        ("preserve_seed", preserve_seed),
        ("neutrals", neutrals),
        ("endpoints", endpoints),
    ):
        if not isinstance(flag, bool):
            raise ValueError(f"{label} must be true or false")

    anchor = None
    if preserve_seed:
        anchor = min(STEPS, key=lambda step: abs(STEPS[step] - seed_l))
        if endpoints and rgb in ((0, 0, 0), (255, 255, 255)):
            anchor = None

    peak_c = seed_c * chroma
    colors: list[dict] = []

    def add(key: str, color: RGB, label: str, mapped: bool = False, is_seed: bool = False):
        colors.append({
            "key": key,
            "label": label,
            "hex": to_hex(color),
            "mapped": mapped,
            "seed": is_seed,
        })

    if endpoints:
        add("white", (255, 255, 255), "White", is_seed=preserve_seed and rgb == (255, 255, 255))

    for i, (step, lightness) in enumerate(STEPS.items()):
        if step == anchor:
            add(step, rgb, step, is_seed=True)
            continue
        progress = 1 - 2 * i / (len(STEPS) - 1)
        hue = (seed_h + hue_shift * progress) % 360

        c = peak_c * CHROMA[step]
        if anchor is not None:
            c = peak_c * min(2.0, CHROMA[step] / CHROMA[anchor])
        color = from_oklch(lightness, c, hue)
        add(step, color, step, mapped=out_of_gamut(lightness, c, hue))

    if endpoints:
        add("black", (0, 0, 0), "Black", is_seed=preserve_seed and rgb == (0, 0, 0))

    if neutrals:
        neutral_c = min(0.012, seed_c * 0.12)
        for key, lightness in (("neutral-100", 0.94), ("neutral-500", 0.56), ("neutral-900", 0.27)):
            add(key, from_oklch(lightness, neutral_c, seed_h), key.replace("neutral-", "N"))

    return colors


def apply_overrides(colors: list[dict], overrides: dict | None) -> list[dict]:
    if overrides is None:
        return colors
    if not isinstance(overrides, dict):
        raise ValueError("Overrides must be an object mapping palette keys to colors")
    keys = {c["key"] for c in colors}
    unknown = set(overrides) - keys
    if unknown:
        raise ValueError(f"Unknown palette entries: {', '.join(sorted(unknown))}")
    result = []
    for item in colors:
        item = dict(item)
        if item["key"] in overrides:
            value = to_hex(parse_color(overrides[item["key"]]))
            if value != item["hex"]:
                item.update(hex=value, edited=True, seed=False, mapped=False)
        result.append(item)
    return result
