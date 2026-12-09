export type Track = {
  path: string;
  container: { tags: Record<string, string> };
  audio: {
    codec: string;
    channels: number;
    sample_rate_hz: number;
    tags: Record<string, string>;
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
};

export type Sample = {
  at: number;
  metrics: Metrics;
  bytesPerSecond: number | null;
};

export const POLL_MS = 5_000;
export const HISTORY_MS = 5 * 60_000;

export function addSample(
  history: Sample[],
  metrics: Metrics,
  at: number,
): Sample[] {
  const previous = history.at(-1);
  const elapsed = previous ? (at - previous.at) / 1000 : 0;
  const bytesPerSecond =
    previous &&
    elapsed > 0 &&
    elapsed <= (2 * POLL_MS) / 1000 &&
    metrics.uptime_seconds >= previous.metrics.uptime_seconds &&
    metrics.sent_bytes >= previous.metrics.sent_bytes
      ? (metrics.sent_bytes - previous.metrics.sent_bytes) / elapsed
      : null;
  return [
    ...history.filter((sample) => sample.at > at - HISTORY_MS),
    { at, metrics, bytesPerSecond },
  ];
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
