import {
  Radio,
  Shuffle,
  Square,
  Play,
  SkipBack,
  SkipForward,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  fileFromRoute,
  fileRoute,
  formatPlaybackTime,
  trackForPage,
} from "./telemetry";
import { useTelemetry } from "./useTelemetry";
import { Playlist } from "./Playlist";
import { Stats } from "./Stats";

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });

type Playback =
  "idle" | "connecting" | "playing" | "buffering" | "ended" | "error";
export function App() {
  const [path, setPath] = useState(() =>
    fileFromRoute(window.location.pathname),
  );
  const {
    metadata,
    lastFileTrack,
    sample,
    metadataAvailable,
    metricsAvailable,
  } = useTelemetry();
  const track =
    trackForPage(metadata, path) ??
    (lastFileTrack?.path === path ? lastFileTrack : null);
  const tags = Object.fromEntries(
    Object.entries({ ...track?.container.tags, ...track?.audio.tags }).map(
      ([key, value]) => [key.toLowerCase(), value],
    ),
  );
  const [playback, setPlayback] = useState<Playback>("idle");
  const [volume, setVolume] = useState(1);
  const [muted, setMuted] = useState(false);
  const [showVolume, setShowVolume] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [mediaDuration, setMediaDuration] = useState<number | null>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const playbackRequest = useRef(0);
  const metrics = sample?.metrics;
  const live = playback === "playing";
  const active = live || playback === "connecting" || playback === "buffering";
  const showProgress = Boolean(track || active || playback === "ended");
  const duration =
    [
      track?.audio.duration_seconds,
      track?.container.duration_seconds,
      mediaDuration,
    ].find(
      (value): value is number =>
        typeof value === "number" && Number.isFinite(value) && value > 0,
    ) ?? null;
  const progress =
    duration === null
      ? elapsed
      : playback === "ended"
        ? duration
        : Math.min(elapsed, duration);
  const title =
    tags.title || (track?.path ?? path)?.split("/").at(-1) || "Random playlist";
  const description =
    [tags.artist, tags.album].filter(Boolean).join(" · ") ||
    (path === null ? "A random folder from your Modal playlist" : path);

  const stop = useCallback(() => {
    playbackRequest.current += 1;
    const element = audio.current;
    if (element) {
      element.pause();
      element.removeAttribute("src");
      element.load();
    }
    setElapsed(0);
    setMediaDuration(null);
    setPlayback("idle");
  }, []);

  useEffect(() => {
    function navigateBack() {
      stop();
      const selected = fileFromRoute(window.location.pathname);
      setPath(selected);
    }
    window.addEventListener("popstate", navigateBack);
    return () => window.removeEventListener("popstate", navigateBack);
  }, [stop]);

  async function startAudio(selectedPath: string | null, retry = false) {
    const element = audio.current;
    if (!element) return;
    const request = ++playbackRequest.current;
    const url =
      selectedPath === null
        ? "/stream"
        : `/stream?track=${encodeURIComponent(selectedPath)}`;
    setElapsed(0);
    setMediaDuration(null);
    setPlayback("connecting");
    element.src = url;
    element.volume = volume;
    element.muted = muted;
    try {
      await element.play();
    } catch (error) {
      if (request !== playbackRequest.current) return;
      // A replacement request can arrive before the previous broadcast releases its slot.
      if (
        retry &&
        error instanceof DOMException &&
        error.name === "NotSupportedError"
      ) {
        window.setTimeout(() => {
          if (request === playbackRequest.current)
            void startAudio(selectedPath);
        }, 400);
      } else {
        setPlayback("error");
      }
    }
  }

  function selectTrack(selectedPath: string | null) {
    if (selectedPath === path && active) return;
    const switching = active;
    stop();
    const url = selectedPath === null ? "/" : fileRoute(selectedPath);
    if (url !== window.location.pathname)
      window.history.pushState(null, "", url);
    setPath(selectedPath);
    void startAudio(selectedPath, switching);
  }

  async function playNextTrack() {
    await playPlaylistOffset(1);
  }

  async function playPlaylistOffset(offset: number) {
    const currentPath = track?.path;
    if (!currentPath) return;
    try {
      const response = await fetch("/playlist", { cache: "no-store" });
      if (!response.ok) return;
      const data: { tracks: string[] } = await response.json();
      const currentIndex = data.tracks.indexOf(currentPath);
      const targetPath = data.tracks[currentIndex + offset];
      if (targetPath) selectTrack(targetPath);
    } catch {
      // Keep the finished track visible if the playlist cannot be loaded.
    }
  }

  return (
    <main className="container shell">
      <div className="player-grid">
        <section className="panel player" aria-labelledby="track-title">
          <div className="broadcast-heading">
            <div className="source">
              <Radio size={16} />
              {path === null ? "Playlist broadcast" : "File broadcast"}
            </div>
            <span className="connection">
              <i
                className={
                  metricsAvailable && metrics?.active_streams ? "online" : ""
                }
              />
              {metricsAvailable === false
                ? "Metrics unavailable"
                : metricsAvailable === null
                  ? "Checking broadcast…"
                  : metrics?.active_streams
                    ? "Broadcast active"
                    : "Broadcast idle"}
            </span>
          </div>
          <h1 id="track-title" title={title}>
            {title}
          </h1>
          <p
            className="track-description"
            title={path ?? description}
            tabIndex={0}
          >
            {path ?? description}
          </p>
          <audio
            ref={audio}
            preload="none"
            onPlaying={() => setPlayback("playing")}
            onWaiting={() => {
              if (audio.current?.hasAttribute("src")) setPlayback("buffering");
            }}
            onTimeUpdate={(event) => {
              setElapsed(Math.floor(event.currentTarget.currentTime));
            }}
            onDurationChange={(event) => {
              const value = event.currentTarget.duration;
              setMediaDuration(Number.isFinite(value) ? value : null);
            }}
            onEnded={() => {
              setPlayback("ended");
              void playNextTrack();
            }}
            onError={() => {
              if (playback === "playing") setPlayback("error");
            }}
          />
          <div
            className={`file-progress${showProgress ? "" : " file-progress-placeholder"}`}
          >
            {showProgress ? (
              <progress
                aria-label="File playback progress"
                aria-valuetext={`${formatPlaybackTime(progress)} of ${duration === null ? "unknown duration" : formatPlaybackTime(duration)}`}
                value={
                  duration === null
                    ? active
                      ? undefined
                      : Number(playback === "ended")
                    : progress
                }
                max={duration ?? 1}
              />
            ) : (
              <div
                className="progress-placeholder"
                role="img"
                aria-label="Progress will appear when playback starts"
              >
                <span />
              </div>
            )}
            <div className="playback-times">
              <span>
                {showProgress ? formatPlaybackTime(progress) : "--:--:--"}
              </span>
              <span>{formatPlaybackTime(duration)}</span>
            </div>
          </div>
          <div className="controls">
            <div
              className="btn-group playback-group"
              role="group"
              aria-label="Playback controls"
            >
              <button
                className="play-button skip-button"
                type="button"
                aria-label="Previous track"
                title="Previous track"
                onClick={() => void playPlaylistOffset(-1)}
              >
                <SkipBack size={18} />
              </button>
              <button
                className="play-button"
                type="button"
                aria-label={active ? "Stop" : "Play"}
                title={active ? "Stop" : "Play"}
                onClick={() => (active ? stop() : void startAudio(path))}
              >
                {active ? (
                  <Square size={19} fill="currentColor" />
                ) : (
                  <Play size={19} fill="currentColor" />
                )}
                <span className="visually-hidden">
                  {active ? "Stop" : "Play"}
                </span>
              </button>
              <button
                className="play-button skip-button"
                type="button"
                aria-label="Next track"
                title="Next track"
                onClick={() => void playPlaylistOffset(1)}
              >
                <SkipForward size={18} />
              </button>
              <button
                className="play-button shuffle-button"
                type="button"
                aria-label="Shuffle playlist"
                title="Play a random playlist folder"
                onClick={() => selectTrack(null)}
              >
                <Shuffle size={19} />
              </button>
              <div className="volume">
                <button
                  className="play-button volume-button"
                  type="button"
                  aria-label={muted ? "Unmute and show volume" : "Show volume"}
                  aria-expanded={showVolume}
                  aria-controls="volume-slider"
                  onClick={() => {
                    setShowVolume(!showVolume);
                  }}
                >
                  {muted || volume === 0 ? (
                    <VolumeX size={19} />
                  ) : (
                    <Volume2 size={19} />
                  )}
                </button>
                {showVolume && (
                  <input
                    type="range"
                    className="volume-slider"
                    id="volume-slider"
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
                )}
              </div>
            </div>
          </div>
          <div className="format-line">
            <span>Ogg Opus</span>
            {track && (
              <span>
                {track.audio.codec.toUpperCase()} ·{" "}
                {number.format(track.audio.sample_rate_hz / 1000)} kHz ·{" "}
                {track.audio.channels} ch
              </span>
            )}
            <span className="playback-state" role="status">
              {playback === "error"
                ? "Playback unavailable"
                : playback === "buffering"
                  ? "Buffering"
                  : playback === "connecting"
                    ? "Connecting"
                    : playback === "ended"
                      ? "Broadcast ended"
                      : live
                        ? "Playing live"
                        : "Ready to play"}
            </span>
            {metadataAvailable === false && <span>Metadata unavailable</span>}
          </div>
        </section>
        <Playlist currentPath={path} onPlay={selectTrack} />
        <Stats sample={sample} available={metricsAvailable} />
      </div>
    </main>
  );
}
