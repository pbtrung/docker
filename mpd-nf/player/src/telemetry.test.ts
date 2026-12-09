import { describe, expect, it } from "vitest";
import {
  sampleMetrics,
  fileFromRoute,
  fileRoute,
  formatPlaybackTime,
  trackForPage,
  type Metrics,
} from "./telemetry";

it("formats playback times as hours, minutes, and seconds", () => {
  expect(formatPlaybackTime(0)).toBe("00:00:00");
  expect(formatPlaybackTime(3723.9)).toBe("01:02:03");
  expect(formatPlaybackTime(null)).toBe("--:--:--");
});

const metrics: Metrics = {
  rss_bytes: 1024,
  sent_bytes: 1000,
  active_clients: 1,
  active_streams: 1,
  uptime_seconds: 10,
  completed_requests: 0,
  downloaded_bytes: 1600,
  encoded_bytes: 1000,
  peak_rss_bytes: 2048,
  cpu_seconds: 1,
  streams: [],
};

describe("telemetry samples", () => {
  it("derives the outgoing rate from elapsed time and bytes sent", () => {
    const first = sampleMetrics(null, metrics, 0);
    const second = sampleMetrics(
      first,
      { ...metrics, sent_bytes: 3000 },
      5_000,
    );
    expect(first.bytesPerSecond).toBeNull();
    expect(second.bytesPerSecond).toBe(400);
  });

  it("omits the rate after restarts or missed polls", () => {
    const first = sampleMetrics(null, metrics, 0);
    const restart = sampleMetrics(
      first,
      { ...metrics, uptime_seconds: 2, sent_bytes: 40 },
      5_000,
    );
    expect(restart.bytesPerSecond).toBeNull();
    expect(sampleMetrics(restart, metrics, 20_000).bytesPerSecond).toBeNull();
  });
});

describe("file routes", () => {
  it("preserves nested Modal paths and URL metacharacters", () => {
    const path = "日本語/Track #1? 100%.flac";
    expect(fileFromRoute(fileRoute(path))).toBe(path);
    expect(fileFromRoute("/")).toBeNull();
  });

  it("ignores playlist metadata on an unrelated file page", () => {
    const track = {
      path: "song.flac",
      container: { tags: {} },
      audio: {
        codec: "flac",
        channels: 2,
        sample_rate_hz: 48000,
        tags: {},
      },
    };
    const metadata = { streams: [{ mode: "playlist" as const, track }] };
    expect(trackForPage(metadata, null)).toEqual(track);
    expect(trackForPage(metadata, "song.flac")).toBeUndefined();
  });
});
