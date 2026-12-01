export type SourceId = "qnx" | "linux";

export type FaultCommand = "cpu_hog" | "kill_ai" | "mem_pressure" | "clear";

export type StreamMode = "live" | "replay";

export interface TelemetryPacket {
  src: SourceId;
  mode?: StreamMode;
  t: number;
  p_aw: number[];
  flow: number[];
  vol: number[];
  phase: number[];
  lateness_us_p99: number;
  deadline_misses: number;
  deadline_miss_times_s?: number[];
  ai: {
    label: string;
    conf: number;
    inference_us: number;
    status?: string;
  };
  events: string[];
}

export interface Sample {
  pAw: number;
  flow: number;
  vol: number;
}

export interface ColumnSummary {
  latenessUsP99: number;
  deadlineMisses: number;
  aiLabel: string;
  aiConf: number;
  aiInferenceUs: number;
  aiStatus: string;
  latest: Sample;
}

export interface RollingBuffers {
  t: number[];
  pAw: (number | null)[];
  flow: (number | null)[];
  vol: (number | null)[];
  missTimes: number[];
  lastPacketT: number | null;
}
