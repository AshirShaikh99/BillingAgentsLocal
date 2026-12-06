import { useEffect, useRef, useState } from "react";
import { Check, LoaderCircle, X } from "lucide-react";
export function FindingDecision({
  title,
  onClose,
  onSave,
}: {
  title: string;
  onClose: () => void;
  onSave: (decision: string, note: string) => Promise<void>;
}) {
  const [decision, setDecision] = useState("approved"),
    [note, setNote] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const element = useRef<HTMLElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement;
    const nodes = () =>
      Array.from(
        element.current?.querySelectorAll<HTMLElement>(
          "button:not(:disabled),select,textarea",
        ) || [],
      );
    nodes()[0]?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "Tab") {
        const fields = nodes(),
          first = fields[0],
          last = fields.at(-1);
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      previous?.focus();
    };
  }, []);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await onSave(decision, note);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="modal-backdrop">
      <section
        className="modal finding-decision-modal"
        ref={element}
        role="dialog"
        aria-modal="true"
        aria-labelledby="decision-title"
      >
        <div className="modal-title">
          <div>
            <span className="eyebrow">YOUR REVIEW, ON THE RECORD</span>
            <h2 id="decision-title">{title}</h2>
          </div>
          <button
            aria-label="Close finding review"
            className="icon-button"
            onClick={onClose}
          >
            <X size={19} />
          </button>
        </div>
        <p>
          Record your assessment. The original deterministic finding and its
          evidence remain in the report. Changing a finding clears prior report
          approval.
        </p>
        <form onSubmit={submit}>
          <label>
            Decision
            <select
              value={decision}
              onChange={(e) => setDecision(e.target.value)}
            >
              <option value="approved">Accept finding</option>
              <option value="rejected">Reject finding</option>
              <option value="resolved">Mark resolved</option>
            </select>
          </label>
          <label>
            Reason or resolution
            <textarea
              required
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Explain what you checked and why…"
            />
          </label>
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
          <div className="modal-footer">
            <span>Evidence remains inspectable.</span>
            <button className="button primary" disabled={busy || !note.trim()}>
              {busy ? (
                <LoaderCircle size={14} className="spin" />
              ) : (
                <Check size={14} />
              )}
              Save review
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
