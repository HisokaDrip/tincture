import argparse
import json
import sys
import webbrowser
from pathlib import Path

from . import __version__
from .color import parse_color, to_hex
from .contrast import LEVELS, apca, format_ratio, wcag
from .cvd import KINDS, simulate
from .export import FORMATS
from .workbench import build, check_pair


def _palette_args(parser):
    parser.add_argument("seed", help="starting color, e.g. '#386b8e'")
    parser.add_argument("-n", "--name", default="brand", help="palette name (default: brand)")
    parser.add_argument("-f", "--format", choices=FORMATS, default="css")
    parser.add_argument("-o", "--output", type=Path, help="write to a file instead of stdout")
    parser.add_argument("--chroma", type=float, default=1.0, help="chroma multiplier, 0 to 2")
    parser.add_argument("--hue-shift", type=float, default=0.0,
                        help="hue variation in degrees between light and dark tones, -60 to 60")
    parser.add_argument("--smooth", action="store_true",
                        help="use regular lightness steps instead of inserting the exact seed")
    parser.add_argument("--neutrals", action="store_true", help="add three tinted neutral colors")
    parser.add_argument("--no-endpoints", action="store_true", help="omit black and white")
    parser.add_argument("--set", action="append", default=[], metavar="STEP=COLOR",
                        help="override a palette entry; can be repeated")


