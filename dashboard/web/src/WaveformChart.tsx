import { useEffect, useRef } from "react";
import uPlot from "uplot";
import { SourceId } from "./types";

interface WaveformChartProps {
  src: SourceId;
  label: string;
  unit: string;
  yRange: [number, number];
  digits: number;
  latestValue: number | undefined;
  showTimeAxis?: boolean;
  missTimes?: readonly number[];
  getData: () => [number[], (number | null)[]];
  registerUpdater: (src: SourceId, fn: () => void) => () => void;
}

const WINDOW_S = 10;
const AXIS_FONT = '14px Inter, -apple-system, "Segoe UI", sans-serif';

export function WaveformChart({
  src,
  label,
  unit,
  yRange,
  digits,
  latestValue,
  showTimeAxis = false,
  missTimes,
  getData,
  registerUpdater,
}: WaveformChartProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = mountRef.current;
    if (!el) return;

    const opts: uPlot.Options = {
      width: Math.max(200, el.clientWidth),
      height: Math.max(96, el.clientHeight),
      legend: { show: false },
      cursor: { show: false },
      select: { show: false, left: 0, top: 0, width: 0, height: 0 },
      padding: [8, 0, 8, 0],
      scales: {
        x: { time: false, auto: false },
        y: { auto: false, range: () => yRange },
      },
      axes: [
        { show: false },
        {
          stroke: "#8E8E93",
          size: 48,
          font: AXIS_FONT,
          grid: { show: false },
          ticks: { show: false },
          splits: () => [yRange[1]],
        },
      ],
      series: [
        {},
        {
          stroke: "#0A84FF",
          width: 1.5,
          spanGaps: false,
          points: { show: false },
        },
      ],
      hooks: missTimes && {
        draw: [(plot) => {
          const { left, top, width, height } = plot.bbox;
          const bottom = top + height;
          const { ctx } = plot;
          ctx.save();
          ctx.strokeStyle = "#FF453A";
          ctx.lineWidth = 1.5 * uPlot.pxRatio;
          ctx.beginPath();
          for (const t of missTimes) {
            const x = plot.valToPos(t, "x", true);
            if (x < left || x > left + width) continue;
            ctx.moveTo(x, bottom + 2 * uPlot.pxRatio);
            ctx.lineTo(x, bottom + 8 * uPlot.pxRatio);
          }
          ctx.stroke();
          ctx.restore();
        }],
      },
    };

    const plot = new uPlot(opts, getData(), el);

    const ro = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (!rect || rect.width <= 0 || rect.height <= 0) return;
      plot.setSize({ width: Math.floor(rect.width), height: Math.floor(rect.height) });
    });
    ro.observe(el);

    const unregister = registerUpdater(src, () => {
      const [xs, ys] = getData();
      if (xs.length === 0) return;
      const last = xs[xs.length - 1];
      plot.batch(() => {
        plot.setData([xs, ys], false);
        plot.setScale("x", { min: last - WINDOW_S, max: last });
      });
    });

    return () => {
      unregister();
      ro.disconnect();
      plot.destroy();
    };
  }, [getData, missTimes, registerUpdater, src, yRange]);

  return (
    <div className="chart">
      <div className="chart-head">
        <span className="caption">{label}</span>
        <span>{latestValue === undefined ? "—" : latestValue.toFixed(digits).replace("-", "−")} {unit}</span>
      </div>
      <div className="chart-mount" ref={mountRef} />
      {showTimeAxis && (
        <div className="chart-time-axis caption">
          <span>−10 s</span>
          <span>Now</span>
        </div>
      )}
    </div>
  );
}
