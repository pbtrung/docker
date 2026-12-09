import {
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Play, RefreshCw, Search } from "lucide-react";

const ROW_HEIGHT = 52;

export function Playlist({
  currentPath,
  onPlay,
}: {
  currentPath: string | null;
  onPlay: (path: string) => void;
}) {
  const [tracks, setTracks] = useState<string[] | null>(null);
  const [error, setError] = useState(false);
  const [refreshError, setRefreshError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useState("");
  const search = useDeferredValue(query).trim().toLowerCase();
  const scroll = useRef<HTMLDivElement>(null);

  async function refreshPlaylist() {
    setRefreshing(true);
    setRefreshError(false);
    try {
      const response = await fetch("/playlist/refresh", { method: "POST" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data: { tracks: string[] } = await response.json();
      setTracks(data.tracks);
      setError(false);
      if (scroll.current) scroll.current.scrollTop = 0;
    } catch {
      setRefreshError(true);
      if (tracks === null) setError(true);
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch("/playlist", {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data: { tracks: string[] } = await response.json();
        setTracks(data.tracks);
      } catch {
        if (!controller.signal.aborted) setError(true);
      }
    }
    void load();
    return () => controller.abort();
  }, []);

  const entries = useMemo(
    () =>
      tracks?.map((path) => ({ path, searchPath: path.toLowerCase() })) ?? [],
    [tracks],
  );
  const results = useMemo(
    () =>
      search
        ? entries.filter(({ searchPath }) => searchPath.includes(search))
        : entries,
    [entries, search],
  );
  const itemKey = useCallback(
    (index: number) => results[index].path,
    [results],
  );
  // The virtualizer stays local to this component, and React Compiler is disabled.
  // eslint-disable-next-line react-hooks/incompatible-library
  const list = useVirtualizer({
    count: results.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => ROW_HEIGHT,
    getItemKey: itemKey,
    overscan: 5,
  });

  useEffect(() => {
    if (scroll.current) scroll.current.scrollTop = 0;
  }, [search]);

  return (
    <section className="panel playlist" aria-labelledby="playlist-title">
      <h2 id="playlist-title">
        <button
          className="playlist-refresh"
          type="button"
          aria-label="Refresh playlist from Modal"
          title="Refresh playlist from Modal"
          disabled={refreshing}
          onClick={() => void refreshPlaylist()}
        >
          <RefreshCw
            size={19}
            aria-hidden="true"
            className={refreshing ? "playlist-refreshing" : undefined}
          />
        </button>
        Playlist
      </h2>
      <label className="playlist-search">
        <Search size={17} aria-hidden="true" />
        <span className="visually-hidden">Search playlist</span>
        <input
          className="form-control"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search tracks or folders"
        />
      </label>
      <p className="playlist-count" role="status">
        {error
          ? "Playlist unavailable"
          : tracks === null
            ? "Loading playlist…"
            : search
              ? `${results.length.toLocaleString()} matches`
              : `${tracks.length.toLocaleString()} tracks`}
        {refreshError && <span> · Refresh failed</span>}
      </p>
      <div
        ref={scroll}
        className="playlist-scroll"
        role="region"
        aria-label="Playlist tracks"
        tabIndex={0}
        hidden={!results.length}
      >
        <ul className="playlist-rows" style={{ height: list.getTotalSize() }}>
          {list.getVirtualItems().map((row) => {
            const { path } = results[row.index];
            const separator = path.lastIndexOf("/");
            return (
              <li
                key={row.key}
                aria-posinset={row.index + 1}
                aria-setsize={results.length}
                style={{
                  height: row.size,
                  transform: `translateY(${row.start}px)`,
                }}
              >
                <button
                  type="button"
                  className="playlist-track"
                  title={path}
                  aria-current={path === currentPath ? "true" : undefined}
                  onClick={() => onPlay(path)}
                >
                  <Play size={14} aria-hidden="true" />
                  <span>
                    <strong>{path.slice(separator + 1)}</strong>
                    {separator >= 0 && (
                      <small>{path.slice(0, separator)}</small>
                    )}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