def make_parser():
    parser = argparse.ArgumentParser(
        prog="tincture",
        description="Generate OKLCH palettes and check color contrast offline.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="start the local web workbench (default)")
    serve.add_argument("-p", "--port", type=int, default=8765, help="port; use 0 to choose a free one")
    serve.add_argument("--open", action="store_true", help="open the workbench in your browser")
    serve.add_argument("--verbose", action="store_true", help="log HTTP requests")

    check = sub.add_parser("check", help="compare a foreground and background color")
    check.add_argument("foreground")
    check.add_argument("background")
    check.add_argument("--json", action="store_true", help="print the full result as JSON")
    check.add_argument("--require", choices=LEVELS,
                       help="exit with status 1 if the pair does not meet this level")

    pal = sub.add_parser("palette", help="generate and export a tonal palette")
    _palette_args(pal)

    matrix = sub.add_parser("matrix", help="show all WCAG or APCA pairs in a palette")
    matrix.add_argument("colors", nargs="+", help="one seed color, or a list of colors to compare")
    matrix.add_argument("--apca", action="store_true", help="show signed APCA Lc instead of WCAG ratios")
    matrix.add_argument("--vision", choices=("normal", *KINDS), default="normal")
    matrix.add_argument("--severity", type=float, default=1.0)
    matrix.add_argument("--json", action="store_true")

    sim = sub.add_parser("simulate", help="simulate color vision deficiencies")
    sim.add_argument("colors", nargs="+")
    sim.add_argument("--severity", type=float, default=1.0)
    sim.add_argument("--json", action="store_true")
    return parser


def _print_json(data):
    print(json.dumps(data, indent=2))


def _check(args):
    result = check_pair(args.foreground, args.background)
    if args.json:
        _print_json(result)
    else:
        fg, bg = result["foreground"]["hex"], result["background"]["hex"]
        print(f"{fg} on {bg}")
        print(f"  WCAG 2.x   {result['display']}:1  ({result['grade']})")
        print(f"  APCA       Lc {result['apca']:+.1f}")
        print()
        for level, suggestion in result["suggestions"].items():
            label = {"aa-large": "AA large", "aa": "AA", "aaa": "AAA"}[level]
            prefix = f"  {label:<9} {suggestion['target']:>3g}:1"
            nearest = suggestion["nearest"]
            if result["passes"][level]:
                print(f"{prefix}  pass")
            elif nearest is None:
                print(f"{prefix}  fail  no foreground can reach this; change the background")
            else:
                extra = ""
                for direction in ("darker", "lighter"):
                    alt = suggestion[direction]
                    if alt and alt["hex"] != nearest["hex"]:
                        extra = f"; also {alt['hex']} ({direction}, {alt['display']}:1)"
                print(
                    f"{prefix}  fail  try {nearest['hex']} "
                    f"({nearest['direction']}, {nearest['display']}:1){extra}"
                )
    if args.require and not result["passes"][args.require]:
        return 1
    return 0


def _palette(args):
    overrides = {}
    for entry in args.set:
        key, sep, value = entry.partition("=")
        if not sep or not key or not value:
            raise ValueError(f"Expected STEP=COLOR for --set, got {entry!r}")
        overrides[key] = value
    result = build({
        "seed": args.seed,
        "name": args.name,
        "chroma": args.chroma,
        "hue_shift": args.hue_shift,
        "preserve_seed": not args.smooth,
        "neutrals": args.neutrals,
        "endpoints": not args.no_endpoints,
        "overrides": overrides,
    })
    content = result["exports"][args.format]["content"]
    if args.output:
        args.output.write_text(content, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(content)
    return 0


def _matrix(args):
    simulate((0, 0, 0), args.vision, args.severity)

    if len(args.colors) == 1:
        data = build({"seed": args.colors[0], "vision": args.vision, "severity": args.severity})
        labels = [c["label"] for c in data["colors"]]
        colors = [parse_color(c["view"]) for c in data["colors"]]
    else:
        if len(args.colors) > 32:
            raise ValueError("Compare at most 32 colors at a time")
        colors = [simulate(parse_color(c), args.vision, args.severity) for c in args.colors]
        labels = [to_hex(parse_color(c)) for c in args.colors]

    rows = [
        [apca(fg, bg) if args.apca else wcag(fg, bg) for bg in colors]
        for fg in colors
    ]
    if args.json:
        metric = "apca" if args.apca else "wcag"
        _print_json({
            "metric": metric,
            "vision": args.vision,
            "colors": [{"label": label, "hex": to_hex(c)} for label, c in zip(labels, colors)],
            "rows": rows,
            "orientation": "rows are foregrounds; columns are backgrounds",
        })
        return 0

    width = max(7, *(len(label) for label in labels)) + 1
    print("APCA Lc" if args.apca else "WCAG 2.x contrast ratios")
    print("Rows: foreground    Columns: background")
    print(" " * width + "".join(f"{label:>{width}}" for label in labels))
    for label, row in zip(labels, rows):
        cells = [
            f"{value:+.0f}" if args.apca else format_ratio(value)
            for value in row
        ]
        print(f"{label:<{width}}" + "".join(f"{cell:>{width}}" for cell in cells))
    return 0


def _simulate(args):
    result = []
    for value in args.colors:
        rgb = parse_color(value)
        item = {"original": to_hex(rgb)}
        for kind in KINDS:
            item[kind] = to_hex(simulate(rgb, kind, args.severity))
        result.append(item)
    if args.json:
        _print_json(result)
    else:
        print(f"{'original':<12}{'protan':<12}{'deutan':<12}{'tritan':<12}")
        for item in result:
            print("".join(f"{item[k]:<12}" for k in ("original", *KINDS)).rstrip())
    return 0


def main(argv=None):
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        if args.command in (None, "serve"):
            from .server import create_server

            port = getattr(args, "port", 8765)
            if not 0 <= port <= 65535:
                raise ValueError("Port must be between 0 and 65535")
            with create_server(port, getattr(args, "verbose", False)) as server:
                url = f"http://127.0.0.1:{server.server_address[1]}"
                print(f"tincture is running at {url}  (Ctrl+C to stop)", flush=True)
                if getattr(args, "open", False):
                    webbrowser.open(url)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    print("\nStopped.")
            return 0
        return {
            "check": _check,
            "palette": _palette,
            "matrix": _matrix,
            "simulate": _simulate,
        }[args.command](args)
    except (ValueError, OSError) as exc:
        print(f"tincture: {exc}", file=sys.stderr)
        return 2
