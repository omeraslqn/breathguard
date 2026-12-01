import { useCallback, useEffect, useRef, useState } from "react";
import { MonitorColumn } from "./MonitorColumn";
import {
  ColumnSummary,
  FaultCommand,
  RollingBuffers,
  Sample,
  SourceId,
  StreamMode,
  TelemetryPacket,
} from "./types";

const MAX_POINTS = 1000; // 10 s at 100 Hz display decimation
const DECIMATE = 10;
const STALE_MS = 1500;
const SUMMARY_INTERVAL_MS = 100;
const RESTART_JUMP_S = 1.0;
const GAP_THRESHOLD_S = 0.035;
const WS_URL = import.meta.env.VITE_BRIDGE_WS || "ws://127.0.0.1:8765";

const FAULTS = [
  { cmd: "cpu_hog", label: "CPU hog" },
  { cmd: "mem_pressure", label: "Memory pressure" },
  { cmd: "kill_ai", label: "Kill AI" },
] as const;

function makeBuffers(): RollingBuffers {
  return { t: [], pAw: [], flow: [], vol: [], missTimes: [], lastPacketT: null };
}

function appendPacket(buf: RollingBuffers, pkt: TelemetryPacket): Sample | null {
  const n = Math.min(pkt.p_aw.length, pkt.flow.length, pkt.vol.length);
  if (n === 0 || !Number.isFinite(pkt.t)) return null;

  if (buf.lastPacketT !== null && pkt.t <= buf.lastPacketT) {
    if (buf.lastPacketT - pkt.t > RESTART_JUMP_S) {
      // Explicit source restart: clear old timeline so axes stay monotonic.
      buf.t.length = 0;
      buf.pAw.length = 0;
      buf.flow.length = 0;
      buf.vol.length = 0;
      buf.missTimes.length = 0;
    } else {
      // Discard duplicate or slightly out-of-order batch.
      return null;
    }
  } else if (buf.lastPacketT !== null && pkt.t - buf.lastPacketT > GAP_THRESHOLD_S) {
    buf.t.push(buf.lastPacketT + 0.01);
    buf.pAw.push(null);
    buf.flow.push(null);
    buf.vol.push(null);
  }

  buf.lastPacketT = pkt.t;

  // pkt.t is the timestamp of the final sample in this 1 kHz batch.
  for (let i = (n - 1) % DECIMATE; i < n; i += DECIMATE) {
    const sampleT = pkt.t - (n - 1 - i) * 0.001;
    if (buf.t.length > 0 && sampleT <= buf.t[buf.t.length - 1]) {
      continue;
    }
    buf.t.push(sampleT);
    buf.pAw.push(pkt.p_aw[i]);
    buf.flow.push(pkt.flow[i]);
    buf.vol.push(pkt.vol[i]);
  }

  const cutoff = pkt.t - 10.5;
  while (buf.t.length > MAX_POINTS || (buf.t.length > 0 && buf.t[0] < cutoff)) {
    buf.t.shift();
    buf.pAw.shift();
    buf.flow.shift();
    buf.vol.shift();
  }
  if (pkt.deadline_miss_times_s) buf.missTimes.push(...pkt.deadline_miss_times_s);
  const firstRetainedMiss = buf.missTimes.findIndex((t) => t >= cutoff);
  if (firstRetainedMiss === -1) buf.missTimes.length = 0;
  else if (firstRetainedMiss > 0) buf.missTimes.splice(0, firstRetainedMiss);

  return { pAw: pkt.p_aw[n - 1], flow: pkt.flow[n - 1], vol: pkt.vol[n - 1] };
}

