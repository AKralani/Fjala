import { useEffect, useState, type FormEvent } from "react";
import {
  Check,
  Cpu,
  Download,
  FlaskConical,
  HardDrive,
  RefreshCw,
  SlidersHorizontal,
  Star,
  Trash2,
} from "lucide-react";
import { api, Modal } from "./common";

type Model = {
  name: string;
  file: string;
  size: number;
  gpu: number;
  experts: number;
  context: number;
};
type FileOption = { file: string; path: string; size: number; sha: string };
type Sample = {
  id: string;
  source: string;
  translation: string;
  reference: string;
  language?: string;
  flagged?: boolean;
};
type Task = {
  archive?: boolean;
  state: string;
  kind: string;
  mode?: string;
  name: string;
  done: number;
  total: number;
  seconds?: number;
  message?: string;
  error?: string;
  samples?: Sample[];
};
type Library = {
  archive: boolean;
  models: Model[];
  ignored: string[];
  default: string;
  active: string[];
  managed: boolean;
  batch: boolean;
  error: string;
  folder: string;
  free: number;
  total: number;
  task: Task;
};
type Action = "configure" | "remove" | "benchmark" | "install";
type Props = {
  notify: (message: string) => void;
  refresh: (name?: string, context?: number) => void;
};
const size = (bytes: number) =>
  bytes >= 2 ** 40
    ? (bytes / 2 ** 40).toFixed(2) + " TiB"
    : bytes >= 2 ** 30
      ? (bytes / 2 ** 30).toFixed(2) + " GiB"
      : (bytes / 2 ** 20).toFixed(1) + " MiB";

