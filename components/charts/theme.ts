// ONE shared Plotly template for every chart of the app: same font, same
// palette, no chart junk, light horizontal gridlines only, readable tooltips.
import type { Config, Layout } from "plotly.js";

export const FONT = '"IBM Plex Sans", ui-sans-serif, system-ui, sans-serif';
export const INK = "#24292f";
export const MUTED = "#57606a";
export const GRID = "#ececea";
export const LINE = "#d0d0cc";
export const ACCENT = "#1f4e79";
export const GRAY = "#9aa1a9";
export const LIGHT_GRAY = "#c9cdd2";

// Colour-blind-safe categorical palette for classes (checked with a CVD
// validator: adjacent pairs stay distinguishable for protan/deutan/tritan
// vision). Assigned in a FIXED order by class name, so 12B keeps its colour
// on every page whatever the filter. Classes are also labelled directly.
export const CLASS_COLORS = ["#2f6fb5", "#dd7a2c", "#1c9e82", "#c79e1b", "#cf4f63"];

export function classColor(name: string, allClassNames: string[]): string {
  const i = allClassNames.indexOf(name);
  return CLASS_COLORS[(i < 0 ? 0 : i) % CLASS_COLORS.length];
}

// Sequential scale (one hue, light -> dark) for magnitudes such as success rates.
export const SEQUENTIAL: [number, string][] = [
  [0, "#f3f6fa"],
  [0.25, "#c6d6e8"],
  [0.5, "#86a7cb"],
  [0.75, "#3f6f9f"],
  [1, "#1f4e79"],
];

// Diverging scale (blue <-> red, neutral grey midpoint) ONLY where the
// midpoint means something: correlation 0, residual 0.
export const DIVERGING: [number, string][] = [
  [0, "#1f4e79"],
  [0.25, "#7c9cc0"],
  [0.5, "#efefef"],
  [0.75, "#d69585"],
  [1, "#a3392b"],
];

/** Base layout; pass overrides for titles, axes, margins... */
export function baseLayout(overrides: Partial<Layout> = {}): Partial<Layout> {
  const { xaxis, yaxis, ...rest } = overrides;
  return {
    font: { family: FONT, size: 13, color: INK },
    paper_bgcolor: "#ffffff",
    plot_bgcolor: "#ffffff",
    margin: { l: 56, r: 24, t: 48, b: 52 },
    showlegend: false, // direct labels instead of legends where possible
    hoverlabel: { bgcolor: "#ffffff", bordercolor: LINE, font: { family: FONT, size: 13, color: INK } },
    xaxis: {
      showgrid: false,
      zeroline: false,
      linecolor: LINE,
      ticks: "outside",
      tickcolor: LINE,
      title: { font: { size: 12, color: MUTED } },
      ...(xaxis ?? {}),
    },
    yaxis: {
      showgrid: true,
      gridcolor: GRID,
      zeroline: false,
      linecolor: LINE,
      title: { font: { size: 12, color: MUTED } },
      ...(yaxis ?? {}),
    },
    ...rest,
  };
}

/** Chart title stating the takeaway, left-aligned like the page text. */
export function chartTitle(text: string): Partial<Layout>["title"] {
  return { text, x: 0, xanchor: "left", font: { size: 14, color: INK, family: FONT } };
}

export const PLOT_CONFIG: Partial<Config> = {
  displaylogo: false,
  responsive: true,
  modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d", "toggleSpikelines"],
  toImageButtonOptions: { format: "png", scale: 2 },
};

// Dark theme: the same charts with their light colours swapped one for one
// (backgrounds, text, gridlines, the accent). Colour scales of heatmaps are
// left as they are: their light-to-dark meaning must not change.
const DARK_SWAP: Record<string, string> = {
  "#ffffff": "#171a20",
  [INK]: "#e6e8eb",
  [MUTED]: "#a2abb6",
  [GRID]: "#262b33",
  [LINE]: "#3a414b",
  "#8c959f": "#7d8692",
  [ACCENT]: "#7cb0e6",
  [GRAY]: "#7d8692",
  [LIGHT_GRAY]: "#4a525d",
  [CLASS_COLORS[0]]: "#5b9be0",
};

export function darken<T>(value: T, key = ""): T {
  if (key === "colorscale") return value;
  if (typeof value === "string") return (DARK_SWAP[value.toLowerCase()] ?? value) as T;
  if (Array.isArray(value)) return value.map((v) => darken(v)) as T;
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, darken(v, k)])) as T;
  }
  return value;
}

// Mention bands of a mark /20 (< 8, 8–10, 10–12, 12–14, 14–16, ≥ 16):
// diverging around the pass mark 10, red below and blue above, each band a
// step further from the midpoint. One set per theme (in the dark theme the
// steps near 10 recede into the background). Adjacent bands checked with the
// CVD validator; segments also carry their percentage as text.
export const BAND_COLORS = {
  light: ["#b03a2e", "#e0a090", "#c9d8ea", "#8aabcf", "#4675a6", "#1d4570"],
  dark: ["#e8806e", "#8c4238", "#2a3f5a", "#3f73ad", "#77a9e0", "#bcd9f7"],
};
/** Text colour readable on each band (dark text on the light steps). */
export const BAND_TEXT = {
  light: ["#ffffff", "#24292f", "#24292f", "#24292f", "#ffffff", "#ffffff"],
  dark: ["#171a20", "#e6e8eb", "#e6e8eb", "#e6e8eb", "#171a20", "#171a20"],
};
