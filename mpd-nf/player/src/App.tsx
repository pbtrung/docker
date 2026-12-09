import {
  AudioLines,
  FileAudio,
  Radio,
  Shuffle,
  Square,
  Play,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { fileFromRoute, fileRoute, trackForPage } from "./telemetry";
import { useTelemetry } from "./useTelemetry";
import { Playlist } from "./Playlist";
import { Stats } from "./Stats";

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });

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
  const [path, setPath] = useState(() =>
    fileFromRoute(window.location.pathname),
  );
  const { metadata, sample, metadataAvailable, metricsAvailable } =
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
  const playbackRequest = useRef(0);
  const metrics = sample?.metrics;
  const live = playback === "playing";
  const active = live || playback === "connecting" || playback === "buffering";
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
    setPlayback("idle");
  }, []);

  useEffect(() => {
    function navigateBack() {
      stop();
      const selected = fileFromRoute(window.location.pathname);
      setPath(selected);
      setFile(selected ?? "");
    }
    window.addEventListener("popstate", navigateBack);
    return () => window.removeEventListener("popstate", navigateBack);
  }, [stop]);

  async function startAudio(selectedPath: string | null, retry = false) {
    const element = audio.current;
    if (!element) return;
    const request = ++playbackRequest.current;
    const url = `${selectedPath === null ? "/" : fileRoute(selectedPath)}?audio=1`;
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
    setFile(selectedPath ?? "");
    void startAudio(selectedPath, switching);
  }

  function openFile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (file.trim()) selectTrack(file);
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
            <h1 id="track-title" title={title}>
              {title}
            </h1>
            <p className="track-description" title={description}>
              {description}
            </p>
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
                if (playback === "playing") setPlayback("error");
              }}
            />
            <div className="controls">
              <button
                className="play-button"
                type="button"
                onClick={() => (active ? stop() : void startAudio(path))}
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
            <button
              type="button"
              className="random-link"
              onClick={() => selectTrack(null)}
              aria-current={path === null ? "page" : undefined}
            >
              <Shuffle size={18} /> Random playlist
            </button>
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
                Play file
              </button>
            </form>
          </section>
        </div>
        <div className="col-lg-8">
          <Playlist currentPath={path} onPlay={selectTrack} />
        </div>
        <div className="col-lg-4">
          <Stats sample={sample} available={metricsAvailable} />
        </div>
      </div>
    </main>
  );
}