export function App() {
  const [connected, setConnected] = useState(false);
  const [mode, setMode] = useState<StreamMode | null>(null);
  const [activeFaults, setActiveFaults] = useState<Partial<Record<FaultCommand, boolean>>>({});
  const [staleSources, setStaleSources] = useState<Record<SourceId, boolean>>({ qnx: true, linux: true });
  // null until the first packet: never show numbers that were not measured.
  const [summaries, setSummaries] = useState<Record<SourceId, ColumnSummary | null>>({
    qnx: null,
    linux: null,
  });

  const buffersRef = useRef<Record<SourceId, RollingBuffers>>({
    qnx: makeBuffers(),
    linux: makeBuffers(),
  });
  const updatersRef = useRef<Record<SourceId, Set<() => void>>>({
    qnx: new Set(),
    linux: new Set(),
  });
  const dirtyRef = useRef<Record<SourceId, boolean>>({ qnx: false, linux: false });
  const lastSeenRef = useRef<Record<SourceId, number>>({ qnx: 0, linux: 0 });
  const pendingSummariesRef = useRef<Record<SourceId, ColumnSummary | null>>({ qnx: null, linux: null });
  const lastSummaryFlushRef = useRef<Record<SourceId, number>>({ qnx: 0, linux: 0 });
  const wsRef = useRef<WebSocket | null>(null);

  const registerUpdater = useCallback((src: SourceId, fn: () => void) => {
    updatersRef.current[src].add(fn);
    return () => {
      updatersRef.current[src].delete(fn);
    };
  }, []);

  useEffect(() => {
    let rafId = 0;
    const renderLoop = () => {
      for (const src of ["qnx", "linux"] as const) {
        if (dirtyRef.current[src]) {
          dirtyRef.current[src] = false;
          updatersRef.current[src].forEach((fn) => fn());
        }
      }
      rafId = requestAnimationFrame(renderLoop);
    };
    rafId = requestAnimationFrame(renderLoop);
    return () => cancelAnimationFrame(rafId);
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => {
      const now = performance.now();
      setStaleSources((prev) => {
        const qnxStale = !connected || now - lastSeenRef.current.qnx > STALE_MS;
        const linuxStale = !connected || now - lastSeenRef.current.linux > STALE_MS;
        if (prev.qnx === qnxStale && prev.linux === linuxStale) return prev;
        return { qnx: qnxStale, linux: linuxStale };
      });
    }, 400);
    return () => window.clearInterval(id);
  }, [connected]);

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
        if (
          (pkt.src !== "qnx" && pkt.src !== "linux") ||
          !Array.isArray(pkt.p_aw) ||
          !Array.isArray(pkt.flow) ||
          !Array.isArray(pkt.vol) ||
          !pkt.ai
        ) {
          return;
        }

        const latest = appendPacket(buffersRef.current[pkt.src], pkt);
        if (!latest) return;

        const now = performance.now();
        lastSeenRef.current[pkt.src] = now;
        dirtyRef.current[pkt.src] = true;
        if (pkt.mode === "replay" || pkt.mode === "live") {
          setMode((prev) => (prev === pkt.mode ? prev : pkt.mode!));
        }

        const nextSummary: ColumnSummary = {
          latenessUsP99: pkt.lateness_us_p99,
          deadlineMisses: pkt.deadline_misses,
          aiLabel: pkt.ai.label,
          aiConf: pkt.ai.conf,
          aiInferenceUs: pkt.ai.inference_us,
          aiStatus: pkt.ai.status || "online",
          latest,
        };
        const prev = pendingSummariesRef.current[pkt.src];
        pendingSummariesRef.current[pkt.src] = nextSummary;

        const alertTransition = !prev || (prev.deadlineMisses === 0) !== (nextSummary.deadlineMisses === 0);
        const urgent =
          alertTransition ||
          prev.aiLabel !== nextSummary.aiLabel ||
          prev.aiStatus !== nextSummary.aiStatus;
        if (urgent || now - lastSummaryFlushRef.current[pkt.src] >= SUMMARY_INTERVAL_MS) {
          lastSummaryFlushRef.current[pkt.src] = now;
          setSummaries((cur) => ({ ...cur, [pkt.src]: nextSummary }));
        }
        setStaleSources((cur) => (cur[pkt.src] ? { ...cur, [pkt.src]: false } : cur));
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
    if (cmd === "clear") {
      setActiveFaults({});
    } else if (cmd !== "kill_ai") {
      setActiveFaults((prev) => ({ ...prev, [cmd]: true }));
    }
  };

  const modeLabel = mode === "replay" ? "Replay · simulated timing and AI" : "Simulated patient · 10 s window";
  const aiFaultActive = summaries.linux?.aiStatus === "offline" || summaries.qnx?.aiStatus === "restarting";

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>BreathGuard</h1>
          <span>Every breath on time, even when the AI fails.</span>
          <span className="caption">{modeLabel}</span>
        </div>

        <div className="controls">
          {!connected && <span className="caption">Reconnecting…</span>}
          <div className="fault-actions">
            {FAULTS.map(({ cmd, label }) => (
              <button
                key={cmd}
                type="button"
                className="fault-btn"
                aria-pressed={connected && (cmd === "kill_ai" ? aiFaultActive : Boolean(activeFaults[cmd]))}
                disabled={!connected}
                onClick={() => sendFault(cmd)}
              >
                {label}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="fault-btn reset"
            disabled={!connected}
            onClick={() => sendFault("clear")}
          >
            Reset faults
          </button>
        </div>
      </header>

      <main className="columns">
        <MonitorColumn
          src="qnx"
          title="QNX 8.0"
          replay={mode === "replay"}
          stale={staleSources.qnx}
          summary={summaries.qnx}
          buffers={buffersRef.current.qnx}
          registerUpdater={registerUpdater}
        />
        <MonitorColumn
          src="linux"
          title="Stock Linux"
          replay={mode === "replay"}
          stale={staleSources.linux}
          summary={summaries.linux}
          buffers={buffersRef.current.linux}
          registerUpdater={registerUpdater}
        />
      </main>
    </div>
  );
}
