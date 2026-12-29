"use strict";

const $ = (id) => document.getElementById(id);

const defaults = {
  seed: "#386b8e",
  name: "brand",
  chroma: 1,
  hue_shift: 0,
  preserve_seed: true,
  endpoints: true,
  neutrals: false,
  vision: "normal",
  severity: 1,
};

const visionNames = {
  normal: "Typical vision",
  protan: "Protanopia",
  deutan: "Deuteranopia",
  tritan: "Tritanopia",
};

const presets = [
  ["Slate blue", "#386b8e"],
  ["Terracotta", "#b85c43"],
  ["Forest", "#39785b"],
  ["Plum", "#83558f"],
  ["Mustard", "#d5a52c"],
  ["Rose", "#bf5278"],
];

const levelNames = {
  "aa-large": "AA large",
  aa: "AA",
  aaa: "AAA",
};

let options = { ...defaults };
let overrides = {};
let data = null;
let selected = { fg: { key: "500" }, bg: { key: "white" } };
let metric = "both";
let format = "css";
let paletteRequest = 0;
let pairRequest = 0;
let debounceTimer;
let toastTimer;
let pendingPalette = false;
let showBackgroundFixes = false;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(className, text, onClick) {
  const node = el("button", className, text);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

async function api(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed");
  return result;
}

function showError(node, message) {
  node.textContent = message || "";
  node.hidden = !message;
}

function toast(message) {
  clearTimeout(toastTimer);
  $("toast").textContent = message;
  $("toast").classList.add("visible");
  toastTimer = setTimeout(() => $("toast").classList.remove("visible"), 2200);
}

function findColor(key) {
  return data ? data.colors.find((color) => color.key === key) : undefined;
}

function resolve(ref) {
  if (ref.key) {
    const color = findColor(ref.key);
    if (color) return color.hex;
  }
  return ref.hex || "#ffffff";
}

function refLabel(ref) {
  if (ref.key && findColor(ref.key)) return data.name + "-" + ref.key;
  return "Custom color";
}

function signed(value) {
  const rounded = Math.round(value * 10) / 10;
  if (rounded === 0) return "0.0";
  return (rounded > 0 ? "+" : "−") + Math.abs(rounded).toFixed(1);
}

function readControls() {
  options = {
    seed: $("seed").value.trim(),
    name: $("name").value.trim(),
    chroma: Number($("chroma").value),
    hue_shift: Number($("hue-shift").value),
    preserve_seed: $("preserve").checked,
    endpoints: $("endpoints").checked,
    neutrals: $("neutrals").checked,
    vision: $("vision").value,
    severity: Number($("severity").value),
  };
  updateControlLabels();
}

function writeControls() {
  $("seed").value = options.seed;
  $("name").value = options.name;
  $("chroma").value = options.chroma;
  $("hue-shift").value = options.hue_shift;
  $("preserve").checked = options.preserve_seed;
  $("endpoints").checked = options.endpoints;
  $("neutrals").checked = options.neutrals;
  $("vision").value = options.vision;
  $("severity").value = options.severity;
  updateControlLabels();
}

function updateControlLabels() {
  $("chroma-out").textContent = Math.round(options.chroma * 100) + "%";
  $("hue-out").textContent = (options.hue_shift > 0 ? "+" : "") + options.hue_shift + "°";
  $("severity-out").textContent = Math.round(options.severity * 100) + "%";
}

function sameGeneration(a, b) {
  return ["seed", "chroma", "hue_shift", "preserve_seed", "endpoints", "neutrals"]
    .every((key) => a[key] === b[key]);
}

function scheduleUpdate() {
  const previous = options;
  readControls();

  // Regenerating the scale discards edits; viewing or renaming it does not.
  if (!sameGeneration(previous, options)) {
    overrides = {};
  }

  paletteRequest += 1;
  pendingPalette = true;
  setExportEnabled(false);
  for (const fix of document.querySelectorAll(".fix-option button")) fix.disabled = true;
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(updatePalette, 100);
}

function setExportEnabled(enabled) {
  $("copy").disabled = !enabled;
  $("download").disabled = !enabled;
}

async function updatePalette() {
  clearTimeout(debounceTimer);
  const request = ++paletteRequest;
  pendingPalette = true;
  setExportEnabled(false);
  $("status").textContent = "Updating…";

  try {
    const result = await api("/api/palette", { ...options, overrides: { ...overrides } });
    if (request !== paletteRequest) return;
    data = result;
    pendingPalette = false;
    showError($("error"), "");
    $("seed-picker").value = data.seed;
    $("status").textContent = data.colors.length + " colors";
    setExportEnabled(true);
    renderPalette();
    await updatePair();
  } catch (error) {
    if (request !== paletteRequest) return;
    $("status").textContent = "Check settings";
    showError($("error"), error.message);
  }
}

function renderPalette() {
  const focusId = document.activeElement?.dataset?.focus;

  const swatches = $("swatches");
  swatches.replaceChildren();
  for (const color of data.colors) {
    const wrap = el("div", "swatch");
    const sample = button("swatch-color", "", () => {
      selected.fg = { key: color.key };
      updatePair();
    });
    sample.style.backgroundColor = color.view;
    sample.style.color = color.text;
    sample.dataset.focus = "swatch-" + color.key;
    sample.setAttribute("aria-label", "Use " + color.label + " " + color.hex + " as foreground");
    sample.title = color.hex + " · OKLCH " + formatLch(color.oklch);
    sample.append(el("span", "swatch-number", color.label));
    if (color.seed || color.edited) {
      sample.append(el("span", "swatch-tag", color.seed ? "seed" : "edited"));
    }

    const hex = button("swatch-hex", color.hex, () => copyText(color.hex, "Copied " + color.hex));
    hex.setAttribute("aria-label", "Copy " + color.label + " color " + color.hex);

    const bg = button("swatch-bg", "As background", () => {
      selected.bg = { key: color.key };
      updatePair();
    });
    bg.setAttribute("aria-label", "Use " + color.label + " as background");
    wrap.append(sample, hex, bg);
    swatches.append(wrap);
  }

  const seedInfo = data.colors.find((c) => c.seed);
  const mapped = data.colors.filter((c) => c.mapped).length;
  let details = "Seed " + data.seed;
  if (seedInfo) details += " · OKLCH " + formatLch(seedInfo.oklch);
  if (mapped) details += " · " + mapped + (mapped === 1 ? " tone" : " tones") + " reduced in chroma to fit sRGB";
  $("seed-details").textContent = details;

  const editCount = Object.keys(overrides).length;
  $("clear-edits").hidden = editCount === 0;
  $("edit-note").textContent = editCount
    ? editCount + " edited " + (editCount === 1 ? "color" : "colors")
    : "Click a hex value to copy it.";

  renderMatrix();
  renderSimulations();
  renderExport();
  restoreFocus(focusId);
}

function restoreFocus(focusId) {
  if (!focusId) return;
  for (const node of document.querySelectorAll("[data-focus]")) {
    if (node.dataset.focus === focusId) {
      node.focus({ preventScroll: true });
      break;
    }
  }
}

function formatLch(lch) {
  return (lch[0] * 100).toFixed(1) + "% " + lch[1].toFixed(3) + " " + lch[2].toFixed(1) + "°";
}

function renderMatrix() {
  if (!data) return;
  const table = $("matrix");
  const focusId = document.activeElement?.dataset?.focus;
  table.replaceChildren();

  const level = $("filter").value;
  const head = el("thead");
  const row = el("tr");
  const corner = el("th", "corner", "Fg / Bg");
  corner.scope = "col";
  row.append(corner);
  for (const color of data.colors) {
    const th = el("th");
    th.scope = "col";
    const chip = el("span", "head-chip");
    chip.style.backgroundColor = color.view;
    chip.setAttribute("aria-hidden", "true");
    th.append(chip, el("span", "", color.label));
    th.title = color.hex;
    row.append(th);
  }
  head.append(row);
  table.append(head);

  const body = el("tbody");
  let passing = 0;
  data.colors.forEach((fg, i) => {
    const tr = el("tr");
    const th = el("th", "row-head");
    th.scope = "row";
    const chip = el("span", "head-chip");
    chip.style.backgroundColor = fg.view;
    chip.setAttribute("aria-hidden", "true");
    th.append(chip, el("span", "", fg.label));
    tr.append(th);

    data.colors.forEach((bg, j) => {
      const pairData = data.matrix[i][j];
      const pass = pairData.passes[level];
      if (i !== j && pass) passing += 1;
      const td = el("td");
      const cell = button("matrix-cell " + (pass ? "pass" : "fail"), "", () => {
        selected = { fg: { key: fg.key }, bg: { key: bg.key } };
        updatePair();
      });

      // Use a neutral background for the matrix so every value remains
      // readable, while the pair inspector previews the actual combination.
      const active = selected.fg.key === fg.key && selected.bg.key === bg.key;
      cell.dataset.focus = "cell-" + fg.key + "-" + bg.key;
      cell.setAttribute("aria-pressed", String(active));
      cell.setAttribute(
        "aria-label",
        fg.label + " on " + bg.label + ": WCAG " + pairData.display + " to 1, APCA " +
        signed(pairData.apca) + ", " + (pass ? "passes " : "fails ") + levelNames[level]
      );
      cell.title = fg.label + " on " + bg.label + " · " + pairData.display + ":1 · Lc " + signed(pairData.apca);

      if (metric === "both" || metric === "wcag") {
        cell.append(el("span", "cell-ratio", pairData.display));
      }
      if (metric === "both" || metric === "apca") {
        cell.append(el("span", "cell-apca", (metric === "both" ? "Lc " : "") + signed(pairData.apca)));
      }
      td.append(cell);
      tr.append(td);
    });
    body.append(tr);
  });
  table.append(body);

  $("matrix-summary").textContent =
    passing + " of " + data.summary.total + " different-color pairs pass " + levelNames[level];
  $("matrix-description").textContent = data.vision === "normal"
    ? "Rows are foregrounds. Columns are backgrounds. Select a cell to inspect the pair."
    : "Showing " + visionNames[data.vision].toLowerCase() + " simulation (" +
      Math.round(data.severity * 100) + "%). Rows are foregrounds; columns are backgrounds.";
  restoreFocus(focusId);
}

function renderSimulations() {
  const container = $("simulations");
  container.replaceChildren();
  for (const simulation of data.simulations) {
    const row = el("div", "simulation-row");
    const label = button("simulation-label", visionNames[simulation.kind], () => {
      $("vision").value = simulation.kind;
      readControls();
      updatePalette();
    });
    label.setAttribute("aria-pressed", String(data.vision === simulation.kind));
    label.title = "View palette and contrast matrix with " + visionNames[simulation.kind].toLowerCase();
    const strip = el("div", "simulation-strip");
    simulation.colors.forEach((hex, i) => {
      const swatch = el("div", "simulation-color", data.colors[i].label);
      swatch.style.backgroundColor = hex;
      swatch.style.color = simulation.text[i];
      swatch.title = data.colors[i].label + ": " + data.colors[i].hex + " → " + hex;
      strip.append(swatch);
    });
    row.append(label, strip);
    container.append(row);
  }
  $("vision-description").textContent =
    "Machado 2009 model at " + Math.round(data.severity * 100) +
    "% severity. Select a row name to apply that view to the palette and matrix.";

  if (data.vision === "normal") {
    $("collisions").textContent =
      "Simulation is an approximation. Don't rely on color alone to distinguish states or convey information.";
  } else if (data.collisions.length) {
    const pairs = data.collisions.map((c) => c.a + " / " + c.b).join(", ");
    $("collisions").textContent = "Pairs that become difficult to distinguish in this view: " + pairs + ".";
  } else {
    $("collisions").textContent =
      "No previously distinct pairs fall below the similarity threshold (OKLab distance 0.05) in this view.";
  }
}

async function updatePair(refreshInputs = true) {
  const request = ++pairRequest;
  for (const role of ["fg", "bg"]) {
    if (selected[role].key && !findColor(selected[role].key)) {
      selected[role] = { hex: role === "fg" ? "#111111" : "#ffffff" };
    }
  }
  const fg = resolve(selected.fg);
  const bg = resolve(selected.bg);
  try {
    const result = await api("/api/check", { foreground: fg, background: bg });
    const backgroundFixes = showBackgroundFixes
      ? await api("/api/check", { foreground: bg, background: fg })
      : null;
    if (request !== pairRequest) return;
    showError($("pair-error"), "");

    if (refreshInputs) {
      $("fg").value = result.foreground.hex;
      $("bg").value = result.background.hex;
    }
    $("fg-picker").value = result.foreground.hex;
    $("bg-picker").value = result.background.hex;
    $("fg-key").textContent = refLabel(selected.fg);
    $("bg-key").textContent = refLabel(selected.bg);

    $("preview").style.backgroundColor = result.background.hex;
    $("preview").style.color = result.foreground.hex;
    $("preview-button").style.borderColor = result.foreground.hex;

    $("wcag-value").textContent = result.display + ":1";
    $("apca-value").textContent = signed(result.apca);

    const badges = $("badges");
    badges.replaceChildren();
    for (const [level, label] of [
      ["aa-large", "AA large · 3:1"],
      ["aa", "AA · 4.5:1"],
      ["aaa", "AAA · 7:1"],
    ]) {
      const pass = result.passes[level];
      badges.append(el("span", "badge " + (pass ? "ok" : "no"), label + ": " + (pass ? "pass" : "fail")));
    }

    const notes = [];
    if (data.vision !== "normal") {
      notes.push("This inspector shows the original colors used for export.");
    }
    const lc = Math.abs(result.apca);
    if (lc >= 75) notes.push("APCA: suitable for body text.");
    else if (lc >= 60) notes.push("APCA: suitable for larger body text.");
    else if (lc >= 45) notes.push("APCA: use for large text.");
    else if (lc >= 30) notes.push("APCA: incidental large text or UI elements only.");
    else notes.push("APCA: too low for readable text.");
    notes.push("Reversed pair: Lc " + signed(result.reverse.apca) + ".");
    $("pair-note").textContent = notes.join(" ");

    renderSuggestions("suggestions", result, "fg");
    $("background-suggestions").hidden = !showBackgroundFixes;
    $("background-help").textContent = showBackgroundFixes
      ? "Hide background adjustments"
      : "Show background adjustments";
    $("background-help").setAttribute("aria-expanded", String(showBackgroundFixes));
    if (backgroundFixes) renderSuggestions("background-suggestions", backgroundFixes, "bg");

    renderMatrix();
  } catch (error) {
    if (request !== pairRequest) return;
    showError($("pair-error"), error.message);
    $("suggestions").replaceChildren(el("p", "fix-message", "Enter a valid foreground and background."));
    $("background-suggestions").replaceChildren();
    for (const id of ["wcag-value", "apca-value"]) $(id).textContent = "—";
    $("badges").replaceChildren();
    $("pair-note").textContent = "";
  }
}

function renderSuggestions(containerId, result, role) {
  const container = $(containerId);
  container.replaceChildren();
  if (role === "bg") {
    container.append(el("h3", "fix-subhead", "Adjusting the background"));
  }
  for (const level of ["aa", "aaa"]) {
    const suggestion = result.suggestions[level];
    const group = el("div", "fix-group");
    const heading = el("div", "fix-heading");
    heading.append(
      el("h3", "", level === "aa" ? "AA normal text" : "AAA enhanced contrast"),
      el("span", "", suggestion.target + ":1 minimum")
    );
    group.append(heading);

    if (!suggestion.nearest) {
      group.append(el("p", "fix-message", role === "fg"
        ? suggestion.message
        : "No background can reach this contrast with the current foreground."));
    } else if (suggestion.nearest.direction === "unchanged") {
      group.append(el("p", "fix-message already",
        "The current pair already meets " + levelNames[level] + ". No change needed."));
    } else {
      const candidates = [suggestion.darker, suggestion.lighter]
        .filter(Boolean)
        .sort((a, b) => a.distance - b.distance);
      for (const candidate of candidates) {
        const item = el("div", "fix-option");
        const sample = el("div", "fix-sample", "Aa");
        sample.style.backgroundColor = role === "fg" ? result.background.hex : candidate.hex;
        sample.style.color = role === "fg" ? candidate.hex : result.foreground.hex;
        sample.setAttribute("aria-hidden", "true");

        const info = el("div", "fix-info");
        const title = el("div", "fix-title");
        title.append(el("code", "", candidate.hex));
        if (candidates.length > 1 && candidate === candidates[0]) {
          title.append(el("span", "nearest", "Nearest"));
        }
        info.append(title);

        const details = [
          candidate.direction === "darker" ? "Darker" : "Lighter",
          candidate.display + ":1",
        ];
        // The reversed check gives APCA for the opposite polarity.
        if (role === "fg") details.push("Lc " + signed(candidate.apca));
        info.append(el("div", "fix-details", details.join(" · ")));

        const linked = Boolean(selected[role].key);
        const apply = button("button small", linked ? "Apply to palette" : "Use color", () => {
          applyFix(role, candidate.hex);
        });
        apply.disabled = pendingPalette || !$("error").hidden;
        apply.setAttribute(
          "aria-label",
          (linked ? "Apply " : "Use ") + candidate.hex + " for " + levelNames[level] +
          (role === "fg" ? " foreground" : " background")
        );
        item.append(sample, info, apply);
        group.append(item);
      }
    }
    container.append(group);
  }
}

function applyFix(role, hex) {
  const ref = selected[role];
  if (ref.key) {
    overrides[ref.key] = hex;
    updatePalette().then(() => toast("Updated " + data.name + "-" + ref.key));
  } else {
    selected[role] = { hex };
    updatePair().then(() => toast("Using " + hex));
  }
}

function renderExport() {
  if (!data) return;
  $("export-code").firstElementChild.textContent = data.exports[format].content;
  for (const tab of document.querySelectorAll("[data-format]")) {
    tab.setAttribute("aria-pressed", String(tab.dataset.format === format));
  }
}

async function copyText(text, message) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const area = el("textarea", "copy-buffer");
      area.value = text;
      document.body.append(area);
      area.select();
      const copied = document.execCommand("copy");
      area.remove();
      if (!copied) throw new Error("Copy failed");
    }
    toast(message);
  } catch {
    toast("Could not copy. Download the file or select the text manually.");
  }
}

