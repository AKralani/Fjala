import { useState, useEffect, useRef } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  CheckCheck,
  ChevronDown,
  CircleHelp,
  Copy,
  Download,
  Ellipsis,
  Languages,
  Layers,
  LoaderCircle,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  TriangleAlert,
  X,
  BookCheck,
  ArrowLeftRight,
  Lightbulb,
  SpellCheck,
} from "lucide-react";
import {
  api,
  blank,
  Flag,
  Language,
  Select,
  codeOf,
  stylesFor,
  save,
  type Src,
  type Result,
  type Settings,
  type Note,
  type JobRequest,
} from "./common";

export const empty: Result = { translation: "", review: [] };
export const example = [
  blank(
    "English",
    "The doctor will call you tomorrow morning to discuss the test results. Please have your questions ready.",
  ),
  blank(
    "Italian",
    "La dottoressa La chiamerà domani mattina per discutere i risultati degli esami. La prego di preparare le Sue domande.",
  ),
  blank(
    "Spanish",
    "La doctora le llamará mañana por la mañana para hablar de los resultados de las pruebas. Por favor, tenga preparadas sus preguntas.",
  ),
];
export const sample: Result = {
  translation:
    "Mjekja do t’ju telefonojë nesër në mëngjes për të diskutuar rezultatet e analizave. Ju lutemi, përgatitini pyetjet tuaja paraprakisht.",
  review: [
    {
      type: "ambiguities",
      text: "“Doctor” is gender-neutral in English. “Dottoressa” and “doctora” suggest “mjekja”. Confirm the intended gender.",
    },
    {
      type: "alternatives",
      text: "“Ju lutemi” keeps the polite tone of both sources. For a more personal tone, use “Të lutem”.",
    },
  ],
};
const kinds: Record<string, [string, typeof CircleHelp]> = {
  ambiguities: ["Ambiguity", CircleHelp],
  conflicts: ["Source conflict", TriangleAlert],
  alternatives: ["Alternative", Lightbulb],
  grammar: ["Grammar", SpellCheck],
};
export function Candidates({
  result,
  language,
  choose,
  disabled = false,
}: {
  language: string;
  result: Result;
  choose: (index: number) => void;
  disabled?: boolean;
}) {
  if (!result.candidates) return null;
  const limited =
    new Set(
      result.candidates.filter((c) => c.eligible).map((c) => c.translation),
    ).size === 1;
  return (
    <div className="candidates">
      <strong>
        Google translations · {result.judge}
        {limited ? " · One distinct option" : ""}
      </strong>
      <div className="candidate-options">
        {result.candidates.map((c, i) => (
          <button
            type="button"
            key={i}
            disabled={disabled || !c.eligible}
            aria-pressed={(result.override ?? result.selected) === i}
            onClick={() => choose(i)}
          >
            <strong>
              <Flag lang={c.language} />
              {c.language}
            </strong>
            <small>{c.source}</small>
            <span lang={codeOf(language)}>{c.translation}</span>
            <small>
              {!c.eligible
                ? "Layout mismatch · reference only"
                : result.override === i
                  ? "Your choice"
                  : result.selected === i
                    ? result.flagged
                      ? "Model pick · review"
                      : "Model pick"
                    : "Use this version"}
            </small>
          </button>
        ))}
      </div>
    </div>
  );
}
export function Review({ notes }: { notes: Note[] }) {
  return (
    <div className="notes">
      {notes.map((n, i) => {
        const [name, Icon] = kinds[n.type] || kinds.grammar;
        return (
          <div className={"note " + n.type} key={i}>
            <span>
              <Icon size={18} />
            </span>
            <div>
              <strong>{name}</strong>
              <p>{n.text}</p>
            </div>
          </div>
        );
      })}
    </div>
  );
}
type Props = {
  sources: Src[];
  setSources: (a: Src[]) => void;
  settings: Settings;
  configure: (s: Partial<Settings>) => void;
  result: Result;
  setResult: (r: Result) => void;
  busy: boolean;
  run: (regenerate: boolean) => void;
  notify: (s: string) => void;
  exampleMode: boolean;
  edited: boolean;
  setEdited: (e: boolean) => void;
};
export function Editor({
  sources,
  setSources,
  settings,
  configure,
  result,
  setResult,
  busy,
  run,
  notify,
  exampleMode,
  edited,
  setEdited,
}: Props) {
  const [menu, setMenu] = useState(""),
    [approved, approve] = useState(false);
  const [primary, ...secondary] = sources;
  const req: JobRequest = { primary, secondary, settings };
  const { translation, review, memory } = result;
  useEffect(
    () => approve(false),
    [translation, sources, settings.style, settings.target],
  );
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const hide = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setMenu("");
    };
    document.addEventListener("mousedown", hide);
    return () => document.removeEventListener("mousedown", hide);
  }, []);
  function update(i: number, s: Partial<Src>) {
    setSources(sources.map((v, j) => (i === j ? { ...v, ...s } : v)));
  }
  function move(i: number, d: number) {
    const a = [...sources];
    [a[i], a[i + d]] = [a[i + d], a[i]];
    setSources(a);
    setMenu("");
  }
  function add() {
    setSources([
      ...sources,
      blank(
        [
          "Italian",
          "Spanish",
          "French",
          "German",
          "Portuguese",
          "Turkish",
        ].find((l) => !sources.some((s) => s.language === l)) || "French",
      ),
    ]);
    setTimeout(
      () =>
        document
          .querySelector<HTMLTextAreaElement>(".source:last-child textarea")
          ?.focus(),
      30,
    );
  }
  async function remember() {
    try {
      await api("memory", { request: req, translation });
      approve(true);
      notify("Saved to translation memory");
    } catch (e) {
      notify((e as Error).message);
    }
  }
  function exportAs(ext: string) {
    save(
      ext === "txt"
        ? translation
        : ext === "json"
          ? JSON.stringify(
              { source: primary.text, [codeOf(settings.target)]: translation },
              null,
              2,
            )
          : "source," +
            codeOf(settings.target) +
            "\r\n" +
            [primary.text, translation]
              .map((t) => '"' + t.replaceAll('"', '""') + '"')
              .join(","),
      ext,
      settings.target,
    );
    setMenu("");
  }
  return (
    <div className="columns">
      <section>
        <div className="sectionTitle">
          <h3>
            <Layers /> Source texts{" "}
            <small>{sources.filter((s) => s.enabled).length}</small>
          </h3>
          <button className="blue" onClick={add} disabled={busy}>
            <Plus /> Add source
          </button>
        </div>
        <div className="stack">
          {sources.map((s, i) => (
            <div
              key={i}
              className={"card source " + (!s.enabled ? "muted" : "")}
            >
              <div className="cardhead">
                <Language
                  value={s.language}
                  change={(language) => update(i, { language })}
                />
                <span className={"badge " + (!i ? "primary" : "")}>
                  {!i ? "Primary" : "Secondary " + i}
                </span>
                <span className="spacer" />
                {!i ? (
                  <button
                    title="Clear primary text"
                    onClick={() => update(i, { text: "" })}
                  >
                    <X />
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      className={"switch " + (s.enabled ? "on" : "")}
                      role="switch"
                      aria-label={"Use " + s.language}
                      aria-checked={s.enabled}
                      onClick={() => update(i, { enabled: !s.enabled })}
                    >
                      <span />
                    </button>
                    <div
                      className="relative"
                      ref={menu === String(i) ? menuRef : null}
                    >
                      <button
                        title="Source options"
                        onClick={() =>
                          setMenu(menu === String(i) ? "" : String(i))
                        }
                      >
                        <Ellipsis />
                      </button>
                      {menu === String(i) && (
                        <div className="popup card">
                          <button
                            disabled={i === 1}
                            onClick={() => move(i, -1)}
                          >
                            <ArrowUp /> Raise priority
                          </button>
                          <button
                            disabled={i === sources.length - 1}
                            onClick={() => move(i, 1)}
                          >
                            <ArrowDown /> Lower priority
                          </button>
                          <button
                            onClick={() => {
                              update(i, { text: "" });
                              setMenu("");
                            }}
                          >
                            <X />
                            Clear text
                          </button>
                          <button
                            className="danger"
                            onClick={() => {
                              setSources(sources.filter((_, j) => j !== i));
                              setMenu("");
                            }}
                          >
                            <Trash2 />
                            Remove source
                          </button>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
              <textarea
                dir="auto"
                aria-label={s.language + " source"}
                disabled={!s.enabled || busy}
                placeholder={
                  i
                    ? "Add the same text in " + s.language + "…"
                    : "Enter text to translate…"
                }
                value={s.text}
                onChange={(e) => update(i, { text: e.target.value })}
              />
              <div className="count">
                {s.text.length.toLocaleString()} characters
              </div>
            </div>
          ))}
        </div>
      </section>
      <section className="right">
        <div className="sectionTitle">
          <h3>
            <Languages /> Translation
          </h3>
          <button
            disabled={busy || !primary.text.trim()}
            onClick={() => run(true)}
          >
            <RefreshCw /> Regenerate
          </button>
        </div>
        <div className="card output">
          <div className="cardhead">
            <strong className="lang">
              <Flag lang={settings.target} /> {settings.target}
            </strong>
            <span className="badge primary">Target</span>
            <span className="spacer" />
            <Select
              disabled={busy}
              label={settings.target + " style"}
              value={settings.style}
              onChange={(style) => {
                configure({ style });
                if (translation)
                  notify("Translate again to apply the new style.");
              }}
              options={stylesFor(settings.target)}
            />
          </div>
          <textarea
            aria-label={settings.target + " translation"}
            lang={codeOf(settings.target)}
            dir="auto"
            placeholder={
              "Your " + settings.target + " translation will appear here…"
            }
            value={translation}
            disabled={busy}
            onChange={(e) => {
              setResult({ ...result, translation: e.target.value });
              setEdited(true);
            }}
          />
          <div className="count">
            {busy ? (
              <span className="busy">
                <LoaderCircle className="spin" />{" "}
                {settings.mode === "Google GTX"
                  ? "Comparing Google translations…"
                  : "Translating locally…"}
              </span>
            ) : memory && !edited ? (
              <span className="green">From memory</span>
            ) : edited ? (
              <span>Edited</span>
            ) : null}
            <span className="spacer" />
            {translation.length.toLocaleString()} characters
          </div>
          <div className="actions">
            <button
              disabled={!translation || busy}
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(translation);
                  notify("Translation copied");
                } catch {
                  notify(
                    "Clipboard unavailable. Select the translation and copy manually.",
                  );
                }
              }}
            >
              <Copy /> Copy
            </button>
            <div className="relative" ref={menu === "export" ? menuRef : null}>
              <button
                disabled={!translation || busy}
                onClick={() => setMenu(menu === "export" ? "" : "export")}
              >
                <Download /> Export <ChevronDown size={13} />
              </button>
              {menu === "export" && (
                <div className="popup card">
                  {["txt", "csv", "json"].map((e) => (
                    <button key={e} onClick={() => exportAs(e)}>
                      {e.toUpperCase()}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <span className="spacer" />
            <button
              className="approve"
              disabled={
                busy || !translation.trim() || !primary.text.trim() || approved
              }
              onClick={remember}
            >
              {approved ? <CheckCheck /> : <BookCheck />}
              {approved ? "Approved" : "Approve"}
            </button>
          </div>
        </div>
        <div className="card review">
          <Candidates
            result={result}
            language={settings.target}
            disabled={busy}
            choose={(i) => {
              if (edited && !window.confirm("Replace your edited translation?"))
                return;
              setResult({
                ...result,
                translation: result.candidates![i].translation,
                override: i,
                review: [],
              });
              setEdited(true);
            }}
          />
          <div className="cardhead">
            <h3>
              <ShieldCheck />
              Translation review
            </h3>
            {review.length > 0 && <small>{review.length}</small>}
            <span className="spacer" />
            {exampleMode && !edited && (
              <span className="exampleLabel">Example</span>
            )}
          </div>
          {busy ? (
            <div className="quiet">
              <Sparkles />
              Applying source context and terminology…
            </div>
          ) : review.length ? (
            <Review notes={review} />
          ) : (
            <div className="quiet">
              {translation ? (
                <>
                  <Check />
                  No issues flagged. Check the wording before approval.
                </>
              ) : (
                <>
                  <ArrowLeftRight />
                  Ambiguities, conflicts and alternatives will appear here.
                </>
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
