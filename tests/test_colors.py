import random

import pytest

from tincture.color import (
    delta_e, from_oklch, out_of_gamut, parse_color, to_hex, to_oklab, to_oklch,
)
from tincture.contrast import apca, compare, format_ratio, grade, suggest, wcag
from tincture.cvd import TABLE, simulate
from tincture.palette import apply_overrides, generate

P = parse_color


@pytest.mark.parametrize("text, expected", [
    ("#fff", "#ffffff"),
    ("ABC", "#aabbcc"),
    ("  #386B8E ", "#386b8e"),
    ("white", "#ffffff"),
    ("rgb(255, 0, 128)", "#ff0080"),
    ("rgb(100% 0% 50%)", "#ff0080"),
    ("hsl(120, 100%, 50%)", "#00ff00"),
    ("hsl(240deg 100% 25%)", "#000080"),
    ("oklch(100% 0 0)", "#ffffff"),
    ("oklch(0 0 0)", "#000000"),
])
def test_parse_colors(text, expected):
    assert to_hex(P(text)) == expected


@pytest.mark.parametrize("value", [
    "", "#12", "#1234", "#12345678", "#gggggg", "rgb(256,0,0)",
    "rgb(-1,0,0)", "rgb(1,2)", "rgb(1,2,3,0.5)", "hsl(0,101%,50%)",
    "oklch(0.5,-0.1,20)", "oklch(nan 0 0)", "transparent", None, 12,
    "rgb(" + "9" * 150 + ",0,0)",
])
def test_reject_invalid_colors(value):
    with pytest.raises(ValueError):
        P(value)


@pytest.mark.parametrize("color, expected", [
    ("#ffffff", (1, 0, 0)),
    ("#000000", (0, 0, 0)),
    ("#ff0000", (0.627955, 0.224863, 0.125846)),
    ("#00ff00", (0.866440, -0.233888, 0.179498)),
    ("#0000ff", (0.452014, -0.032457, -0.311528)),
])
def test_oklab_reference_values(color, expected):
    assert to_oklab(P(color)) == pytest.approx(expected, abs=2e-6)


def test_oklch_round_trip():
    rng = random.Random(42)
    colors = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255)]
    colors += [(v, v, v) for v in range(0, 256, 15)]
    colors += [tuple(rng.randrange(256) for _ in range(3)) for _ in range(500)]
    for color in colors:
        assert from_oklch(*to_oklch(color)) == color


def test_gamut_mapping_preserves_lightness_and_hue():
    assert out_of_gamut(0.7, 0.4, 150)
    mapped = from_oklch(0.7, 0.4, 150)
    l, c, h = to_oklch(mapped)
    assert l == pytest.approx(0.7, abs=0.005)
    assert 0 < c < 0.4
    assert h == pytest.approx(150, abs=2)
    assert all(0 <= channel <= 255 for channel in mapped)


def test_known_wcag_ratios():
    assert wcag(P("#000"), P("#fff")) == pytest.approx(21)
    assert wcag(P("#386b8e"), P("#386b8e")) == pytest.approx(1)
    assert wcag(P("#777"), P("#fff")) == pytest.approx(4.48, abs=0.005)
    assert wcag(P("#767676"), P("#fff")) == pytest.approx(4.54, abs=0.005)
    assert wcag(P("#fff"), P("#f00")) == pytest.approx(4.0, abs=0.01)


def test_contrast_grading_does_not_round_up_to_pass():
    result = compare(P("#777"), P("#fff"))
    assert result["passes"] == {"aa-large": True, "aa": False, "aaa": False}
    assert format_ratio(result["wcag"]) == "4.48"
    assert format_ratio(4.4999) == "4.49"
    assert format_ratio(6.999) == "6.99"
    assert [grade(x) for x in (2.99, 3, 4.5, 7)] == ["Fail", "AA large", "AA", "AAA"]


@pytest.mark.parametrize("fg,bg,expected", [
    ("#000000", "#ffffff", 106.0407),
    ("#ffffff", "#000000", -107.8847),
    ("#aaaaaa", "#ffffff", 45.8346),
    ("#777777", "#ffffff", 71.1111),
    ("#ffffff", "#777777", -76.5819),
    ("#112233", "#ddeeff", 91.6683),
    ("#888888", "#888888", 0),
    ("#030303", "#000000", 0),
    ("#ff0000", "#0000ff", -20.3133),
])
def test_apca_reference_values(fg, bg, expected):
    # Values from the reference apca-w3 implementation, constants 0.0.98G-4g.
    assert apca(P(fg), P(bg)) == pytest.approx(expected, abs=0.0001)