function setSeed(hex) {
  $("seed").value = hex;
  readControls();
  overrides = {};
  updatePalette();
}

function setup() {
  for (const [name, hex] of presets) {
    const preset = button("preset", "", () => setSeed(hex));
    preset.style.backgroundColor = hex;
    preset.title = name + " " + hex;
    preset.setAttribute("aria-label", name + " " + hex);
    $("presets").append(preset);
  }

  $("settings").addEventListener("submit", (event) => event.preventDefault());
  $("settings").addEventListener("input", (event) => {
    if (event.target.id === "seed-picker") return;
    scheduleUpdate();
  });
  $("seed-picker").addEventListener("input", () => setSeed($("seed-picker").value));

  $("random").addEventListener("click", () => {
    const bytes = crypto.getRandomValues(new Uint8Array(3));
    setSeed("#" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join(""));
  });

  $("reset").addEventListener("click", () => {
    options = { ...defaults };
    overrides = {};
    selected = { fg: { key: "500" }, bg: { key: "white" } };
    showBackgroundFixes = false;
    writeControls();
    updatePalette();
  });

  $("clear-edits").addEventListener("click", () => {
    overrides = {};
    updatePalette();
  });

  for (const role of ["fg", "bg"]) {
    let timer;
    $(role).addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        selected[role] = { hex: $(role).value.trim() };
        updatePair(false);
      }, 180);
    });
    $(role + "-picker").addEventListener("input", () => {
      selected[role] = { hex: $(role + "-picker").value };
      updatePair();
    });
  }

  $("swap").addEventListener("click", () => {
    [selected.fg, selected.bg] = [selected.bg, selected.fg];
    updatePair();
  });

  $("background-help").addEventListener("click", () => {
    showBackgroundFixes = !showBackgroundFixes;
    updatePair();
  });

  for (const control of document.querySelectorAll("[data-metric]")) {
    control.addEventListener("click", () => {
      metric = control.dataset.metric;
      for (const other of document.querySelectorAll("[data-metric]")) {
        other.setAttribute("aria-pressed", String(other === control));
      }
      renderMatrix();
    });
  }
  $("filter").addEventListener("change", renderMatrix);

  for (const tab of document.querySelectorAll("[data-format]")) {
    tab.addEventListener("click", () => {
      format = tab.dataset.format;
      renderExport();
    });
  }

  $("copy").addEventListener("click", () => {
    copyText(data.exports[format].content, "Palette copied");
  });

  $("download").addEventListener("click", () => {
    const exported = data.exports[format];
    const blob = new Blob([exported.content], { type: exported.type + ";charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = el("a");
    link.href = url;
    link.download = exported.filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  writeControls();
  updatePalette();
}

setup();
