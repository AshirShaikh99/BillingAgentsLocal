import { LocalModelSettings } from "./LocalModelSettings";
import { FolderWatch } from "./FolderWatch";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowDownToLine,
  Check,
  LoaderCircle,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";

type Policy = {
  version: string;
  amount_tolerance: string;
  price_tolerance: string;
  quantity_tolerance: string;
  tax_tolerance: string;
  unit_aliases: Record<string, string>;
};
type Diagnostics = {
  disk_free_bytes: number;
  workflow_mode: string;
  core_ready: boolean;
  model: {
    backend: string;
    model: string;
    license: string;
    download_size_bytes: number | null;
    download_size_status: string;
    resource_estimate: { label: string; working_memory: string };
  };
  offline_readiness: {
    structured_processing: boolean;
    ocr_assets_directory: boolean;
    ocr_runtime_installed: boolean;
    verified_model_offline_run: boolean;
    note: string;
  };
  tested_configurations: {
    benchmark: string;
    platform: string | null;
    backend: string;
    limitations: unknown;
  }[];
};
type Preview = {
  days: number;
  eligible: { id: string; filename: string }[];
  protected_unreviewed_documents: number;
  confirmation: string;
  notice: string;
};
const size = (bytes: number | null) =>
  bytes === null
    ? "Unknown until a model is selected"
    : `${(bytes / 1024 ** 3).toFixed(2)} GB`;
