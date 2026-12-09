export type Track = {
  path: string;
  container: { tags: Record<string, string>; duration_seconds?: number | null };
  audio: {
    codec: string;
    channels: number;
    sample_rate_hz: number;
    tags: Record<string, string>;
    duration_seconds?: number | null;
  };
};

export type Metadata = {
  streams: { mode: "playlist" | "file"; track: Track | null }[];
};

export type Metrics = {
  rss_bytes: number;
  sent_bytes: number;
  active_clients: number;
  active_streams: number;
  uptime_seconds: number;
  completed_requests: number;
  downloaded_bytes: number;
  encoded_bytes: number;
  peak_rss_bytes: number;
  cpu_seconds: number;
  streams: {
    encoded_bytes_per_second: number;
    first_byte_ms: number | null;
    pending_pages: number;
    shared_buffer_pages: number;
    shared_buffer_bytes: number;
  }[];
};

export type Sample = {
  at: number;
  metrics: Metrics;
  bytesPerSecond: number | null;
};

export const POLL_MS = 5_000;

export function formatPlaybackTime(seconds: number | null) {
  if (seconds === null || !Number.isFinite(seconds)) return "--:--:--";
  const whole = Math.max(0, Math.floor(seconds));
  return [Math.floor(whole / 3600), Math.floor((whole % 3600) / 60), whole % 60]
    .map((part) => String(part).padStart(2, "0"))
    .join(":");
}

export function sampleMetrics(
  previous: Sample | null,
  metrics: Metrics,
  at: number,
): Sample {
  const elapsed = previous ? (at - previous.at) / 1000 : 0;
  const bytesPerSecond =
    previous &&
    elapsed > 0 &&
    elapsed <= (2 * POLL_MS) / 1000 &&
    metrics.uptime_seconds >= previous.metrics.uptime_seconds &&
    metrics.sent_bytes >= previous.metrics.sent_bytes
      ? (metrics.sent_bytes - previous.metrics.sent_bytes) / elapsed
      : null;
  return { at, metrics, bytesPerSecond };
}

export function trackForPage(metadata: Metadata | null, path: string | null) {
  return metadata?.streams.find(({ mode, track }) =>
    path === null
      ? mode === "playlist"
      : mode === "file" && track?.path === path,
  )?.track;
}

export function fileRoute(path: string) {
  return "/path=" + path.split("/").map(encodeURIComponent).join("/");
}

export function fileFromRoute(pathname: string) {
  return pathname.startsWith("/path=")
    ? decodeURIComponent(pathname.slice(6))
    : null;
}
