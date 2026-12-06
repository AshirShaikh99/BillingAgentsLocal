import { useEffect, useState } from "react";
import { Check, LoaderCircle } from "lucide-react";
export function LocalModelSettings({
  onChanged,
  onError,
}: {
  onChanged: () => void;
  onError: (message: string) => void;
}) {
  const [value, setValue] = useState<Record<string, unknown> | null>(null),
    [busy, setBusy] = useState(false),
    [saved, setSaved] = useState(false);
  useEffect(() => {
    fetch("/api/settings")
      .then((r) => r.json())
      .then(setValue)
      .catch((e) => onError(e.message));
  }, []);
  useEffect(() => setSaved(false), [value]);
  async function save() {
    setBusy(true);
    setSaved(false);
    try {
      const response = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(value),
      });
      const result = await response.json();
      if (!response.ok)
        throw Error(
          typeof result.detail === "string"
            ? result.detail
            : JSON.stringify(result.detail),
        );
      setSaved(true);
      onChanged();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!value) return null;
  return (
    <section className="setup-guide">
      <h2>Configure local processing</h2>
      <p>
        Select your own local model and resource budgets. No downloads or cloud
        connections happen when you save. New analysis uses the updated
        configuration; reprocess a document to replace its extraction.
      </p>
      <div className="field-grid">
        <label>
          Inference provider
          <select
            value={String(value.backend)}
            onChange={(e) => {
              setValue({ ...value, backend: e.target.value });
              setSaved(false);
            }}
          >
            <option value="none">Deterministic processing only</option>
            <option value="mlx">MLX · Apple Silicon</option>
            <option value="llama_cpp">Local llama.cpp-compatible server</option>
          </select>
        </label>
        <label>
          Workflow
          <select
            value={String(value.mode)}
            onChange={(e) => setValue({ ...value, mode: e.target.value })}
          >
            <option value="single_agent">Single-agent baseline</option>
            <option value="multi_agent">
              Multi-agent investigation and review
            </option>
            <option value="rules">Deterministic baseline</option>
          </select>
        </label>
        {[
          ["model", "Model directory (MLX) or model name"],
          ["model_url", "Local inference endpoint"],
          ["ocr_artifacts", "Downloaded Docling assets directory"],
          ["matcher_path", "Trusted trained matcher file"],
          ["voice_model", "Optional local Whisper directory"],
          ["piper_model", "Optional Piper voice file"],
        ].map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              value={String(value[key] ?? "")}
              onChange={(e) =>
                setValue({
                  ...value,
                  [key]:
                    e.target.value ||
                    (["model", "model_url"].includes(key) ? "" : null),
                })
              }
            />
          </label>
        ))}
        {[
          ["max_tokens", "Maximum generated tokens per call"],
          ["max_context_characters", "Maximum prompt characters"],
          ["max_calls", "Model calls per workflow attempt"],
          ["ocr_threads", "OCR CPU threads"],
          ["ocr_timeout", "OCR timeout (seconds)"],
          ["inference_timeout", "Inference timeout (seconds)"],
          ["job_timeout", "Job budget (seconds)"],
        ].map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              type="number"
              value={String(value[key])}
              onChange={(e) =>
                setValue({ ...value, [key]: Number(e.target.value) })
              }
            />
          </label>
        ))}
      </div>
      <label>
        OCR acceleration
        <select
          value={String(value.ocr_device || "cpu")}
          onChange={(e) => setValue({ ...value, ocr_device: e.target.value })}
        >
          <option value="cpu">CPU</option>
          <option value="auto">Automatic</option>
          <option value="cuda">CUDA GPU</option>
          <option value="mps">Apple Metal / MPS</option>
        </select>
      </label>
      <div className="model-options">
        {[
          ["ocr", "Enable local OCR"],
          ["structured_outputs", "Constrain model output to JSON schemas"],
          [
            "low_memory",
            "Unload MLX before OCR to reduce simultaneous memory use",
          ],
        ].map(([key, label]) => (
          <label key={key}>
            <input
              type="checkbox"
              checked={Boolean(value[key])}
              onChange={(e) => setValue({ ...value, [key]: e.target.checked })}
            />
            {label}
          </label>
        ))}
      </div>
      <button
        className="button primary setup-save"
        disabled={busy}
        onClick={save}
      >
        {busy ? (
          <LoaderCircle size={14} className="spin" />
        ) : (
          <Check size={14} />
        )}
        Apply local configuration
      </button>
      {saved && (
        <p role="status">
          Configuration saved. Changed analysis is queued and prior approvals
          are cleared where required.
        </p>
      )}
    </section>
  );
}
