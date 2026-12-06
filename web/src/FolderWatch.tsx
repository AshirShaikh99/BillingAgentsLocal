import { useEffect, useState } from "react";
import { FolderOpen, LoaderCircle, Pause, Play } from "lucide-react";

type WatchState = {
  path: string;
  enabled: boolean;
  available: boolean;
  worker_running: boolean;
};

export function FolderWatch({
  onError,
}: {
  onError: (message: string) => void;
}) {
  const [state, setState] = useState<WatchState | null>(null);
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    fetch("/api/watch")
      .then(async (response) => {
        if (!response.ok)
          throw Error("Could not load folder watching settings");
        const value: WatchState = await response.json();
        setState(value);
        setPath(value.path);
      })
      .catch((error) => onError(error.message));
  }, []);

  async function save(enabled: boolean) {
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/api/watch", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: path.trim(), enabled }),
      });
      const value = await response.json();
      if (!response.ok)
        throw Error(value.detail || "Folder watching could not be updated");
      setState(value);
      setPath(value.path);
      setMessage(
        enabled
          ? "Folder approved. New and changed documents will be processed while this service is running."
          : "Folder watching paused. Previously imported evidence remains in your workspace.",
      );
    } catch (error) {
      onError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="setup-guide">
      <h2>Watch an approved folder</h2>
      <p>
        Automatically import new or changed documents from one local folder.
        Subfolders and symbolic links are skipped. Originals are copied into
        this workspace; the files in your folder stay untouched. Your choice is
        saved for the next launch. Keep the computer awake and this service
        running.
      </p>
      <div className="field-grid">
        <label>
          Approved local folder path
          <input
            value={path}
            onChange={(event) => {
              setPath(event.target.value);
              setMessage("");
            }}
            placeholder="/absolute/path/to/incoming-documents"
            autoComplete="off"
            spellCheck={false}
            disabled={busy || state === null}
          />
        </label>
      </div>
      <p role="status">
        {state === null
          ? "Loading folder settings…"
          : state.enabled
            ? state.available && state.worker_running
              ? "Watching approved folder"
              : "Watching enabled; folder or worker is currently unavailable"
            : "Folder watching is paused"}
      </p>
      <div className="watch-actions">
        <button
          className="button primary"
          disabled={busy || !state || !path.trim() || !state.worker_running}
          onClick={() => save(true)}
        >
          {busy ? (
            <LoaderCircle size={14} className="spin" />
          ) : state?.enabled ? (
            <FolderOpen size={14} />
          ) : (
            <Play size={14} />
          )}
          {state?.enabled
            ? "Approve and watch this folder"
            : "Approve folder and start watching"}
        </button>
        {state?.enabled && (
          <button
            className="button secondary"
            disabled={busy}
            onClick={() => save(false)}
          >
            <Pause size={14} /> Pause watching
          </button>
        )}
      </div>
      {message && <p role="status">{message}</p>}
    </section>
  );
}
