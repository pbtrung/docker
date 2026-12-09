import {
  Activity,
  AudioLines,
  Cpu,
  FileAudio,
  Radio,
  Shuffle,
  Square,
  Play,
  Users,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import {
  fileFromRoute,
  fileRoute,
  HISTORY_MS,
  trackForPage,
  type Sample,
} from "./telemetry";
import { useTelemetry } from "./useTelemetry";

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
const clock = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
});

const series = {
  throughput: {
    label: "Data rate",
    value: (sample: Sample) => sample.bytesPerSecond,
    format: (value: number) => `${number.format(value / 1024)} KiB/s`,
  },
  memory: {
    label: "Memory",
    value: (sample: Sample) => sample.metrics.rss_bytes,
    format: (value: number) => `${number.format(value / 1048576)} MiB`,
  },
  listeners: {
    label: "Listeners",
    value: (sample: Sample) => sample.metrics.active_clients,
    format: (value: number) => number.format(value),
  },
};

function History({ samples }: { samples: Sample[] }) {
  const [selected, setSelected] = useState<keyof typeof series>("throughput");
  const metric = series[selected];
  const last = samples.at(-1);
  const top = Math.max(
    1,
    ...samples.map((sample) => metric.value(sample) ?? 0),
  );
  const latest = last ? metric.value(last) : null;

  return (
    <section className="panel history" aria-labelledby="history-title">
      <div className="d-flex flex-wrap justify-content-between align-items-start gap-3">
        <div>
          <h2 id="history-title">
            <Activity size={19} /> Stream activity
          </h2>
          <p className="detail mb-0">
            Last 5 minutes · sampled every 5 seconds
          </p>
        </div>
        <div className="series-switch" role="group" aria-label="History metric">
          {(Object.keys(series) as (keyof typeof series)[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={selected === key}
              onClick={() => setSelected(key)}
            >
              {series[key].label}
            </button>
          ))}
        </div>
      </div>
      <div className="chart-value">
        {latest === null ? "—" : metric.format(latest)}
      </div>
      <div
        className="chart"
        role="img"
        aria-label={`${metric.label} over the last five minutes. Latest: ${latest === null ? "unavailable" : metric.format(latest)}`}
      >
        {samples.map((sample) => {
          const value = metric.value(sample);
          if (value === null || !last) return null;
          const x = 100 - ((last.at - sample.at) / HISTORY_MS) * 100;
          return (
            <span
              key={sample.at}
              className="bar"
              style={{
                right: `${100 - x}%`,
                height: `${Math.max(1, (value / top) * 100)}%`,
              }}
              title={`${clock.format(sample.at)} · ${metric.format(value)}`}
            />
          );
        })}
      </div>
      <div className="chart-labels">
        <span>−5 min</span>
        <span>−2½ min</span>
        <span>Now</span>
      </div>
    </section>
  );
}

type Playback =
  "idle" | "connecting" | "playing" | "buffering" | "ended" | "error";
const playbackLabel: Record<Playback, string> = {
  idle: "Ready to play",
  connecting: "Connecting",
  playing: "Playing live",
  buffering: "Buffering",
  ended: "Broadcast ended",
  error: "Playback unavailable",
};