export function ModelManager({ notify, refresh }: Props) {
  const [lib, setLib] = useState<Library>();
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const [modal, show] = useState<Action>();
  const [selected, select] = useState<Model>();
  const [repo, setRepo] = useState("");
  const [options, setOptions] = useState<FileOption[]>([]);
  const [option, pick] = useState("");
  const [confirm, setConfirm] = useState("");
  const [archive, chooseArchive] = useState(false);
  const [full, chooseFull] = useState(false);
  const [mode, chooseMode] = useState("judge");
  const [differences, onlyDifferences] = useState(false);
  const file = options.find((o) => o.path === option);
  const task = lib?.task;
  const running = task?.state === "running";
  const samples = task?.samples || [];
  const changed = samples.filter(
    (s) => s.reference && s.translation !== s.reference,
  );
  const locked = busy || running || lib?.batch || !lib?.managed;
  const ready = selected && lib?.active.includes(selected.name);
  async function load() {
    try {
      const data = await api<Library>("manager");
      setLib(data);
      if (
        running &&
        data.task.state === "finished" &&
        data.task.kind === "install"
      )
        refresh();
    } catch (e) {
      fail((e as Error).message);
    }
  }
  useEffect(() => {
    if (!lib) load();
    if (!running && !lib?.batch) return;
    let mounted = true;
    const timer = setInterval(
      async () => {
        if (!running) return load();
        try {
          const current = await api<Task>("manager/task");
          if (!mounted) return;
          if (current.state !== "running") await load();
          else setLib((prev) => prev && { ...prev, task: current });
        } catch (e) {
          fail((e as Error).message);
        }
      },
      running ? 1800 : 5000,
    );
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [running, lib?.batch]);
  function open(action: Action, m?: Model) {
    select(m);
    setConfirm("");
    chooseFull(false);
    chooseArchive(false);
    chooseMode("judge");
    fail("");
    show(action);
  }
  function close() {
    if (!busy) {
      show(undefined);
      fail("");
    }
  }
  async function run(action: string, data: unknown = {}) {
    wait(true);
    fail("");
    try {
      const result = await api("manager/" + action, data);
      if (action === "benchmark") onlyDifferences(false);
      if (action === "default") refresh(result.name, result.context);
      else if (["rescan", "remove", "configure"].includes(action)) refresh();
      if (["rescan", "remove", "configure", "default"].includes(action))
        notify(
          (
            {
              rescan: "Model list refreshed",
              configure: "Model settings saved",
              remove: "Model file removed",
              default: "Default judge selected",
            } as Record<string, string>
          )[action],
        );
      show(undefined);
      await load();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function find(event: FormEvent) {
    event.preventDefault();
    const id = repo
      .trim()
      .replace(/^https:\/\/huggingface\.co\//i, "")
      .split("/")
      .slice(0, 2)
      .join("/");
    setRepo(id);
    fail("");
    wait(true);
    pick("");
    setOptions([]);
    try {
      const items = await api<FileOption[]>(
        "manager/files?repo=" + encodeURIComponent(id),
      );
      setOptions(items);
      pick((items.find((o) => /Q4_K_M\.gguf$/i.test(o.file)) || items[0]).path);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (modal === "install" && file)
      run("install", { repo, path: file.path, sha: file.sha });
    if (!selected) return;
    const { file: name, size } = selected;
    if (modal === "configure")
      run("configure", {
        file: name,
        gpu: Number(data.get("gpu")),
        experts: Number(data.get("experts")),
        context: Number(data.get("context")),
      });
    if (modal === "remove") run("remove", { file: name, size, confirm });
    if (modal === "benchmark")
      run("benchmark", {
        file: name,
        archive,
        scope: full ? "full" : "quick",
        mode,
      });
  }
  const existing =
    file &&
    lib?.models.some((m) => m.file.toLowerCase() === file.file.toLowerCase());
  const warning = error && (
    <p role="alert" className="danger">
      {error}
    </p>
  );
  return (
    <div className="manager stack">
      {!modal && warning}
      {!lib ? (
        <p>Reading local models…</p>
      ) : (
        <>
          <div className="card model-summary">
            <div>
              <HardDrive />
              <div>
                <h3>
                  {lib.models.length} local models · {size(lib.total)}
                </h3>
                <p>{size(lib.free)} free on disk</p>
              </div>
            </div>
            <div className="model-actions">
              <button disabled={locked} onClick={() => run("rescan")}>
                <RefreshCw /> Rescan folder
              </button>
              <button
                className="solid"
                disabled={busy || running}
                onClick={() => open("install")}
              >
                <Download /> Install from Hugging Face
              </button>
            </div>
          </div>
          <p className="model-path">
            Drop a standalone GGUF file into <code>{lib.folder}</code> and
            rescan. Fjala loads one model at a time.
          </p>
          {!lib.managed && (
            <p>
              Start Fjala with the built-in llama.cpp server to manage active
              models.
            </p>
          )}
          {!!lib.ignored.length && (
            <p>Skipped unsupported files · {lib.ignored.join(", ")}</p>
          )}
          {lib.error && <p className="danger">{lib.error}</p>}
          {lib.batch && (
            <p role="status">
              Server changes and tests are available when the batch finishes.
            </p>
          )}
          {task && task.state !== "idle" && (
            <div className="card model-task">
              <div className="row">
                <h3>
                  {task.kind === "install"
                    ? "Download"
                    : task.mode === "judge"
                      ? "Selection test"
                      : "Translation test"}{" "}
                  · {task.name}
                </h3>
                {running ? (
                  <button onClick={() => run("cancel")}>
                    Stop{" "}
                    {task.kind === "benchmark" ? "after scene" : "download"}
                  </button>
                ) : (
                  <small>{task.state}</small>
                )}
              </div>
              <div>
                {task.kind === "install"
                  ? size(task.done) + " / " + size(task.total)
                  : task.done + " / " + task.total + " cues"}
                {task.seconds !== undefined && " · " + task.seconds + " s"}
              </div>
              {running && (
                <progress
                  value={task.total ? task.done : undefined}
                  max={task.total || 1}
                />
              )}
              {task.error ? (
                <p className="danger">{task.error}</p>
              ) : (
                task.message && <p>{task.message}</p>
              )}
              {!!samples.length && (
                <details>
                  <summary>
                    Compare {samples.length} cues · {changed.length}{" "}
                    {changed.length === 1 ? "differs" : "differ"} from the
                    reference
                    {task.mode === "judge" &&
                      " · " +
                        samples.filter((s) => s.flagged).length +
                        " uncertain"}
                  </summary>
                  <label className="model-filter">
                    <input
                      type="checkbox"
                      checked={differences}
                      onChange={(e) => onlyDifferences(e.target.checked)}
                    />{" "}
                    Show differences only
                  </label>
                  <div className="model-samples">
                    <table>
                      <thead>
                        <tr>
                          <th>Cue</th>
                          <th>English</th>
                          <th>{task.name}</th>
                          <th>
                            {task.archive
                              ? "Archived Gemma 26B"
                              : "Example translation"}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {(differences ? changed : samples).map((s) => (
                          <tr key={s.id}>
                            <td>#{s.id}</td>
                            <td>{s.source}</td>
                            <td>
                              {s.language && (
                                <p>
                                  {s.language}
                                  {s.flagged ? " · Uncertain" : ""}
                                </p>
                              )}
                              <span lang="sq">{s.translation}</span>
                            </td>
                            <td lang="sq">{s.reference}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
            </div>
          )}
          <div className="card model-list">
            {!lib.models.length && (
              <p>No GGUF files found. Install one or rescan the folder.</p>
            )}
            {[...lib.models]
              .sort(
                (a, b) =>
                  Number(b.name === lib.default) -
                  Number(a.name === lib.default),
              )
              .map((m) => {
                const current = m.name === lib.default,
                  active = lib.active.includes(m.name);
                return (
                  <div className="model-row" key={m.file}>
                    <div className="model-identity">
                      <h3>
                        <Cpu />
                        {m.name}
                        {current && (
                          <small>
                            <Star size={13} /> Default judge
                          </small>
                        )}
                        {!active && <small>Rescan needed</small>}
                      </h3>
                      <p>{m.file}</p>
                    </div>
                    <div className="model-metrics">
                      <strong>{size(m.size)}</strong>
                      <p>
                        {m.context.toLocaleString()} context ·{" "}
                        {m.gpu === -1
                          ? "Auto GPU"
                          : m.gpu === 0
                            ? "CPU only"
                            : m.gpu + " GPU layers"}
                        {m.experts > 0 &&
                          " · " + m.experts + " MoE layers on CPU"}
                      </p>
                    </div>
                    <div className="model-actions">
                      {!current && (
                        <button
                          disabled={locked || !active}
                          onClick={() => run("default", { file: m.file })}
                          title="Use for GTX and select in the toolbar"
                        >
                          <Star /> Set default
                        </button>
                      )}
                      <button
                        disabled={locked || !active}
                        onClick={() => open("benchmark", m)}
                      >
                        <FlaskConical /> Test
                      </button>
                      <button
                        disabled={locked}
                        aria-label={"Configure " + m.name}
                        title="GPU, RAM and context"
                        onClick={() => open("configure", m)}
                      >
                        <SlidersHorizontal />
                      </button>
                      <button
                        disabled={locked || current}
                        title={
                          current ? "Set another default first" : "Remove model"
                        }
                        aria-label={"Remove " + m.name}
                        onClick={() => open("remove", m)}
                      >
                        <Trash2 />
                      </button>
                    </div>
                  </div>
                );
              })}
          </div>
        </>
      )}
      {modal && (
        <Modal
          close={close}
          title={
            {
              configure: "Memory settings",
              remove: "Remove local model",
              benchmark: "Albanian subtitle test",
              install: "Install a GGUF model",
            }[modal]
          }
        >
          {modal === "install" && (
            <form className="form" onSubmit={find}>
              <label>
                Public Hugging Face repository
                <input
                  required
                  value={repo}
                  disabled={busy}
                  placeholder="owner/model-GGUF or repository URL"
                  onChange={(e) => {
                    setRepo(e.target.value);
                    setOptions([]);
                    pick("");
                  }}
                />
              </label>
              <button disabled={busy || !repo.trim()} className="blue">
                <RefreshCw size={15} /> Find model files
              </button>
            </form>
          )}
          <form className="form" onSubmit={submit}>
            {selected && (
              <p>
                {selected.name} · {size(selected.size)}
              </p>
            )}
            {modal === "install" && file && (
              <>
                <label>
                  GGUF file
                  <select value={option} onChange={(e) => pick(e.target.value)}>
                    {options.map((o) => (
                      <option key={o.path} value={o.path}>
                        {size(o.size)} · {o.path}
                      </option>
                    ))}
                  </select>
                </label>
                <p className="model-path">
                  {file.path} · {size(file.size)}
                </p>
                <p>
                  Install only models you trust and check their license. Fjala
                  verifies the file checksum before installation.
                </p>
                {existing && (
                  <p className="danger">This file already exists.</p>
                )}
                <button className="solid" disabled={busy || !!existing}>
                  <Download /> Download {size(file.size)}
                </button>
              </>
            )}
            {modal === "configure" && selected && (
              <>
                <label>
                  GPU layers
                  <input
                    required
                    type="number"
                    name="gpu"
                    defaultValue={selected.gpu}
                    min="-1"
                    max="999"
                  />
                </label>
                <p>
                  Use −1 for automatic placement or 0 for CPU only. Lower the
                  layer count to save VRAM.
                </p>
                <label>
                  MoE layers with experts in system RAM
                  <input
                    required
                    type="number"
                    name="experts"
                    defaultValue={selected.experts}
                    min="0"
                    max="256"
                  />
                </label>
                <p>
                  For mixture-of-experts models only. Use 0 for dense models.
                </p>
                <label>
                  Context length
                  <input
                    required
                    type="number"
                    name="context"
                    min="512"
                    max="131072"
                    defaultValue={selected.context}
                  />
                </label>
                <p>
                  Higher context uses more memory. Saving restarts the local
                  model server.
                </p>
                <button className="solid" disabled={busy}>
                  <Check /> Save settings
                </button>
              </>
            )}
            {modal === "benchmark" && (
              <>
                <label>
                  What to test
                  <select
                    value={mode}
                    onChange={(e) => chooseMode(e.target.value)}
                  >
                    <option value="judge">
                      Choose between Albanian candidates
                    </option>
                    <option value="translation">
                      Translate directly into Albanian
                    </option>
                  </select>
                </label>
                {lib?.archive && (
                  <label>
                    Dataset
                    <select
                      value={archive ? "archive" : "sample"}
                      onChange={(e) =>
                        chooseArchive(e.target.value === "archive")
                      }
                    >
                      <option value="sample">Original Fjala dialogue</option>
                      <option value="archive">Local episode archive</option>
                    </select>
                  </label>
                )}
                <p>
                  {archive
                    ? "Compare saved GTX choices or a new translation with the archived Gemma output."
                    : "Test the model offline with English, Italian and Spanish dialogue. Candidate choices include deliberate mistakes."}{" "}
                  Different wording can still be correct.
                </p>
                <label>
                  Sample
                  <select
                    value={full ? "full" : "quick"}
                    onChange={(e) => chooseFull(e.target.value === "full")}
                  >
                    <option value="quick">
                      {archive
                        ? "Quick · 13 cues · #198–210"
                        : "Quick · 6 cues"}
                    </option>
                    <option value="full">
                      {archive
                        ? "Full · 134 cues across 12 scenes"
                        : "Full · 18 cues across 3 scenes"}
                    </option>
                  </select>
                </label>
                <button className="solid" disabled={busy || !ready}>
                  <FlaskConical /> Run test
                </button>
              </>
            )}
            {modal === "remove" && selected && (
              <>
                <p>
                  This permanently deletes this GGUF file from disk. Saved
                  translations stay intact. Older jobs that used it will need
                  the model again for local analysis.
                </p>
                <label>
                  Type the filename to confirm <code>{selected.file}</code>
                  <input
                    autoComplete="off"
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                  />
                </label>
                <button
                  className="delete-weight"
                  disabled={busy || confirm !== selected.file}
                >
                  <Trash2 /> Permanently remove {size(selected.size)}
                </button>
              </>
            )}
            {busy && <p>Working…</p>}
            {warning}
          </form>
        </Modal>
      )}
    </div>
  );
}
