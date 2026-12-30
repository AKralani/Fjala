import { useState, useEffect } from "react";
import {
  Plus,
  Trash2,
  UploadCloud,
  Download,
  Search,
  FileText,
  ArrowRight,
  X,
} from "lucide-react";
import {
  api,
  allowGoogle,
  codeOf,
  Language,
  Select,
  type History,
  type Settings,
} from "./common";
import { EntryReview } from "./EntryReview";
type Notify = { notify: (msg: string) => void };
const err = (e: unknown) => (e as Error).message;
export function Library({
  language,
  history,
  open,
  notify,
}: Notify & {
  language: string;
  history: boolean;
  open: (h: History) => void;
}) {
  const [tab, choose] = useState(history ? "history" : "terms"),
    [rows, set] = useState<any[]>([]),
    [q, filter] = useState("");
  const init = {
    language,
    source: "",
    target: "",
    kind: "Preferred",
    domain: "",
  };
  const [t, edit] = useState(init);
  function load() {
    api<any[]>(
      tab === "terms" ? tab + "?language=" + encodeURIComponent(language) : tab,
    )
      .then((data) =>
        set(
          tab === "memory" ? data.filter((r) => r.language === language) : data,
        ),
      )
      .catch((e) => notify(err(e)));
  }
  useEffect(() => {
    set([]);
    load();
  }, [tab]);
  async function add() {
    try {
      await api(tab, t);
      edit(init);
      load();
    } catch (e) {
      notify(err(e));
    }
  }
  return (
    <div className="library stack">
      <div className="row">
        {!history && (
          <div className="modes">
            <button
              className={tab === "terms" ? "active" : ""}
              onClick={() => choose("terms")}
            >
              Glossary
            </button>
            <button
              className={tab === "memory" ? "active" : ""}
              onClick={() => choose("memory")}
            >
              Translation memory
            </button>
          </div>
        )}
        <div className="search">
          <Search />
          <input
            placeholder="Search"
            value={q}
            onChange={(e) => filter(e.target.value)}
          />
        </div>
      </div>
      {tab === "terms" && (
        <form
          className="card addTerm"
          onSubmit={(e) => {
            e.preventDefault();
            add();
          }}
        >
          <Select
            value={t.kind}
            label="Type"
            onChange={(kind) => edit({ ...t, kind })}
            options={["Preferred", "Keep unchanged", "Name", "Rule"]}
          />
          <input
            required
            placeholder={
              t.kind === "Rule" ? "Translation instruction" : "Source term"
            }
            value={t.source}
            onChange={(e) => edit({ ...t, source: e.target.value })}
          />
          {t.kind === "Preferred" && (
            <input
              required
              placeholder={"Preferred " + language}
              value={t.target}
              onChange={(e) => edit({ ...t, target: e.target.value })}
            />
          )}
          <input
            placeholder="Domain (optional)"
            value={t.domain}
            onChange={(e) => edit({ ...t, domain: e.target.value })}
          />
          <button className="solid">
            <Plus />
            Add
          </button>
        </form>
      )}
      {!rows.length && (
        <div className="card quiet">
          {history
            ? "Your translations will appear here."
            : tab === "terms"
              ? "Add preferred terms, protected names or translation rules above."
              : "Approve a translation in the editor to save it here."}
        </div>
      )}
      {rows
        .filter((r) =>
          JSON.stringify(r).toLowerCase().includes(q.toLowerCase()),
        )
        .map((r) => (
          <div className="card record" key={r.id}>
            <div>
              <small>
                {r.kind ||
                  (r.request
                    ? r.request.primary.language +
                      " → " +
                      (r.request.settings.target || "Albanian")
                    : "Approved")}{" "}
                {r.domain ||
                  (r.created &&
                    "· " + new Date(r.created + "Z").toLocaleString())}
              </small>
              <h4>{r.source || r.request?.primary.text}</h4>
              <p>{r.kind === "Preferred" ? r.target : r.translation}</p>
            </div>
            {history && (
              <button className="blue" onClick={() => open(r)}>
                Open <ArrowRight />
              </button>
            )}
            <button
              title="Delete"
              onClick={async () => {
                await api(tab + "/" + r.id, undefined, "DELETE");
                load();
              }}
            >
              <Trash2 />
            </button>
          </div>
        ))}
    </div>
  );
}
type Info = {
  name: string;
  fields: string[];
  fixed: boolean;
  key: string;
  count: number;
  preview: Record<string, string>;
};
type Column = { language: string; field: string; key: string; file: number };
type Job = {
  target: string;
  mode?: string;
  contextual?: number;
  pendingSentences: number;
  sentenceError?: string;
  pauseReason?: string;
  inference?: { model: string; seconds: number; cold: boolean };
  drafted: number;
  name: string;
  id: number;
  state: string;
  done: number;
  total: number;
  failed: number;
  error?: string;
};
export function Batch({ settings, notify }: Notify & { settings: Settings }) {
  const [docs, setDocs] = useState<Info[]>([]),
    [files, store] = useState<File[]>([]),
    [columns, set] = useState<Column[]>([]),
    [output, target] = useState(codeOf(settings.target)),
    [jobs, list] = useState<Job[]>([]),
    [useContext, setUseContext] = useState(false),
    [view, show] = useState<Job | null>(null),
    [working, wait] = useState(false);
  useEffect(() => target(codeOf(settings.target)), [settings.target]);
  function load() {
    api("jobs")
      .then(list)
      .catch((e) => notify(err(e)));
  }
  useEffect(() => {
    load();
    let timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, []);
  function form(items: File[]) {
    const data = new FormData();
    items.forEach((f) => data.append("files", f));
    return data;
  }
  const column = (d: Info, file: number, language: string) => ({
    language,
    file,
    key: d.key,
    field:
      d.fields.find(
        (f) =>
          f !== d.key &&
          [
            language.toLowerCase(),
            (
              { English: "en", Italian: "it", Spanish: "es" } as Record<
                string,
                string
              >
            )[language],
          ].includes(f.toLowerCase()),
      ) ||
      d.fields.find((f) => f !== d.key) ||
      "",
  });
  async function upload(items: File[]) {
    if (!items.length) return;
    wait(true);
    try {
      const info = await api<Info[]>("inspect", form(items));
      store(items);
      setDocs(info);
      set(
        info.map((d, i) =>
          column(d, i, ["English", "Italian", "Spanish"][i] || "French"),
        ),
      );
      target(codeOf(settings.target));
    } catch (e) {
      notify(err(e));
    } finally {
      wait(false);
    }
  }
  function patch(i: number, values: Partial<Column>) {
    set(columns.map((c, j) => (i === j ? { ...c, ...values } : c)));
  }
  const canUseContext =
    settings.mode === "Google GTX" && /\.srt$/i.test(docs[0]?.name || "");
  async function start() {
    const contextual = canUseContext && useContext;
    if (settings.mode === "Google GTX" && !allowGoogle(true, contextual))
      return;
    wait(true);
    try {
      const body = form(files);
      body.append(
        "mapping",
        JSON.stringify({
          primary: columns[0],
          secondary: columns.slice(1),
          output,
          contextual,
          settings,
        }),
      );
      await api("jobs", body);
      store([]);
      setDocs([]);
      set([]);
      load();
    } catch (e) {
      notify(err(e));
    } finally {
      wait(false);
    }
  }
  async function control(id: number, action: string) {
    const job = jobs.find((j) => j.id === id);
    if (
      action === "contextual" &&
      !window.confirm(
        "Create a separate copy using this job’s local judge? Google GTX will receive split primary sentences and up to one nearby cue on each side. Saved edits stay in place and the original job is unchanged.",
      )
    )
      return;
    if (
      ((action === "retry" && settings.mode === "Google GTX") ||
        (action === "resume" && job?.mode === "Google GTX")) &&
      !allowGoogle(true, !!job?.contextual)
    )
      return;
    try {
      if (action === "delete") await api("jobs/" + id, undefined, "DELETE");
      else
        await api(
          "jobs/" + id + "/" + action,
          ["retry", "verify"].includes(action) ? settings : null,
        );
      load();
    } catch (e) {
      notify(err(e));
    }
  }
  return (
    <div className="stack batch">
      <div className="card panel stack">
        <label
          className="upload"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            upload(Array.from(e.dataTransfer.files));
          }}
        >
          <UploadCloud size={28} />
          <strong>
            {working ? "Reading files…" : "Choose files or drop them here"}
          </strong>
          <p>
            TXT, CSV, XLSX, JSON, SRT or XLIFF · Select the primary file first
          </p>
          <input
            type="file"
            multiple
            hidden
            accept=".txt,.csv,.xlsx,.json,.srt,.xlf,.xliff"
            onChange={(e) => {
              upload(Array.from(e.target.files || []));
              e.target.value = "";
            }}
          />
        </label>
        {docs.length > 0 && (
          <>
            {docs.length > 1 && (
              <label>
                Primary file
                <select
                  value="0"
                  onChange={(e) => {
                    const i = Number(e.target.value);
                    upload([files[i], ...files.filter((_, j) => j !== i)]);
                  }}
                >
                  {docs.map((d, i) => (
                    <option key={i} value={i}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <div className="row">
              <h3>
                {docs[0].name} · {docs[0].count} entries
              </h3>
              <button
                onClick={() => {
                  store([]);
                  setDocs([]);
                  set([]);
                }}
              >
                <X />
              </button>
            </div>
            <p>
              Columns in one record are aligned. SRT tracks are matched by time,
              skipping uncertain matches. Other file pairs require unique IDs.
            </p>
            {columns.map((c, i) => {
              const d = docs[c.file];
              return (
                <div className="mapping" key={i}>
                  <span className="badge">
                    {i ? "Secondary " + i : "Primary"}
                  </span>
                  <Language
                    value={c.language}
                    change={(language) => patch(i, { language })}
                  />
                  {i > 0 && (
                    <select
                      aria-label="Source file"
                      value={c.file}
                      onChange={(e) =>
                        patch(
                          i,
                          column(
                            docs[+e.target.value],
                            +e.target.value,
                            c.language,
                          ),
                        )
                      }
                    >
                      {docs.map((a, j) => (
                        <option key={j} value={j}>
                          {a.name}
                        </option>
                      ))}
                    </select>
                  )}
                  <label>
                    Text field
                    <select
                      value={c.field}
                      onChange={(e) => patch(i, { field: e.target.value })}
                    >
                      {d.fields.map((f) => (
                        <option key={f}>{f}</option>
                      ))}
                    </select>
                  </label>
                  {(docs.length > 1 || !d.fixed) &&
                    !docs.every((x) => /\.srt$/i.test(x.name)) && (
                      <label>
                        ID field
                        <select
                          value={c.key}
                          onChange={(e) => patch(i, { key: e.target.value })}
                        >
                          <option value="">None</option>
                          {[...new Set([d.key, ...d.fields])]
                            .filter(Boolean)
                            .map((f) => (
                              <option key={f}>{f}</option>
                            ))}
                        </select>
                      </label>
                    )}
                  {i > 0 && (
                    <button
                      disabled={i === 1}
                      onClick={() => {
                        const next = [...columns];
                        [next[i], next[i - 1]] = [next[i - 1], next[i]];
                        set(next);
                      }}
                    >
                      Raise priority
                    </button>
                  )}
                  {i > 0 && (
                    <button
                      title="Remove"
                      onClick={() => set(columns.filter((_, j) => i !== j))}
                    >
                      <Trash2 />
                    </button>
                  )}
                  <p>{d.preview[c.field]}</p>
                </div>
              );
            })}
            {canUseContext && (
              <label className="row context-option">
                <input
                  type="checkbox"
                  checked={useContext}
                  onChange={(e) => setUseContext(e.target.checked)}
                />
                <span>
                  <strong>Contextual GTX</strong> · Translate split sentences
                  together as an extra option. Uses more Google requests and a
                  second local review.
                </span>
              </label>
            )}
            <div className="row">
              {!docs[0].fixed && (
                <>
                  <button
                    onClick={() =>
                      set([
                        ...columns,
                        column(
                          docs[0],
                          0,
                          columns.length === 1 ? "Italian" : "Spanish",
                        ),
                      ])
                    }
                  >
                    <Plus />
                    Add source field
                  </button>
                  <label>
                    {settings.target} output field
                    <input
                      list="fields"
                      value={output}
                      onChange={(e) => target(e.target.value)}
                    />
                  </label>
                  <datalist id="fields">
                    {docs[0].fields.map((f) => (
                      <option key={f}>{f}</option>
                    ))}
                  </datalist>
                </>
              )}
              <button
                className="solid"
                disabled={working || !settings.model}
                onClick={start}
              >
                Start translation <ArrowRight />
              </button>
            </div>
          </>
        )}
      </div>
      <h3>Batch jobs</h3>
      {!jobs.length && (
        <p>No jobs yet. Progress is saved locally after each entry.</p>
      )}
      {jobs.map((j) => (
        <div className="card panel stack" key={j.id}>
          <div className="row">
            <h3>
              <FileText />
              {j.name} <small>{j.target}</small>
              {j.mode === "Google GTX" && (
                <small>{j.contextual ? "Contextual GTX" : "Google GTX"}</small>
              )}
            </h3>
            <strong>
              {j.state} · {j.done}/{j.total} translated
            </strong>
          </div>
          <progress
            value={
              j.drafted && j.state !== "Finished"
                ? j.drafted + j.done + j.failed
                : j.done + j.failed
            }
            max={j.drafted && j.state !== "Finished" ? 2 * j.total : j.total}
          />
          {j.drafted > 0 && (
            <p>
              {j.drafted} drafts · {j.done} completed
            </p>
          )}
          {j.inference && (
            <p role="status">
              Waiting for {j.inference.model} · {j.inference.seconds}s
              {j.inference.cold &&
                " · Loading a model from disk can take several minutes."}
            </p>
          )}
          {j.pendingSentences > 0 && (
            <p>
              Contextual pass · {j.pendingSentences} split sentences remaining
            </p>
          )}
          {j.sentenceError && <p className="danger">{j.sentenceError}</p>}
          {j.pauseReason && <p role="status">{j.pauseReason}</p>}
          {!!j.failed && (
            <p className="danger">
              {j.failed} failed · {j.error}
            </p>
          )}
          <div className="actions">
            <button
              onClick={() => {
                show(j);
              }}
            >
              View entries
            </button>
            {j.state === "Running" ? (
              <button onClick={() => control(j.id, "cancel")}>Cancel</button>
            ) : j.state === "Stopping" ? (
              <p>Stopping after this entry…</p>
            ) : (
              <>
                {j.state === "Paused" && (
                  <button onClick={() => control(j.id, "resume")}>
                    Resume
                  </button>
                )}
                {j.state === "Finished" &&
                  j.mode === "Google GTX" &&
                  !j.contextual &&
                  !j.failed &&
                  /\.srt$/i.test(j.name) && (
                    <button onClick={() => control(j.id, "contextual")}>
                      Contextual copy
                    </button>
                  )}
                {j.state === "Finished" &&
                  /\.srt$/i.test(j.name) &&
                  settings.provider === "llama.cpp" &&
                  settings.mode !== "Google GTX" &&
                  settings.verifier &&
                  settings.verifier !== settings.model && (
                    <button onClick={() => control(j.id, "verify")}>
                      Verify a copy
                    </button>
                  )}
                {!!j.failed && (
                  <button
                    title="Retry using current settings"
                    onClick={() => control(j.id, "retry")}
                  >
                    Retry failed
                  </button>
                )}
                <button
                  title="Delete job"
                  onClick={() => control(j.id, "delete")}
                >
                  <Trash2 />
                </button>
              </>
            )}
            <span className="spacer" />
            <a href={"/api/jobs/" + j.id + "/export"}>
              <Download />
              Export {j.done < j.total ? "partial" : ""}
            </a>
          </div>
        </div>
      ))}
      {view && (
        <EntryReview
          job={jobs.find((j) => j.id === view.id) || view}
          close={() => show(null)}
        />
      )}
    </div>
  );
}
