import { Activity } from "lucide-react";
import type { Sample } from "./telemetry";

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const clock = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
});

export function Stats({
  sample,
  available,
}: {
  sample: Sample | null;
  available: boolean | null;
}) {
  const data = sample?.metrics;
  const stream = data?.streams?.[0];
  const rows = [
    ["Listeners", data?.active_clients, ""],
    ["Active broadcasts", data?.active_streams, ""],
    ["Completed requests", data?.completed_requests, ""],
    ["Outgoing rate", sample?.bytesPerSecond, "KiB/s", 1024],
    ["Downloaded", data?.downloaded_bytes, "MiB", 1048576],
    ["Encoded", data?.encoded_bytes, "MiB", 1048576],
    ["Sent", data?.sent_bytes, "MiB", 1048576],
    ["Server memory", data?.rss_bytes, "MiB", 1048576],
    ["Peak server memory", data?.peak_rss_bytes, "MiB", 1048576],
    ["CPU time", data?.cpu_seconds, "s"],
    ["Uptime", data?.uptime_seconds, "s"],
    ["Broadcast encode rate", stream?.encoded_bytes_per_second, "KiB/s", 1024],
    ["Broadcast time to first byte", stream?.first_byte_ms, "ms"],
    ["Pending pages", stream?.pending_pages, ""],
    ["Shared buffer pages", stream?.shared_buffer_pages, ""],
    ["Shared buffer size", stream?.shared_buffer_bytes, "KiB", 1024],
  ] as const;

  return (
    <section className="panel stats" aria-labelledby="stats-title">
      <h2 id="stats-title">
        <Activity size={19} /> Stream statistics
      </h2>
      <table className="stats-table" aria-labelledby="stats-title">
        <thead>
          <tr>
            <th scope="col">Metric</th>
            <th scope="col">Value</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, value, unit, scale]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>
                {value == null
                  ? "—"
                  : `${number.format(value / (scale ?? 1))}${unit ? ` ${unit}` : ""}`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="stats-update">
        {available === false
          ? "Metrics unavailable"
          : sample
            ? `Updated ${clock.format(sample.at)}`
            : "Waiting for metrics…"}
      </p>
    </section>
  );
}
