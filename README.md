# tincture

tincture is an offline color palette workbench. Give it a seed color and it generates an OKLCH tonal palette, checks WCAG 2.x and APCA contrast for every foreground/background pair, simulates color vision deficiencies, and suggests lightness changes for pairs that fail. The web UI and CLI use the same Python implementation and need nothing outside the standard library.

## Screenshots

![Palette generated from slate blue, with a selected pair and contrast fixes](screenshots/workbench.png)

![Contrast matrix for a terracotta palette under deuteranopia simulation](screenshots/contrast-matrix.png)

![Color vision comparison and JSON design token export](screenshots/simulation-export.png)

## How to use

Requires Python 3.11 or later. From this directory:

\`\`\`bash
python -m tincture serve --open
\`\`\`

Open http://127.0.0.1:8765 if you didn't pass \`--open\`. Use \`--port 0\` to pick a free port. The server only listens on localhost.

To install the \`tincture\` command instead:

\`\`\`bash
python -m pip install .
tincture serve
\`\`\`

### Web workbench

- Enter a seed as hex, \`rgb()\`, \`hsl()\`, or \`oklch()\`. The palette runs from 50 to 950, plus black and white. By default, the tone closest to the seed keeps the exact seed color.
- Adjust chroma and hue variation, or add three tinted neutrals.
- Click a swatch to select its foreground, or select a cell in the contrast matrix. You can also type any pair into the inspector.
- Apply a lighter or darker suggestion to the palette. Changing the generation settings discards manual edits; changing the viewing mode or palette name keeps them.
- Switch viewing modes to simulate protanopia, deuteranopia, or tritanopia. The severity slider interpolates between Machado's published matrices.
- Copy or download CSS custom properties, W3C design tokens (JSON), a Tailwind v3 configuration, or a Tailwind v4 theme. Exports always use the original colors, even while a vision simulation is active.

### CLI

Quote colors in the shell because \`#\` starts a comment.

\`\`\`bash
tincture check '#777' '#fff'

tincture palette '#386b8e' --name accent --format css -o colors.css
tincture palette '#b85c43' --format json --neutrals --set '500=#a4412b'
tincture palette '#39785b' --format tailwind -o tailwind.config.cjs
tincture palette '#39785b' --format tailwind4 --hue-shift 12

tincture matrix '#386b8e'
tincture matrix '#111' '#777' '#fff' --apca
tincture simulate '#ff0000' '#00ff00' '#0000ff' --severity 0.6
\`\`\`

For CI, \`check --require aa\` exits with status 1 when the pair fails. Other levels are \`aa-large\` (3:1) and \`aaa\` (7:1). Invalid input exits with status 2.

\`\`\`bash
tincture check '#767676' white --require aa --json
\`\`\`

Only opaque colors are supported. Composite transparent colors onto their background before checking them.

### Tests

\`\`\`bash
python -m pip install pytest
python -m pytest
\`\`\`

## Problems faced

- **Adjustments reported the wrong lightness change.** The auto-fix search found the edge of a range that rounds to the same 8-bit color. Going from \`#777777\` to \`#767676\`, it reported a lightness change of −0.0017, although the actual colors differ by about −0.0034. The reported change and the choice between lighter and darker fixes now use the final quantized colors.
- **Half-value RGB percentages rounded down.** \`rgb(100% 0% 50%)\` became \`#ff007f\`. Multiplying by a precomputed scale produced 127.49999999999999 instead of 127.5. Dividing the percentage by 100 before scaling to the channel range fixed it.
- **Displaying contrast near a threshold.** Simply truncating ratios to two decimals made \`#777\` on white read as 4.47, while the usual value is 4.48. The display now rounds normally, except when rounding would make a failing ratio appear to meet a WCAG threshold.
- **Tailwind export indentation.** The generated JSON started in the right place, but its continuation lines were indented two spaces too far. The continuation indentation now matches the surrounding configuration.
- **Blank first page load.** The HTML contained an escaped closing script tag, which swallowed the rest of the page. It was only caught by opening the app in a browser; the server itself returned the file successfully.
- **Ambiguous test input.** A CLI test used \`bad\` as invalid input, but the parser also accepts three-digit hex without a leading \`#\`, so it interpreted it as \`#bbaadd\`. The test now uses \`not-a-color\`.

## Implementation notes

Colors outside sRGB are mapped by reducing OKLCH chroma at constant lightness and hue. Auto-fix searches both lighter and darker directions and returns the smaller change that passes WCAG. Some midtone backgrounds cannot reach 7:1 even against black or white; in that case the app asks you to change the background.

APCA uses the 0.98G-4g constants. Positive Lc means dark text on a light background; negative Lc means light text on a dark background. APCA is intended for web content on self-illuminated displays; see the [APCA reference implementation](https://github.com/Myndex/apca-w3) for its terms.

References: [Ottosson's OKLab](https://bottosson.github.io/posts/oklab/), [WCAG 2.2 contrast](https://www.w3.org/TR/WCAG22/#contrast-minimum), [Machado et al. 2009](https://www.inf.ufrgs.br/~oliveira/pubs_files/CVD_Simulation/CVD_Simulation.html).

## License

MIT. See [LICENSE](LICENSE).
