import json
import re

from .color import parse_color
from .palette import validate_name

FORMATS = {
    "css": ("colors.css", "text/css"),
    "json": ("tokens.json", "application/json"),
    "tailwind": ("tailwind.config.cjs", "text/javascript"),
    "tailwind4": ("theme.css", "text/css"),
}


def export_palette(colors: list[dict], name: str = "brand", fmt: str = "css") -> str:
    name = validate_name(name)
    if fmt not in FORMATS:
        raise ValueError(f"Unknown export format {fmt!r}; choose from {', '.join(FORMATS)}")

    values: dict[str, str] = {}
    for item in colors:
        key = item["key"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", key):
            raise ValueError(f"Invalid palette key {key!r}")
        rgb = parse_color(item["hex"])
        values[key] = "#{:02x}{:02x}{:02x}".format(*rgb)

    if fmt == "css":
        lines = [f"  --{name}-{key}: {value};" for key, value in values.items()]
        return ":root {\n" + "\n".join(lines) + "\n}\n"

    if fmt == "json":
        tokens = {}
        for key, value in values.items():
            rgb = parse_color(value)
            tokens[key] = {
                "$type": "color",
                "$value": {
                    "colorSpace": "srgb",
                    "components": [round(c / 255, 6) for c in rgb],
                    "hex": value,
                },
            }
        return json.dumps({name: tokens}, indent=2) + "\n"

    if fmt == "tailwind4":
        lines = [f"  --color-{name}-{key}: {value};" for key, value in values.items()]
        return "@theme {\n" + "\n".join(lines) + "\n}\n"

    nested = {name: values}
    encoded = json.dumps(nested, indent=2).replace("\n", "\n      ")
    return (
        "/** @type {import('tailwindcss').Config} */\n"
        "module.exports = {\n"
        "  theme: {\n"
        "    extend: {\n"
        f"      colors: {encoded},\n"
        "    },\n"
        "  },\n"
        "};\n"
    )
