import { describe, expect, it } from "vitest";
import {
  addSample,
  fileFromRoute,
  fileRoute,
  trackForPage,
  type Metrics,
} from "./telemetry";

const metrics: Metrics = {
  rss_bytes: 1024,
  sent_bytes: 1000,
  active_clients: 1,
  active_streams: 1,
  uptime_seconds: 10,
};

describe("telemetry history", () => {
  it("derives the outgoing rate from elapsed time and bytes sent", () => {
    const first = addSample([], metrics, 0);
    const second = addSample(first, { ...metrics, sent_bytes: 3000 }, 5_000);
    expect(first[0].bytesPerSecond).toBeNull();
    expect(second[1].bytesPerSecond).toBe(400);
  });

  it("leaves gaps after restarts or missed polls and drops old samples", () => {
    const first = addSample([], metrics, 0);
    const restart = addSample(
      first,
      { ...metrics, uptime_seconds: 2, sent_bytes: 40 },
      5_000,
    );
    expect(restart.at(-1)?.bytesPerSecond).toBeNull();
    const later = addSample(restart, metrics, 300_000);
    expect(later.at(-1)?.bytesPerSecond).toBeNull();
    expect(later.map(({ at }) => at)).toEqual([5_000, 300_000]);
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
