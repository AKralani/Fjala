import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Languages,
  Files,
  BookOpen,
  History as Clock,
  Settings as Gear,
  Moon,
  Sun,
  Trash2,
  FileText,
  Zap,
  Scale,
  Sparkles,
  ArrowRight,
  Cpu,
  HardDrive,
  Server,
  SlidersHorizontal,
  RefreshCw,
  X,
  LoaderCircle,
  Globe2,
} from "lucide-react";
import {
  api,
  allowGoogle,
  targets,
  stylesFor,
  Flag,
  urls,
  defaults,
  blank,
  useLocal,
  Modal,
  Select,
  type History,
  type Result,
  type Src,
  type Settings,
} from "./common";
import { Editor, sample, example, empty } from "./Editor";
import { Library, Batch } from "./Library";
import { ModelManager } from "./ModelManager";
import "@fontsource-variable/inter";
import "./style.css";
import "./entry-review.css";
import "./models.css";

const pages = ["Translator", "Batch", "Glossary", "History", "Models"];
const modes = ["Fast", "Balanced", "High quality", "Google GTX"];
const descriptions = [
  "Translate once with all active sources",
  "Translate, then verify meaning and grammar",
  "Analyze sources, translate, then refine",
  "Send each active source to Google and choose a candidate locally",
];
const initial = {
  sources: example,
  result: sample,
  exampleMode: true,
  edited: false,
};
function App() {
  const [dark, theme] = useLocal("fjala-theme", false),
    [saved, set] = useLocal("fjala-settings", defaults);
  const s = { ...defaults, ...saved };
  const [draft, change] = useLocal("fjala-draft", initial);
  const { sources, result, exampleMode, edited } = draft;
  const [page, go] = useState(0),
    [busy, wait] = useState(false),
    [modal, show] = useState(false),
    [models, list] = useState<string[]>([]),
    [status, connect] = useState("Checking"),
    [msg, tell] = useState(""),
    [attempt, refresh] = useState(0);
  const timeout = useRef<number>(0);
  const [judge, setJudge] = useState("");
  const initialJudge = useRef(true);
  const [limits, setLimits] = useState<Record<string, number>>({});
  const bundled =
    s.provider === "llama.cpp" &&
    s.url
      .trim()
      .replace(/\/$/, "")
      .replace("://localhost:", "://127.0.0.1:") === urls["llama.cpp"];
  function notify(m: string) {
    tell(m);
    clearTimeout(timeout.current);
    timeout.current = window.setTimeout(() => tell(""), 5000);
  }
  function configure(part: Partial<Settings>) {
    const limit = bundled && part.model && limits[part.model];
    set((prev) => ({ ...prev, ...part, ...(limit ? { context: limit } : {}) }));
  }
  function changeTarget(target: string) {
    if (target === s.target || busy) return;
    if (
      edited &&
      !window.confirm(
        "Changing the target clears your edited translation. Continue?",
      )
    )
      return;
    configure({
      target,
      style: stylesFor(target).includes(s.style) ? s.style : "Standard",
    });
    update({ result: empty, edited: false, exampleMode: false });
  }
  function update(p: Partial<typeof initial>) {
    change((prev) => ({ ...prev, ...p }));
  }
  function setSources(next: Src[]) {
    if (busy) return;
    if (
      next[0].text !== sources[0].text &&
      sources[0].text === example[0].text
    ) {
      next = next.map((item, i) =>
        i && example.some((e) => e.text === item.text)
          ? { ...item, text: "" }
          : item,
      );
    }
    if (
      edited &&
      result.translation &&
      !window.confirm(
        "Changing the sources clears your edited translation. Continue?",
      )
    )
      return;
    update({ sources: next, result: empty, edited: false, exampleMode: false });
  }
  function open(h: History) {
    if (
      busy ||
      (edited &&
        !window.confirm("Replace the edited draft with this history entry?"))
    )
      return;
    change({
      sources: [h.request.primary, ...h.request.secondary],
      result: h,
      edited: false,
      exampleMode: false,
    });
    configure({
      target: h.request.settings.target || "Albanian",
      style: h.request.settings.style,
      mode: h.request.settings.mode,
    });
    go(0);
  }
  useEffect(() => {
    let current = true;
    connect("Checking");
    list([]);
    setJudge("");
    setLimits({});
    const id = setTimeout(
      () =>
        Promise.all([
          api<string[]>("models", s),
          bundled
            ? api<{
                default: string;
                managed: boolean;
                models: { name: string; context: number }[];
              }>("manager").catch(() => null)
            : null,
        ])
          .then(([a, manager]) => {
            if (!current) return;
            const preferred =
              manager?.managed && a.includes(manager.default)
                ? manager.default
                : "";
            const contexts: Record<string, number> = manager?.managed
              ? Object.fromEntries(
                  manager.models.map((m) => [m.name, m.context]),
                )
              : {};
            setLimits(contexts);
            setJudge(preferred);
            list(a);
            connect(a.length ? "Connected" : "No models");
            const applyDefault = initialJudge.current && !!preferred;
            if (applyDefault) initialJudge.current = false;
            set((prev) => {
              const model =
                manager?.managed &&
                (!a.includes(prev.model) ||
                  (applyDefault && prev.mode === "Google GTX"))
                  ? (prev.mode === "Google GTX" && preferred) || a[0] || ""
                  : prev.model || a[0] || "";
              return {
                ...prev,
                model,
                context: contexts[model] ?? prev.context,
                verifier:
                  manager?.managed && !a.includes(prev.verifier)
                    ? ""
                    : prev.verifier,
              };
            });
          })
          .catch(() => {
            if (current) connect("Offline");
          }),
      300,
    );
    return () => {
      clearTimeout(id);
      current = false;
    };
  }, [s.provider, s.url, attempt]);
  async function run(regenerate = false) {
    if (busy || !sources[0].text.trim()) return;
    if (
      edited &&
      result.translation &&
      !window.confirm("Replace your edited translation with a new result?")
    )
      return;
    if (!s.model) {
      show(true);
      notify("Choose a local translation model");
      return;
    }
    if (s.mode === "Google GTX" && !allowGoogle()) return;
    wait(true);
    try {
      const res = await api<Result>("translate", {
        primary: sources[0],
        secondary: sources.slice(1),
        settings: s,
        regenerate,
      });
      update({ result: res, exampleMode: false, edited: false });
      connect("Connected");
    } catch (e) {
      notify((e as Error).message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        !modal &&
        page === 0 &&
        e.key === "Enter" &&
        (e.ctrlKey || e.metaKey)
      ) {
        e.preventDefault();
        run();
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  const provider = (v: string) =>
    configure({ provider: v, url: urls[v], model: "", verifier: "" });
  const fields = {
    temperature: "Temperature",
    context: "Context length",
    tokens: "Max output tokens",
    top_p: "Top P",
    top_k: "Top K",
  };
  return (
    <div className={dark ? "app dark" : "app"}>
      <header>
        <div className="nav">
          <div className="brand">
            <img src="/fjala.svg" alt="" />
            Fjala
          </div>
          <nav>
            {[Languages, Files, BookOpen, Clock, HardDrive].map((Icon, i) => (
              <button
                key={i}
                className={page === i ? "selected" : ""}
                onClick={() => go(i)}
              >
                <Icon />
                {pages[i]}
              </button>
            ))}
          </nav>
          <div className="utilities">
            <button
              className="status"
              onClick={() => show(true)}
              title={status + " · " + s.url}
            >
              <i className={status === "Connected" ? "online" : ""} />
              {status === "Connected"
                ? s.mode === "Google GTX"
                  ? "Hybrid"
                  : "Local AI"
                : status}
            </button>
            <b />
            <button
              aria-label="Toggle dark theme"
              title="Toggle theme"
              onClick={() => theme(!dark)}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            <button
              aria-label="Settings"
              title="Settings"
              onClick={() => show(true)}
            >
              <Gear />
            </button>
          </div>
        </div>
      </header>
      <main>
        <div className="heading">
          <h1>
            {
              [
                "Multi-source translation",
                "Batch translation",
                "Glossary & memory",
                "Translation history",
                "Model manager",
              ][page]
            }
          </h1>
          {page <= 2 && (
            <div className="target-picker">
              <span>Translate to</span>
              <Select
                label="Target language"
                value={s.target}
                options={targets}
                onChange={changeTarget}
                disabled={busy}
              >
                <Flag lang={s.target} />
              </Select>
            </div>
          )}
          {!page && (
            <div className="tools">
              <button
                disabled={busy}
                onClick={() => {
                  if (
                    !edited ||
                    window.confirm(
                      "Replace your edited draft with the example?",
                    )
                  )
                    change(
                      s.target === "Albanian"
                        ? initial
                        : { ...initial, exampleMode: false, result: empty },
                    );
                }}
              >
                <FileText />
                Load example
              </button>
              <b />
              <button
                disabled={busy}
                onClick={() =>
                  setSources([
                    blank("English"),
                    blank("Italian"),
                    blank("Spanish"),
                  ])
                }
              >
                <Trash2 />
                Clear all
              </button>
            </div>
          )}
        </div>
        {page < 2 && (
          <div className="toolbar card">
            <Select
              label="AI provider"
              disabled={busy}
              options={Object.keys(urls)}
              value={s.provider}
              onChange={provider}
            >
              <Server />
            </Select>
            <b />
            <Select
              label="Choose model"
              disabled={busy}
              options={[...new Set([...models, s.model].filter(Boolean))]}
              value={s.model}
              onChange={(model) => configure({ model })}
            >
              <Cpu />
            </Select>
            <button title="Inference settings" onClick={() => show(true)}>
              <SlidersHorizontal />
            </button>
            <span className="spacer" />
            <div className="modes">
              {[Zap, Scale, Sparkles, Globe2].map((I, i) => (
                <button
                  key={i}
                  disabled={busy}
                  title={descriptions[i]}
                  className={s.mode === modes[i] ? "active" : ""}
                  onClick={() =>
                    configure({
                      mode: modes[i],
                      model:
                        modes[i] === "Google GTX" &&
                        s.mode !== "Google GTX" &&
                        bundled &&
                        judge
                          ? judge
                          : s.model,
                    })
                  }
                >
                  <I />
                  {modes[i]}
                </button>
              ))}
            </div>
            {!page ? (
              <button
                className="solid translate"
                title="Translate (Ctrl + Enter)"
                disabled={busy || !sources[0].text.trim()}
                onClick={() => run()}
              >
                {busy ? (
                  <>
                    <LoaderCircle className="spin" /> Translating
                  </>
                ) : (
                  <>
                    Translate <ArrowRight />
                  </>
                )}
              </button>
            ) : (
              <Select
                label="Style"
                value={s.style}
                options={stylesFor(s.target)}
                onChange={(style) => configure({ style })}
              />
            )}
            {busy && <div className="progress" />}
          </div>
        )}
        {page < 2 && s.mode === "Google GTX" && (
          <div className="gtx-info">
            <Globe2 size={17} />
            <span>
              Google translates each active source online.{" "}
              {s.model || "Your local model"} chooses an existing translation.
              Unofficial service · limits may apply.
            </span>
          </div>
        )}
        {page === 0 ? (
          <Editor
            {...{
              settings: s,
              sources,
              setSources,
              result,
              configure,
              busy,
              run,
              notify,
              exampleMode,
              edited,
            }}
            setEdited={(edited) => update({ edited })}
            setResult={(result) => update({ result })}
          />
        ) : page === 1 ? (
          <Batch settings={s} notify={notify} />
        ) : page === 4 ? (
          <ModelManager
            notify={notify}
            refresh={(preferred?: string, context?: number) => {
              if (preferred)
                configure({
                  model: preferred,
                  provider: "llama.cpp",
                  url: urls["llama.cpp"],
                  verifier: "",
                  ...(context ? { context } : {}),
                });
              refresh((v) => v + 1);
            }}
          />
        ) : (
          <Library
            key={page + s.target}
            language={s.target}
            history={page === 3}
            open={open}
            notify={notify}
          />
        )}
      </main>
      {modal && (
        <Modal title="Local AI settings" close={() => show(false)}>
          <div className="form">
            <div className="row">
              <Select
                label="Provider"
                options={Object.keys(urls)}
                value={s.provider}
                onChange={provider}
              />
              <button onClick={() => refresh(attempt + 1)}>
                <RefreshCw />
                {status} · Refresh
              </button>
            </div>
            <label>
              Local endpoint
              <input
                value={s.url}
                onChange={(e) =>
                  configure({ url: e.target.value, model: "", verifier: "" })
                }
              />
            </label>
            <p>
              Only loopback endpoints are accepted. Use a local-only runtime
              with cloud features disabled.
            </p>
            <datalist id="models">
              {models.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </datalist>
            <label>
              {s.mode === "Google GTX"
                ? "Local selection model"
                : "Translation model"}
              <input
                list="models"
                placeholder="Select or type the installed model ID"
                value={s.model}
                onChange={(e) => configure({ model: e.target.value })}
              />
            </label>
            <label>
              Verification model
              <input
                disabled={s.mode === "Google GTX"}
                list="models"
                placeholder={
                  s.mode === "Google GTX"
                    ? "Unused in Google GTX mode"
                    : "Same as translation model"
                }
                value={s.verifier}
                onChange={(e) => configure({ verifier: e.target.value })}
              />
            </label>
            {s.provider === "llama.cpp" &&
              models.includes("Qwen3.5-9B") &&
              models.includes("Hy-MT3-7B") && (
                <div className="row">
                  <button
                    className="blue"
                    onClick={() =>
                      configure({
                        model: "Hy-MT3-7B",
                        verifier: "Qwen3.5-9B",
                        mode: "Balanced",
                        context: 4096,
                        tokens: 1024,
                      })
                    }
                  >
                    Use Hy-MT3 + Qwen verification
                  </button>
                  <button onClick={() => configure({ verifier: "" })}>
                    Same model
                  </button>
                </div>
              )}
            <div className="twocol">
              {(Object.keys(fields) as (keyof typeof fields)[]).map(
                (k) =>
                  (k !== "top_k" ||
                    ["llama.cpp", "Ollama"].includes(s.provider)) && (
                    <label key={k}>
                      {fields[k]}
                      <input
                        type="number"
                        min="0"
                        disabled={k === "context" && !!limits[s.model]}
                        step={k === "top_p" || k === "temperature" ? 0.05 : 1}
                        value={s[k]}
                        onChange={(e) =>
                          configure({ [k]: Number(e.target.value) })
                        }
                      />
                    </label>
                  ),
              )}
            </div>
            <p>
              {limits[s.model]
                ? "Change the context length under Models → Memory settings."
                : "Match the loaded context on non-Ollama servers."}
            </p>
            <label className="checkbox">
              <input
                type="checkbox"
                checked={s.reuse}
                onChange={(e) => configure({ reuse: e.target.checked })}
              />
              Reuse approved translations
            </label>
            <div className="row">
              <button
                onClick={() =>
                  configure({
                    temperature: /hy-?mt/i.test(s.model)
                      ? 0.7
                      : /index/i.test(s.model)
                        ? 0
                        : 0.15,
                    context: limits[s.model] ?? 4096,
                    tokens: 1024,
                    top_k: 20,
                    top_p: /hy-?mt/i.test(s.model) ? 0.6 : 0.9,
                  })
                }
              >
                Use model preset
              </button>
              <button className="solid" onClick={() => show(false)}>
                Done
              </button>
            </div>
          </div>
        </Modal>
      )}
      {msg && (
        <div className="toast" role="status">
          {msg}
          <button onClick={() => tell("")}>
            <X />
          </button>
        </div>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