@pytest.mark.parametrize("fg,bg", [
    ("#777777", "#ffffff"),
    ("#5a8eb3", "#ffffff"),
    ("#777777", "#555555"),
    ("#ff0000", "#00ff00"),
    ("#ffffff", "#eeeeee"),
    ("#123456", "#234567"),
    ("#ffff00", "#808080"),
    ("#808080", "#000000"),
    ("#abcdef", "#abcdef"),
])
@pytest.mark.parametrize("level,target", [("aa-large", 3), ("aa", 4.5), ("aaa", 7)])
def test_suggestions_pass_after_quantization(fg, bg, level, target):
    result = suggest(P(fg), P(bg), level)
    original = P(fg)
    if wcag(original, P(bg)) >= target:
        assert result["nearest"]["hex"] == fg
        assert result["nearest"]["direction"] == "unchanged"
        return

    candidates = [result[d] for d in ("darker", "lighter") if result[d]]
    if not candidates:
        best = max(wcag((0, 0, 0), P(bg)), wcag((255, 255, 255), P(bg)))
        assert best < target
        assert result["nearest"] is None
        return

    for candidate in candidates:
        actual = P(candidate["hex"])
        assert wcag(actual, P(bg)) >= target
        if candidate["direction"] == "darker":
            assert to_oklch(actual)[0] < to_oklch(original)[0]
        else:
            assert to_oklch(actual)[0] > to_oklch(original)[0]
    assert result["nearest"]["distance"] == min(c["distance"] for c in candidates)


def test_known_fixes():
    assert suggest(P("#777"), P("#fff"), "aa")["nearest"]["hex"] == "#767676"
    assert suggest(P("#777"), P("#fff"), "aaa")["nearest"]["hex"] == "#595959"
    assert suggest(P("#222"), P("#777"), "aaa")["nearest"] is None


@pytest.mark.parametrize("kind,color,expected", [
    ("protan", "#ff0000", "#6d5f00"),
    ("deutan", "#00ff00", "#efd63a"),
    ("tritan", "#0000ff", "#006b96"),
    ("deutan", "#0000ff", "#003dfb"),
])
def test_cvd_reference_primaries(kind, color, expected):
    assert to_hex(simulate(P(color), kind)) == expected


@pytest.mark.parametrize("kind", ["protan", "deutan", "tritan"])
def test_cvd_preserves_neutrals_and_zero_severity(kind):
    for matrix in TABLE[kind]:
        for row in range(3):
            assert sum(matrix[row * 3:row * 3 + 3]) == pytest.approx(1, abs=3e-6)
    for gray in (0, 32, 127, 200, 255):
        simulated = simulate((gray, gray, gray), kind)
        assert max(abs(c - gray) for c in simulated) <= 1
    assert simulate(P("#e84532"), kind, 0) == P("#e84532")
    original = P("#e84532")
    assert delta_e(original, simulate(original, kind, 0.5)) < delta_e(original, simulate(original, kind, 1))


@pytest.mark.parametrize("seed", ["#386b8e", "#ffdd00", "#000", "#fff", "#808080", "#f00", "#102030"])
def test_palette_order_and_seed_preservation(seed):
    colors = generate(seed)
    tonal = [c for c in colors if c["key"].isdigit()]
    assert len(tonal) == 11
    lightnesses = [to_oklch(P(c["hex"]))[0] for c in tonal]
    assert lightnesses == sorted(lightnesses, reverse=True)
    seeds = [c for c in colors if c["seed"]]
    assert len(seeds) == 1
    assert seeds[0]["hex"] == to_hex(P(seed))


def test_palette_options():
    colors = generate("#386b8e", chroma=0, preserve_seed=False, endpoints=False, neutrals=True)
    assert len(colors) == 14
    for c in colors[:11]:
        r, g, b = P(c["hex"])
        assert r == g == b
    assert not any(c["seed"] for c in colors)


@pytest.mark.parametrize("options", [
    {"chroma": -1}, {"chroma": float("nan")}, {"chroma": True},
    {"hue_shift": 90}, {"neutrals": "yes"},
])
def test_invalid_palette_options(options):
    with pytest.raises(ValueError):
        generate(**options)


def test_overrides():
    base = generate()
    edited = apply_overrides(base, {"600": "#123456"})
    item = next(c for c in edited if c["key"] == "600")
    assert item["hex"] == "#123456" and item["edited"] and not item["seed"]
    assert next(c for c in base if c["key"] == "600")["hex"] == "#386b8e"
    with pytest.raises(ValueError):
        apply_overrides(base, {"missing": "#fff"})
