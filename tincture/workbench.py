from itertools import combinations

from .color import describe, delta_e, parse_color, to_hex
from .contrast import LEVELS, best_text, compare, suggest
from .cvd import KINDS, simulate
from .export import FORMATS, export_palette
from .palette import apply_overrides, generate, number, validate_name

PALETTE_OPTIONS = ("seed", "chroma", "hue_shift", "preserve_seed", "neutrals", "endpoints")
ALLOWED = set(PALETTE_OPTIONS) | {"name", "overrides", "vision", "severity"}


def build(options: dict | None = None) -> dict:
    options = {} if options is None else options
    if not isinstance(options, dict):
        raise ValueError("Request must be a JSON object")
    unknown = set(options) - ALLOWED
    if unknown:
        raise ValueError(f"Unknown options: {', '.join(sorted(unknown))}")

    name = validate_name(options.get("name", "brand"))
    vision = options.get("vision", "normal")
    if vision not in ("normal", *KINDS):
        raise ValueError("Vision must be normal, protan, deutan, or tritan")
    severity = number(options.get("severity", 1.0), "Severity", 0, 1)

    params = {k: options[k] for k in PALETTE_OPTIONS if k in options}
    colors = apply_overrides(generate(**params), options.get("overrides"))
    original = [parse_color(c["hex"]) for c in colors]
    viewed = [simulate(c, vision, severity) for c in original]

    entries = []
    for item, rgb, shown in zip(colors, original, viewed):
        entries.append({
            **item,
            **describe(rgb),
            "view": to_hex(shown),
            "text": to_hex(best_text(shown)),
        })

    matrix = [[compare(fg, bg) for bg in viewed] for fg in viewed]

    simulations = []
    for kind in ("normal", *KINDS):
        sim = [simulate(c, kind, severity) for c in original]
        simulations.append({
            "kind": kind,
            "colors": [to_hex(c) for c in sim],
            "text": [to_hex(best_text(c)) for c in sim],
        })

    # Flag pairs that were distinct originally but become hard to tell apart
    # under the selected simulation.
    collisions = []
    if vision != "normal":
        for i, j in combinations(range(len(colors)), 2):
            before = delta_e(original[i], original[j])
            after = delta_e(viewed[i], viewed[j])
            if before >= 5 and after < 5:
                collisions.append({
                    "a": colors[i]["key"],
                    "b": colors[j]["key"],
                    "before": round(before, 2),
                    "after": round(after, 2),
                })

    aa_count = sum(1 for i, row in enumerate(matrix) for j, cell in enumerate(row)
                   if i != j and cell["passes"]["aa"])
    total = len(colors) * (len(colors) - 1)

    return {
        "name": name,
        "seed": to_hex(parse_color(options.get("seed", "#386b8e"))),
        "vision": vision,
        "severity": severity,
        "colors": entries,
        "matrix": matrix,
        "simulations": simulations,
        "collisions": collisions,
        "summary": {"aa": aa_count, "total": total},
        "exports": {
            fmt: {"filename": f"{name}-{filename}", "type": mime,
                  "content": export_palette(colors, name, fmt)}
            for fmt, (filename, mime) in FORMATS.items()
        },
    }


def check_pair(fg: str, bg: str) -> dict:
    foreground, background = parse_color(fg), parse_color(bg)
    return {
        "foreground": describe(foreground),
        "background": describe(background),
        **compare(foreground, background),
        "suggestions": {level: suggest(foreground, background, level) for level in LEVELS},
        "reverse": compare(background, foreground),
        "cvd": [
            {
                "kind": kind,
                "foreground": to_hex(simulate(foreground, kind)),
                "background": to_hex(simulate(background, kind)),
                **compare(simulate(foreground, kind), simulate(background, kind)),
            }
            for kind in KINDS
        ],
    }
