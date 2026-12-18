import { useEffect, useRef, useState } from "react";
import {
  AreaSeries, ColorType, CrosshairMode, LineSeries, LineStyle, PriceScaleMode, createChart,
  type IChartApi, type ISeriesApi, type MouseEventParams, type Time, type UTCTimestamp,
} from "lightweight-charts";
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
  format?: (v: number) => string;
  log?: boolean;
  emptyText?: string;
  showLegend?: boolean;
};

function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
}

function clean(points: [string, number | null][]) {
  const seen = new Map<number, number>();
  for (const [t, v] of points) if (v !== null && Number.isFinite(v)) seen.set(toTime(t), v);
  return [...seen.entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({ time: time as UTCTimestamp, value }));
}

export function TimeChart({ lines, height = 260, format = (v) => v.toFixed(2), log = false, emptyText, showLegend = true }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; time: string; rows: { name: string; color: string; value: string }[] } | null>(null);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const hasData = lines.some((l) => l.points.some(([, v]) => v !== null));

  useEffect(() => {
    const obs = new MutationObserver(() => setTheme(document.documentElement.dataset.theme));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    if (!ref.current || !hasData) return;
    const el = ref.current;
    const chart = createChart(el, {
      height,
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: css("--text-secondary"), fontFamily: css("--font"), attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: css("--grid") } },
      rightPriceScale: { borderColor: css("--axis"), mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal },
      timeScale: { borderColor: css("--axis"), timeVisible: false },
      crosshair: { mode: CrosshairMode.Magnet, vertLine: { color: css("--axis"), labelVisible: false }, horzLine: { color: css("--axis") } },
      localization: { priceFormatter: format },
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: false, pinch: true },
    });
    chartRef.current = chart;
    const series: { s: ISeriesApi<"Line" | "Area">; line: Line }[] = [];
    for (const line of lines) {
      const color = css(line.color);
      const data = clean(line.points);
      const s = line.area
        ? chart.addSeries(AreaSeries, { lineColor: color, topColor: color + "10", bottomColor: color + "55", lineWidth: 2, invertFilledArea: true, priceLineVisible: false, lastValueVisible: false })
        : chart.addSeries(LineSeries, {
            color, lineWidth: 2, lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid, priceLineVisible: false,
            lastValueVisible: lines.length <= 4, pointMarkersVisible: line.markers || data.length < 3, pointMarkersRadius: 4,
          });
      s.setData(data);
      series.push({ s, line });
    }
    chart.timeScale().fitContent();
    const onMove = (p: MouseEventParams<Time>) => {
      if (!p.point || p.time === undefined || p.point.x < 0) {
        setTip(null);
        return;
      }
      const rows = series.flatMap(({ s, line }) => {
        const d = p.seriesData.get(s) as { value?: number } | undefined;
        return d && d.value !== undefined ? [{ name: line.name, color: css(line.color), value: format(d.value) }] : [];
      });
      if (!rows.length) return setTip(null);
      const time = new Date((p.time as number) * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
      const x = Math.min(p.point.x + 14, el.clientWidth - 170);
      setTip({ x: Math.max(0, x), y: 8, time, rows });
    };
    chart.subscribeCrosshairMove(onMove);
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
      chartRef.current = null;
    };
  }, [JSON.stringify(lines), height, log, theme, hasData]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!hasData) return <div className="empty">{emptyText ?? "No data yet."}</div>;
  return (
    <div>
      {showLegend && lines.length > 1 && (
        <div className="legend" aria-hidden="true">
          {lines.map((l) => (
            <span key={l.name}>
              <i style={{ background: `var(${l.color})`, opacity: l.dashed ? 0.7 : 1 }} />
              {l.name}
            </span>
          ))}
        </div>
      )}
      <div className="chart" ref={ref} style={{ height }} role="img" aria-label={`Chart of ${lines.map((l) => l.name).join(", ")}`}>
        {tip && (
          <div className="tooltip" style={{ left: tip.x, top: tip.y }}>
            <div className="faint">{tip.time}</div>
            {tip.rows.map((r) => (
              <div className="t-row" key={r.name}>
                <span><i style={{ display: "inline-block", width: 8, height: 8, borderRadius: 4, background: r.color, marginRight: 6 }} />{r.name}</span>
                <b>{r.value}</b>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
