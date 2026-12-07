"use client";
// Plotly wrapper. Plotly needs the browser (window), so it is loaded only on
// the client; react-plotly's factory lets us use the smaller "dist-min" build.
import dynamic from "next/dynamic";
import type { PlotParams } from "react-plotly.js";
import { useMemo } from "react";
import { useTheme } from "@/lib/theme";
import { PLOT_CONFIG, darken } from "./theme";

const PlotlyComponent = dynamic(
  async () => {
    const Plotly = (await import("plotly.js-dist-min")).default;
    const createPlotlyComponent = (await import("react-plotly.js/factory")).default;
    return createPlotlyComponent(Plotly);
  },
  { ssr: false, loading: () => <div className="text-sm text-muted py-8">Chargement du graphique…</div> },
);

export default function Plot({ height = 340, ...props }: Omit<PlotParams, "config"> & { height?: number }) {
  const dark = useTheme() === "dark";
  const data = useMemo(() => (dark ? darken(props.data) : props.data), [dark, props.data]);
  const layout = useMemo(() => {
    const l = { ...(props.layout as object), height };
    return dark ? darken(l) : l;
  }, [dark, props.layout, height]);
  return (
    <PlotlyComponent
      {...props}
      data={data}
      layout={layout}
      config={PLOT_CONFIG}
      useResizeHandler
      style={{ width: "100%", height }}
    />
  );
}
