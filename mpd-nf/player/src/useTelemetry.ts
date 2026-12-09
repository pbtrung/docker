import { useEffect, useState } from "react";
import {
  sampleMetrics,
  POLL_MS,
  type Metadata,
  type Metrics,
  type Sample,
  type Track,
} from "./telemetry";

async function read<T>(endpoint: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(endpoint, { signal, cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json() as Promise<T>;
}

export function useTelemetry() {
  const [metadata, setMetadata] = useState<Metadata | null>(null);
  const [lastFileTrack, setLastFileTrack] = useState<Track | null>(null);
  const [sample, setSample] = useState<Sample | null>(null);
  const [metadataAvailable, setMetadataAvailable] = useState<boolean | null>(
    null,
  );
  const [metricsAvailable, setMetricsAvailable] = useState<boolean | null>(
    null,
  );

  useEffect(() => {
    const controller = new AbortController();
    const poll = () => {
      const signal = AbortSignal.any([
        controller.signal,
        AbortSignal.timeout(4_500),
      ]);
      void read<Metadata>("/metadata", signal).then(
        (value) => {
          if (controller.signal.aborted) return;
          setMetadata(value);
          const file = value.streams.find(
            ({ mode, track }) => mode === "file" && track,
          )?.track;
          if (file) setLastFileTrack(file);
          setMetadataAvailable(true);
        },
        () => {
          if (controller.signal.aborted) return;
          setMetadataAvailable(false);
        },
      );
      void read<Metrics>("/metrics", signal).then(
        (value) => {
          if (controller.signal.aborted) return;
          const at = Date.now();
          setSample((previous) => sampleMetrics(previous, value, at));
          setMetricsAvailable(true);
        },
        () => {
          if (controller.signal.aborted) return;
          setMetricsAvailable(false);
        },
      );
    };

    poll();
    const timer = window.setInterval(poll, POLL_MS);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
  }, []);

  return {
    metadata,
    lastFileTrack,
    sample,
    metadataAvailable,
    metricsAvailable,
  };
}
