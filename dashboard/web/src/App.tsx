import { useCallback, useEffect, useRef, useState } from "react";
import { MonitorColumn } from "./MonitorColumn";
import { ColumnSummary, FaultCommand, RollingBuffers, Sample, SourceId, TelemetryPacket } from "./types";

const MAX_POINTS = 1000; // 10 s at 100 Hz display decimation (every 10th 1 kHz sample)
const DECIMATE = 10;
const WS_URL = import.meta.env.VITE_BRIDGE_WS || "ws://127.0.0.1:8765";
const FAULTS: { cmd: FaultCommand; label: string }[] = [
  { cmd: "cpu_hog", label: "CPU hog" },
  { cmd: "kill_ai", label: "Kill AI" },
  { cmd: "mem_pressure", label: "Memory pressure" },
];

function makeBuffers(): RollingBuffers {
  return { t: [], pAw: [], flow: [], vol: [], sampleIndex: 0 };
}

function appendPacket(buf: RollingBuffers, pkt: TelemetryPacket): Sample | null {
  const n = Math.min(pkt.p_aw.length, pkt.flow.length, pkt.vol.length);
  for (let i = 0; i < n; i += 1) {
    if (buf.sampleIndex % DECIMATE === 0) {
      buf.t.push(buf.sampleIndex / 1000);
      buf.pAw.push(pkt.p_aw[i]);
      buf.flow.push(pkt.flow[i]);
      buf.vol.push(pkt.vol[i]);
    }
    buf.sampleIndex += 1;
  }
  if (buf.t.length > MAX_POINTS) {
    const excess = buf.t.length - MAX_POINTS;
    buf.t.splice(0, excess);
    buf.pAw.splice(0, excess);
    buf.flow.splice(0, excess);
    buf.vol.splice(0, excess);
  }
  return n > 0 ? { pAw: pkt.p_aw[n - 1], flow: pkt.flow[n - 1], vol: pkt.vol[n - 1] } : null;
}

export function App() {
  const [connected, setConnected] = useState(false);
  const [activeFaults, setActiveFaults] = useState<Partial<Record<FaultCommand, boolean>>>({});
  // null until the first packet: never show numbers that were not measured.
  const [summaries, setSummaries] = useState<Record<SourceId, ColumnSummary | null>>({
    qnx: null,
    linux: null,
  });

  const buffersRef = useRef<Record<SourceId, RollingBuffers>>({
    qnx: makeBuffers(),
    linux: makeBuffers(),
  });
  const updatersRef = useRef<Set<() => void>>(new Set());
  const dirtyRef = useRef(false);
  const wsRef = useRef<WebSocket | null>(null);

  const registerUpdater = useCallback((fn: () => void) => {
    updatersRef.current.add(fn);
    return () => {
      updatersRef.current.delete(fn);
    };
  }, []);

  useEffect(() => {
    let rafId = 0;
    const renderLoop = () => {
      if (dirtyRef.current) {
        dirtyRef.current = false;
        updatersRef.current.forEach((fn) => fn());
      }
      rafId = requestAnimationFrame(renderLoop);
    };
    rafId = requestAnimationFrame(renderLoop);
    return () => cancelAnimationFrame(rafId);
  }, []);

  useEffect(() => {
    let disposed = false;
    let retryTimer = 0;

    const connect = () => {
      if (disposed) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        setActiveFaults({});
        if (!disposed) retryTimer = window.setTimeout(connect, 1000);
      };
      ws.onmessage = (ev) => {
        let pkt: TelemetryPacket;
        try {
          pkt = JSON.parse(ev.data) as TelemetryPacket;
        } catch {
          return;
        }
        if (pkt.src !== "qnx" && pkt.src !== "linux") return;
        const latest = appendPacket(buffersRef.current[pkt.src], pkt);
        dirtyRef.current = true;

        setSummaries((prev) => ({
          ...prev,
          [pkt.src]: {
            latenessUsP99: pkt.lateness_us_p99,
            deadlineMisses: pkt.deadline_misses,
            aiLabel: pkt.ai.label,
            aiConf: pkt.ai.conf,
            aiInferenceUs: pkt.ai.inference_us,
            aiStatus: pkt.ai.status || "online",
            latest: latest ?? prev[pkt.src]?.latest ?? { pAw: 0, flow: 0, vol: 0 },
          },
        }));
      };
    };

    connect();
    return () => {
      disposed = true;
      window.clearTimeout(retryTimer);
      wsRef.current?.close();
    };
  }, []);

  const sendFault = (cmd: FaultCommand) => {
    if (wsRef.current?.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(JSON.stringify({ cmd }));
    setActiveFaults((prev) => (cmd === "clear" ? {} : { ...prev, [cmd]: true }));
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>BreathGuard</h1>
          <span>Every breath on time, even when the AI fails.</span>
          <span className="caption">Simulated patient · 10 s window</span>
        </div>

        <div className="controls">
          {!connected && <span className="caption">Reconnecting…</span>}
          {FAULTS.map(({ cmd, label }) => (
            <button
              key={cmd}
              type="button"
              className="fault-btn"
              aria-pressed={Boolean(activeFaults[cmd])}
              disabled={!connected}
              onClick={() => sendFault(cmd)}
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            className="fault-btn reset"
            disabled={!connected}
            onClick={() => sendFault("clear")}
          >
            Reset
          </button>
        </div>
      </header>

      <main className={`columns ${connected ? "" : "stale"}`}>
        <MonitorColumn
          src="qnx"
          title="QNX 8.0"
          summary={summaries.qnx}
          buffers={buffersRef.current.qnx}
          registerUpdater={registerUpdater}
        />
        <MonitorColumn
          src="linux"
          title="Stock Linux"
          summary={summaries.linux}
          buffers={buffersRef.current.linux}
          registerUpdater={registerUpdater}
        />
      </main>
    </div>
  );
}
