import { useEffect, useRef, useState } from "react";
import {
  AreaSeries, ColorType, CrosshairMode, LineSeries, LineStyle, PriceScaleMode, createChart,
  type IChartApi, type ISeriesApi, type MouseEventParams, type Time, type UTCTimestamp,
} from "lightweight-charts";
import { Empty } from "./ui";
import { toTime } from "../lib/format";

export type Line = {
  name: string;
  points: [string, number | null][];
  color: string; // CSS variable name, e.g. "--series-1"
  dashed?: boolean;
  area?: boolean; // filled area under the line (used for drawdowns)
  markers?: boolean; // draw points (for sparse data)
};

type Props = {
  lines: Line[];
  height?: number;
  fill?: boolean; // take the parent's height (full-screen mode)
  format?: (v: number) => string;
  log?: boolean;
  emptyText?: string;
  showLegend?: boolean;
  baseline?: { value: number; label?: string };
  ariaLabel?: string;
};

export function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
}

function clean(points: [string, number | null][]) {
  const seen = new Map<number, number>();
  for (const [t, v] of points) if (v !== null && Number.isFinite(v)) seen.set(toTime(t), v);
  return [...seen.entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({ time: time as UTCTimestamp, value }));
}

function useTheme() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  useEffect(() => {
    const obs = new MutationObserver(() => setTheme(document.documentElement.dataset.theme));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);
  return theme;
}

/** Time-series chart (TradingView Lightweight Charts) with a crosshair tooltip listing every series. */
export function TimeChart({ lines, height = 260, fill, format = (v) => v.toFixed(2), log = false, emptyText, showLegend = true, baseline, ariaLabel }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; time: string; rows: { name: string; color: string; value: string }[] } | null>(null);
  const theme = useTheme();
  const hasData = lines.some((l) => l.points.some(([, v]) => v !== null));

  useEffect(() => {
    if (!ref.current || !hasData) return;
    const el = ref.current;
    const all = lines.flatMap((l) => clean(l.points).map((p) => p.time as number));
    const span = all.length ? Math.max(...all) - Math.min(...all) : 0;
    const intraday = span < 3 * 86400;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: css("--text-muted"), fontFamily: css("--font"), fontSize: 11, attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: css("--grid") } },
      rightPriceScale: { borderVisible: false, mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal, scaleMargins: { top: 0.12, bottom: 0.08 } },
      timeScale: { borderColor: css("--axis"), timeVisible: intraday, secondsVisible: false, fixLeftEdge: true, fixRightEdge: true },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: { color: css("--axis"), labelBackgroundColor: css("--surface-3"), style: LineStyle.Dashed },
        horzLine: { color: css("--axis"), labelBackgroundColor: css("--surface-3"), style: LineStyle.Dashed },
      },
      localization: { priceFormatter: format },
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: false, pinch: true, axisPressedMouseMove: false },
    });
    chartRef.current = chart;
    const series: { s: ISeriesApi<"Line" | "Area">; line: Line }[] = [];
    for (const line of lines) {
      const color = css(line.color);
      const data = clean(line.points);
      if (!data.length) continue;
      const s = line.area
        ? chart.addSeries(AreaSeries, { lineColor: color, topColor: color + "08", bottomColor: color + "50", lineWidth: 2, invertFilledArea: true, priceLineVisible: false, lastValueVisible: false })
        : chart.addSeries(LineSeries, {
            color, lineWidth: 2, lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid, priceLineVisible: false,
            lastValueVisible: lines.length <= 4, pointMarkersVisible: line.markers || data.length < 3, pointMarkersRadius: 3.5,
            crosshairMarkerRadius: 4, crosshairMarkerBorderColor: css("--surface-1"), crosshairMarkerBorderWidth: 2,
          });
      s.setData(data);
      series.push({ s, line });
    }
    if (baseline && series[0]) {
      series[0].s.createPriceLine({ price: baseline.value, color: css("--axis"), lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: baseline.label ?? "" });
    }
    chart.timeScale().fitContent();
    const onMove = (p: MouseEventParams<Time>) => {
      if (!p.point || p.time === undefined || p.point.x < 0) return setTip(null);
      const rows = series.flatMap(({ s, line }) => {
        const d = p.seriesData.get(s) as { value?: number } | undefined;
        return d && d.value !== undefined ? [{ name: line.name, color: css(line.color), value: format(d.value) }] : [];
      });
      if (!rows.length) return setTip(null);
      const t = new Date((p.time as number) * 1000);
      const time = intraday
        ? t.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })
        : t.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
      const w = 190;
      const x = p.point.x + 16 + w > el.clientWidth ? p.point.x - w - 12 : p.point.x + 16;
      setTip({ x: Math.max(0, x), y: 8, time, rows });
    };
    chart.subscribeCrosshairMove(onMove);
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
      chartRef.current = null;
    };
  }, [JSON.stringify(lines), log, theme, hasData, baseline?.value]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!hasData) return <Empty>{emptyText ?? "No data yet."}</Empty>;
  const visible = lines.filter((l) => l.points.some(([, v]) => v !== null));
  return (
    <div style={fill ? { display: "flex", flexDirection: "column", height: "100%", gap: 8 } : undefined}>
      {showLegend && visible.length > 1 && (
        <div className="legend" style={{ marginBottom: 8 }}>
          {visible.map((l) => (
            <span key={l.name}>
              <i style={l.dashed ? { background: `repeating-linear-gradient(90deg, var(${l.color}) 0 4px, transparent 4px 7px)` } : { background: `var(${l.color})` }} />
              {l.name}
            </span>
          ))}
        </div>
      )}
      <div className="chart" ref={ref} style={fill ? { flex: 1, minHeight: 200 } : { height }} role="img"
        aria-label={ariaLabel ?? `Chart of ${visible.map((l) => l.name).join(", ")}`}>
        {tip && (
          <div className="tooltip" style={{ left: tip.x, top: tip.y }}>
            <div className="t-head">{tip.time}</div>
            {tip.rows.map((r) => (
              <div className="t-row" key={r.name}>
                <span><i style={{ background: r.color }} />{r.name}</span>
                <b>{r.value}</b>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