export function App() {
  const path = fileFromRoute(window.location.pathname);
  const { metadata, history, metadataAvailable, metricsAvailable } =
    useTelemetry();
  const track = trackForPage(metadata, path);
  const tags = Object.fromEntries(
    Object.entries({ ...track?.container.tags, ...track?.audio.tags }).map(
      ([key, value]) => [key.toLowerCase(), value],
    ),
  );
  const [file, setFile] = useState(path ?? "");
  const [playback, setPlayback] = useState<Playback>("idle");
  const [volume, setVolume] = useState(0.8);
  const [muted, setMuted] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const latest = history.at(-1);
  const metrics = latest?.metrics;
  const live = playback === "playing";
  const active = live || playback === "connecting" || playback === "buffering";
  const title =
    tags.title || (track?.path ?? path)?.split("/").at(-1) || "Random playlist";
  const description =
    [tags.artist, tags.album].filter(Boolean).join(" · ") ||
    (path === null ? "A random folder from your Modal playlist" : path);

  function stop() {
    const element = audio.current;
    if (!element) return;
    element.pause();
    element.removeAttribute("src");
    element.load();
    setPlayback("idle");
  }

  async function toggle() {
    const element = audio.current;
    if (!element) return;
    if (active) {
      stop();
      return;
    }
    setPlayback("connecting");
    element.src = `${path === null ? "/" : fileRoute(path)}?audio=1`;
    element.volume = volume;
    element.muted = muted;
    try {
      await element.play();
    } catch {
      if (element.hasAttribute("src")) setPlayback("error");
    }
  }

  function openFile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const selectedPath = file.trim();
    if (selectedPath) window.location.assign(fileRoute(selectedPath));
  }

  return (
    <main className="container shell">
      <header className="masthead">
        <a href="/" className="brand">
          <AudioLines size={22} /> Modal Audio
        </a>
        <span className="connection">
          <i
            className={
              metricsAvailable && metrics?.active_streams ? "online" : ""
            }
          />
          {metricsAvailable === false
            ? "Metrics unavailable"
            : metrics?.active_streams
              ? "Broadcast active"
              : "Broadcast idle"}
        </span>
      </header>
      <div className="row g-3">
        <div className="col-lg-8">
          <section className="panel player h-100" aria-labelledby="track-title">
            <div className="source">
              <Radio size={16} />{" "}
              {path === null ? "Playlist broadcast" : "File broadcast"}
            </div>
            <h1 id="track-title">{title}</h1>
            <p className="track-description">{description}</p>
            <audio
              ref={audio}
              preload="none"
              onPlaying={() => setPlayback("playing")}
              onWaiting={() => {
                if (audio.current?.hasAttribute("src"))
                  setPlayback("buffering");
              }}
              onEnded={() => {
                stop();
                setPlayback("ended");
              }}
              onError={() => {
                if (audio.current?.hasAttribute("src")) setPlayback("error");
              }}
            />
            <div className="controls">
              <button
                className="play-button"
                type="button"
                onClick={() => void toggle()}
              >
                {active ? (
                  <Square size={19} fill="currentColor" />
                ) : (
                  <Play size={19} fill="currentColor" />
                )}
                {active ? "Stop" : "Play"}
              </button>
              <span className="playback-state" role="status">
                {playbackLabel[playback]}
              </span>
              <div className="volume">
                <button
                  type="button"
                  aria-label={muted ? "Unmute" : "Mute"}
                  onClick={() => {
                    if (audio.current) audio.current.muted = !muted;
                    setMuted(!muted);
                  }}
                >
                  {muted || volume === 0 ? (
                    <VolumeX size={20} />
                  ) : (
                    <Volume2 size={20} />
                  )}
                </button>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.01"
                  value={muted ? 0 : volume}
                  aria-label="Volume"
                  onChange={(event) => {
                    const value = Number(event.target.value);
                    if (audio.current) {
                      audio.current.volume = value;
                      audio.current.muted = false;
                    }
                    setMuted(false);
                    setVolume(value);
                  }}
                />
              </div>
            </div>
            <div className="format-line">
              <span>Ogg Opus</span>
              {track && (
                <span>
                  {track.audio.codec.toUpperCase()} source ·{" "}
                  {number.format(track.audio.sample_rate_hz / 1000)} kHz ·{" "}
                  {track.audio.channels} ch
                </span>
              )}
              {metadataAvailable === false && <span>Metadata unavailable</span>}
            </div>
          </section>
        </div>
        <div className="col-lg-4">
          <section
            className="panel station h-100"
            aria-labelledby="source-title"
          >
            <h2 id="source-title">
              <FileAudio size={19} /> Choose a source
            </h2>
            <a
              className="random-link"
              href="/"
              aria-current={path === null ? "page" : undefined}
            >
              <Shuffle size={18} /> Random playlist
            </a>
            <form onSubmit={openFile}>
              <label htmlFor="modal-file">Modal file path</label>
              <input
                id="modal-file"
                className="form-control"
                value={file}
                onChange={(event) => setFile(event.target.value)}
                placeholder="Artist/Album/Track.flac"
                required
              />
              <button className="open-button" type="submit">
                Open file
              </button>
            </form>
          </section>
        </div>
        <div className="col-12">
          <div className="row g-3">
            <div className="col-6 col-md-4">
              <div className="panel stat">
                <Users size={18} />
                <div>
                  <span>Listeners</span>
                  <strong>{metrics?.active_clients ?? "—"}</strong>
                </div>
              </div>
            </div>
            <div className="col-6 col-md-4">
              <div className="panel stat">
                <Radio size={18} />
                <div>
                  <span>Active broadcasts</span>
                  <strong>{metrics?.active_streams ?? "—"}</strong>
                </div>
              </div>
            </div>
            <div className="col-12 col-md-4">
              <div className="panel stat">
                <Cpu size={18} />
                <div>
                  <span>Server memory</span>
                  <strong>
                    {metrics ? series.memory.format(metrics.rss_bytes) : "—"}
                  </strong>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div className="col-12">
          <History samples={history} />
        </div>
      </div>
      {latest && <footer>Last metrics update {clock.format(latest.at)}</footer>}
    </main>
  );
}
