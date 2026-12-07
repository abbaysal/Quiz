"use client";
// Plotly wrapper. Plotly needs the browser (window), so it is loaded only on
// the client; react-plotly's factory lets us use the smaller "dist-min" build.
import dynamic from "next/dynamic";
import type { PlotParams } from "react-plotly.js";
import { PLOT_CONFIG } from "./theme";

const PlotlyComponent = dynamic(
  async () => {
    const Plotly = (await import("plotly.js-dist-min")).default;
    const createPlotlyComponent = (await import("react-plotly.js/factory")).default;
    return createPlotlyComponent(Plotly);
  },
  { ssr: false, loading: () => <div className="text-sm text-muted py-8">Chargement du graphique…</div> },
);

export default function Plot({ height = 340, ...props }: Omit<PlotParams, "config"> & { height?: number }) {
  return (
    <PlotlyComponent
      {...props}
      layout={{ ...(props.layout as object), height }}
      config={PLOT_CONFIG}
      useResizeHandler
      style={{ width: "100%", height }}
    />
  );
}
