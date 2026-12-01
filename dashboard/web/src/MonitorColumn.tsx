import { useCallback } from "react";
import { ColumnSummary, RollingBuffers, SourceId } from "./types";
import { WaveformChart } from "./WaveformChart";

interface MonitorColumnProps {
  src: SourceId;
  title: string;
  stale: boolean;
  summary: ColumnSummary | null;
  buffers: RollingBuffers;
  registerUpdater: (src: SourceId, fn: () => void) => () => void;
}

const PRESSURE_RANGE: [number, number] = [0, 28];
const FLOW_RANGE: [number, number] = [-1.5, 1.5];
const VOLUME_RANGE: [number, number] = [0, 0.8];

function AiStatus({ summary }: { summary: ColumnSummary | null }) {
  if (!summary) return <div className="caption">AI —</div>;
  if (summary.aiStatus === "restarting") return <div className="caption alert">AI restarting</div>;
  if (summary.aiStatus === "offline") return <div className="caption alert">AI stopped</div>;
  return (
    <div className="caption">
      AI · {summary.aiLabel.replaceAll("_", " ")} · {Math.round(summary.aiConf * 100)}% ·{" "}
      {summary.aiInferenceUs.toLocaleString("en-US")} µs
    </div>
  );
}

export function MonitorColumn({ src, title, stale, summary, buffers, registerUpdater }: MonitorColumnProps) {
  const hasMisses = (summary?.deadlineMisses ?? 0) > 0;

  const getPressure = useCallback(
    (): [number[], (number | null)[]] => [buffers.t, buffers.pAw],
    [buffers],
  );
  const getFlow = useCallback(
    (): [number[], (number | null)[]] => [buffers.t, buffers.flow],
    [buffers],
  );
  const getVol = useCallback(
    (): [number[], (number | null)[]] => [buffers.t, buffers.vol],
    [buffers],
  );

  return (
    <section className="column" data-src={src}>
      <div className="col-header">
        <div className="col-title-group">
          <div className="col-title-row">
            <h2>{title}</h2>
            {stale && summary && <span className="caption">stale</span>}
          </div>
          <div className={`col-body ${stale ? "stale" : ""}`}>
            <div className="caption">
              p99 lateness {summary ? summary.latenessUsP99.toLocaleString("en-US") : "—"} µs
            </div>
            <AiStatus summary={summary} />
          </div>
        </div>

        <div className={`misses ${hasMisses ? "alert" : ""} ${stale ? "stale" : ""}`}>
          <div className="miss-value">
            {summary ? summary.deadlineMisses.toLocaleString("en-US") : "—"}
          </div>
          <div>deadline misses</div>
        </div>
      </div>

      <div className={`col-body ${stale ? "stale" : ""}`}>
        <WaveformChart
          src={src}
          label="Airway pressure"
          unit="cmH₂O"
          digits={1}
          yRange={PRESSURE_RANGE}
          latestValue={summary?.latest.pAw}
          getData={getPressure}
          registerUpdater={registerUpdater}
        />
        <WaveformChart
          src={src}
          label="Flow"
          unit="L/s"
          digits={2}
          yRange={FLOW_RANGE}
          latestValue={summary?.latest.flow}
          getData={getFlow}
          registerUpdater={registerUpdater}
        />
        <WaveformChart
          src={src}
          label="Volume"
          unit="L"
          digits={2}
          yRange={VOLUME_RANGE}
          latestValue={summary?.latest.vol}
          showTimeAxis
          getData={getVol}
          registerUpdater={registerUpdater}
        />
      </div>
    </section>
  );
}