async function request(path: string, init?: RequestInit) {
  const response = await fetch("/api" + path, init);
  const result = await response.json();
  if (!response.ok)
    throw Error(
      typeof result.detail === "string"
        ? result.detail
        : "The request could not be completed",
    );
  return result;
}
export function WorkspaceSetup({
  documentCount,
  onChanged,
  onError,
}: {
  documentCount: number;
  onChanged: () => void;
  onError: (message: string) => void;
}) {
  const [diagnostics, setDiagnostics] = useState<Diagnostics | null>(null),
    [policy, setPolicy] = useState<Policy | null>(null),
    [days, setDays] = useState(90),
    [preview, setPreview] = useState<Preview | null>(null),
    [confirmation, setConfirmation] = useState(""),
    [clear, setClear] = useState(false),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState("");
  const [watchRevision, setWatchRevision] = useState(0);
  useEffect(() => {
    Promise.all([request("/diagnostics"), request("/policy")])
      .then(([d, p]) => {
        setDiagnostics(d);
        setPolicy(p);
      })
      .catch((e) => onError(e.message));
  }, []);
  async function savePolicy() {
    setBusy(true);
    try {
      await request("/policy", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(policy),
      });
      onChanged();
      setMessage(
        "Policy saved. Evidence has been checked again, and affected approvals have been cleared.",
      );
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function previewRetention() {
    setBusy(true);
    try {
      setPreview(await request(`/retention?days=${days}`));
      setConfirmation("");
      setClear(false);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function removeData() {
    setBusy(true);
    try {
      await request(clear ? "/workspace/clear" : "/retention", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          clear
            ? { confirmation, document_count: documentCount }
            : { days: preview?.days, confirmation: preview?.confirmation },
        ),
      });
      setPreview(null);
      if (clear) setWatchRevision((revision) => revision + 1);
      setClear(false);
      setConfirmation("");
      setMessage(
        "Selected managed data removed. Models and unrelated files were preserved.",
      );
      onChanged();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <LocalModelSettings
        onChanged={() => {
          onChanged();
          request("/diagnostics")
            .then(setDiagnostics)
            .catch((e) => onError(e.message));
        }}
        onError={onError}
      />
      <FolderWatch key={watchRevision} onError={onError} />
      <div className="setup-grid">
        {[
          ["Workflow", diagnostics?.workflow_mode || "Checking…"],
          ["Local inference", diagnostics?.model.backend || "Checking…"],
          [
            "Selected model",
            diagnostics?.model.model || "No local model selected",
          ],
          ["Model license", diagnostics?.model.license || "Checking…"],
          [
            "Downloaded model files",
            size(diagnostics?.model.download_size_bytes ?? null),
          ],
          [
            "Free disk space",
            diagnostics ? size(diagnostics.disk_free_bytes) : "Checking…",
          ],
        ].map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>
      <section className="setup-guide">
        <h2>Offline readiness</h2>
        <div className="readiness-list">
          {[
            [
              "Structured reconciliation",
              diagnostics?.offline_readiness.structured_processing,
            ],
            [
              "Docling runtime installed",
              diagnostics?.offline_readiness.ocr_runtime_installed,
            ],
            [
              "OCR assets directory present",
              diagnostics?.offline_readiness.ocr_assets_directory,
            ],
            [
              "Real-model offline run verified",
              diagnostics?.offline_readiness.verified_model_offline_run,
            ],
          ].map(([label, ready]) => (
            <div key={String(label)}>
              {ready ? <Check size={15} /> : <AlertTriangle size={14} />}
              <span>{label}</span>
              <strong>{ready ? "Ready" : "Needs verification"}</strong>
            </div>
          ))}
        </div>
        <p>
          Required downloads depend on the selected model: the OCR runtime and
          layout/OCR assets, plus MLX weights or a GGUF for a local llama.cpp
          server. Sizes and licenses remain unknown until those assets are
          selected. No cloud fallback is used.
        </p>
        <code>uv sync --locked --extra ocr --extra mlx</code>
        <p>
          {diagnostics?.model.resource_estimate.label}:{" "}
          {diagnostics?.model.resource_estimate.working_memory}
        </p>
        <h3>Actually tested configurations</h3>
        {diagnostics?.tested_configurations.map((test, i) => (
          <div className="tested-config" key={i}>
            <ShieldCheck size={15} />
            <span>
              {test.benchmark} · {test.backend} ·{" "}
              {test.platform || "See benchmark details"}
            </span>
          </div>
        ))}
        <p>
          Results describe specific tested models and fixtures. A successful
          runtime check does not establish extraction accuracy or support for
          every machine. Benchmark your selected model before relying on it.
        </p>
        <code>python scripts/benchmark_models.py settings.local.json</code>
      </section>
      <section className="setup-guide">
        <h2>Reconciliation policy</h2>
        <p>
          Tolerances are explicit. Give changed settings a new version so
          reports retain the policy used to prepare them. Financial calculations
          use decimal values.
        </p>
        {policy && (
          <>
            <div className="field-grid">
              {[
                ["version", "Policy version"],
                ["amount_tolerance", "Amount tolerance"],
                ["price_tolerance", "Unit price tolerance"],
                ["quantity_tolerance", "Quantity tolerance"],
                ["tax_tolerance", "Tax tolerance"],
              ].map(([key, label]) => (
                <label key={key}>
                  {label}
                  <input
                    type={key === "version" ? "text" : "number"}
                    min="0"
                    step="any"
                    value={String(policy[key as keyof Policy])}
                    onChange={(e) =>
                      setPolicy({ ...policy, [key]: e.target.value })
                    }
                  />
                </label>
              ))}
            </div>
            <button
              disabled={busy}
              className="button primary setup-save"
              onClick={savePolicy}
            >
              {busy ? (
                <LoaderCircle className="spin" size={14} />
              ) : (
                <Check size={14} />
              )}
              Save new policy
            </button>
          </>
        )}
      </section>
      <section className="setup-guide">
        <h2>Reviewed examples & model training</h2>
        <p>
          Export explicit matching decisions as candidate training data.
          Training and promotion only happen when you run them. Evaluation holds
          out related supplier/template groups and includes abstention coverage
          and errors.
        </p>
        <a href="/api/feedback.csv" className="button secondary">
          <ArrowDownToLine size={14} />
          Export reviewed pairs
        </a>
        <code className="setup-command">
          python scripts/train_matcher.py --data datasets/v1/matches.csv
        </code>
        <p>
          Apply a downloaded model using the configuration form above, or launch
          with a local settings file.
        </p>
        <code>invoice --config settings.local.json</code>
      </section>
      <section className="setup-guide retention-controls">
        <h2>Storage & retention</h2>
        <p>
          Workspace files are local. This application does not encrypt them
          automatically. Originals, extractions, corrections, checkpoints, and
          decisions are kept until you remove them. Downloaded exports and OS
          backups are outside these controls.
        </p>
        <div className="retention-row">
          <label>
            Keep at least this many days
            <input
              type="number"
              min="1"
              value={days}
              onChange={(e) => {
                setDays(Number(e.target.value));
                setPreview(null);
              }}
            />
          </label>
          <button
            className="button secondary"
            disabled={busy || days < 1}
            onClick={previewRetention}
          >
            Preview retention cleanup
          </button>
        </div>
        {preview && (
          <div className="retention-preview">
            <h3>{preview.eligible.length} documents eligible for removal</h3>
            <p>
              {preview.protected_unreviewed_documents} documents supporting
              unreviewed cases are protected.
            </p>
            {preview.eligible.map((d) => (
              <div key={d.id}>{d.filename}</div>
            ))}
            {!!preview.eligible.length && (
              <>
                <label>
                  Type DELETE to confirm removal
                  <input
                    value={confirmation}
                    onChange={(e) => setConfirmation(e.target.value)}
                  />
                </label>
                <button
                  className="button danger"
                  disabled={busy || confirmation !== "DELETE"}
                  onClick={removeData}
                >
                  <Trash2 size={14} />
                  Remove listed data
                </button>
              </>
            )}
          </div>
        )}
        <div className="clear-workspace">
          <button
            className="text-button"
            onClick={() => {
              setClear(!clear);
              setPreview(null);
              setConfirmation("");
            }}
          >
            <Trash2 size={14} />
            Remove all managed workspace data
          </button>
          {clear && (
            <div className="retention-preview">
              <h3>
                Remove {documentCount} documents and their managed history?
              </h3>
              <p>
                This removes managed originals, extraction history, checkpoints,
                cases, labels, and drafts. Models and unrelated files are
                preserved. This action has no in-app undo.
              </p>
              <label>
                Type DELETE to confirm
                <input
                  value={confirmation}
                  onChange={(e) => setConfirmation(e.target.value)}
                />
              </label>
              <div className="draft-actions">
                <button
                  className="button secondary"
                  onClick={() => setClear(false)}
                >
                  Cancel
                </button>
                <button
                  className="button danger"
                  disabled={busy || confirmation !== "DELETE"}
                  onClick={removeData}
                >
                  {busy ? (
                    <LoaderCircle size={14} className="spin" />
                  ) : (
                    <Trash2 size={14} />
                  )}
                  Remove managed data
                </button>
              </div>
            </div>
          )}
        </div>
      </section>
      {message && (
        <div className="info-strip" role="status">
          <Check size={15} />
          {message}
          <button
            aria-label="Dismiss setup message"
            onClick={() => setMessage("")}
          >
            <X size={14} />
          </button>
        </div>
      )}
    </>
  );
}
