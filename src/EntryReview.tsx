import { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  RotateCcw,
  Search,
} from "lucide-react";
import { api, Flag, codeOf, Modal, type Result } from "./common";
import {
  adjacent,
  assess,
  cueChecks,
  priorities,
  type Entry,
} from "./cueChecks";

type Job = {
  target: string;
  id: number;
  name: string;
  total: number;
  done: number;
  failed: number;
  state: string;
  mode?: string;
  pendingSentences?: number;
};
type Draft = { text: string; expected: string };
const pageSize = 25;
const pick = (r: Result) => r.candidates?.[r.selected ?? -1];
const tests = {
  "LLM unsure": (r: Result) => !!r.flagged,
  "Non-primary": (r: Result) => (r.selected ?? 0) > 0 && !pick(r)?.contextual,
  Contextual: (r: Result) => !!r.contextGroup,
  Warnings: (r: Result) => !!r.review.length,
  "Cue checks": (_r: Result, notes: string[]) => notes.length > 0,
  Edited: (r: Result) => !!r.beforeEdit || r.override !== undefined,
};
type Filter = keyof typeof tests;
const filters = Object.keys(tests) as Filter[];
const normalize = (s: string) => s.replace(/\r\n?/g, "\n");

export function EntryReview({ job, close }: { job: Job; close: () => void }) {
  const [rows, setRows] = useState<Entry[]>([]);
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [loading, load] = useState(true);
  const [saving, busy] = useState(false);
  const [error, fail] = useState("");
  const [query, search] = useState("");
  const [active, toggle] = useState<Filter[]>([]);
  const [language, chooseLanguage] = useState("");
  const [priority, setPriority] = useState("");
  const [category, setCategory] = useState("");
  const [analyzing, setAnalyzing] = useState("");
  const stop = useRef(false);
  const [page, go] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const revision = useRef(0);
  const pending = Object.keys(drafts).length;
  const path = "jobs/" + job.id + "/entries";

  useEffect(() => {
    let live = true;
    const current = revision.current;
    async function refresh() {
      const all: Entry[] = [];
      while (all.length < job.total) {
        const next = await api<Entry[]>(
          path + "?limit=2000&offset=" + all.length,
        );
        if (!live || revision.current !== current) return;
        if (!next.length) break;
        all.push(...next);
      }
      setRows(all);
      load(false);
    }
    refresh().catch((e) => {
      if (live) {
        fail(e.message);
        load(false);
      }
    });
    return () => {
      live = false;
    };
  }, [path, job.total, job.done, job.failed, job.state, job.pendingSentences]);
  useEffect(() => {
    if (!pending) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [pending]);

  const subtitle = /\.srt$/i.test(job.name);
  const reviewed = useMemo(
    () =>
      rows.map((e, i) => {
        const notes = subtitle
          ? cueChecks(e, rows[i - 1], rows[i + 1], job.target)
          : [];
        return { ...e, position: i, notes, ...assess(e, notes, job.target) };
      }),
    [rows, subtitle, job.target],
  );
  const levels = useMemo(
    () =>
      priorities.map(
        (p) => reviewed.filter((e) => e.result && e.priority === p).length,
      ),
    [reviewed],
  );
  const reasons = useMemo(() => {
    const counts = new Map<string, number>();
    for (const e of reviewed)
      for (const category of e.categories)
        counts.set(category, (counts.get(category) || 0) + 1);
    return [...counts].sort((a, b) => b[1] - a[1]);
  }, [reviewed]);
  const counts = useMemo(
    () =>
      filters.map(
        (f) =>
          reviewed.filter((e) => e.result && tests[f](e.result, e.notes))
            .length,
      ),
    [reviewed],
  );
  const langs = useMemo(
    () =>
      Array.from(
        new Set(
          rows.flatMap((e) => (e.result ? pick(e.result)?.language || [] : [])),
        ),
      ),
    [rows],
  );
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matches = reviewed.filter((e) => {
      const r = e.result;
      if (
        priority &&
        (!r ||
          (priority === "open"
            ? !["Likely issue", "Check"].includes(e.priority)
            : priority !== e.priority))
      )
        return false;
      if (category && !e.categories.includes(category)) return false;
      if (active.some((f) => !r || !tests[f](r, e.notes))) return false;
      if (language && (!r || pick(r)?.language !== language)) return false;
      if (!q) return true;
      if (q.startsWith("#")) return String(e.cue || e.index + 1) === q.slice(1);
      return [
        e.source,
        r?.translation,
        r?.diagnosis?.reason,
        ...e.issues.map((s) => s.detail),
        ...(r?.candidates || []).flatMap((c) => [c.source, c.translation]),
      ].some((s) => s?.toLowerCase().includes(q));
    });
    if (priority === "open")
      matches.sort(
        (a, b) =>
          priorities.indexOf(a.priority) - priorities.indexOf(b.priority),
      );
    return matches;
  }, [reviewed, query, active, language, priority, category]);
  const current = Math.min(
    page,
    Math.max(0, Math.ceil(filtered.length / pageSize) - 1),
  );
  const start = current * pageSize;
  const hybrid = job.mode === "Google GTX" || langs.length > 0;
  const hasContext = rows.some((e) => e.result?.contextGroup);
  const pageRows = filtered.slice(start, start + pageSize);
  const toAnalyze = pageRows.filter(
    (e) =>
      e.result && !e.result.reviewed && !e.result.diagnosis && !drafts[e.index],
  );
  const local = job.mode === "Google GTX" && subtitle;
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = 0;
  }, [current, active, language, query, priority, category]);
  function reset() {
    toggle([]);
    search("");
    chooseLanguage("");
    setPriority("");
    setCategory("");
    go(0);
  }
  async function review(
    entries: Entry[],
    action: "analyze" | "reviewed" | "reopen",
  ) {
    if (saving || !entries.length) return;
    busy(true);
    fail("");
    stop.current = false;
    try {
      for (let n = 0; n < entries.length && !stop.current; n += 4) {
        const group = entries.slice(n, n + 4);
        if (action === "analyze") setAnalyzing(n + " / " + entries.length);
        const saved = await api<Record<number, Result>>(path + "/review", {
          action,
          entries: group.map((e) => ({
            index: e.index,
            expected: e.result!.translation,
          })),
        });
        revision.current++;
        setRows((old) =>
          old.map((e) =>
            saved[e.index] ? { ...e, result: saved[e.index] } : e,
          ),
        );
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      busy(false);
      setAnalyzing("");
    }
  }
  function change(e: Entry, text: string) {
    const saved = e.result!.translation;
    setDrafts((old) => {
      const copy = { ...old };
      if (normalize(text) === normalize(saved)) delete copy[e.index];
      else copy[e.index] = { text, expected: old[e.index]?.expected ?? saved };
      return copy;
    });
  }
  function stageSentence(position: number) {
    const group = rows[position].result!.contextGroup!;
    let start = position;
    while (
      start > 0 &&
      rows[start - 1].result?.contextGroup?.source === group.source &&
      rows[start - 1].result?.contextGroup?.cues[0] === group.cues[0]
    )
      start--;
    const linked = rows.slice(start, start + group.cues.length);
    if (
      linked.length !== group.cues.length ||
      linked.some(
        (row, k) =>
          row.cue !== group.cues[k] ||
          row.result?.contextGroup?.source !== group.source ||
          !row.result.candidates?.at(-1)?.contextual,
      )
    ) {
      fail("Reopen the job to load the complete sentence.");
      return;
    }
    if (
      !window.confirm(
        "Prepare edits for cues " +
          group.cues.join(", ") +
          "? This includes hidden rows and replaces their drafts. Choose Save all edits to apply the entire sentence.",
      )
    )
      return;
    for (const row of linked)
      change(row, row.result!.candidates!.at(-1)!.translation);
  }
  async function commit(indices: number[], choice?: number, restore = false) {
    if (saving || !indices.length) return;
    const i = indices[0];
    const r = rows.find((e) => e.index === i)?.result;
    if (!r) return;
    if (
      choice !== undefined &&
      (drafts[i] || r.beforeEdit) &&
      !window.confirm("Replace your custom wording with this candidate?")
    )
      return;
    if (
      restore &&
      !window.confirm("Restore the selected wording before your edits?")
    )
      return;
    busy(true);
    fail("");
    try {
      const saved: Record<number, Result> =
        choice !== undefined
          ? { [i]: await api(path + "/" + i + "/select/" + choice, {}) }
          : await api(
              path + "/edit",
              indices.map((index) =>
                restore
                  ? { index, expected: r.translation, text: null }
                  : { index, ...drafts[index] },
              ),
            );
      revision.current++;
      setRows((old) =>
        old.map((e) => (saved[e.index] ? { ...e, result: saved[e.index] } : e)),
      );
      setDrafts((old) => {
        const copy = { ...old };
        for (const index of indices) delete copy[index];
        return copy;
      });
    } catch (e) {
      fail((e as Error).message);
    } finally {
      busy(false);
    }
  }
  function dismiss() {
    if (
      !saving &&
      (!pending || window.confirm("Close and discard unsaved edits?"))
    )
      close();
  }
  return (
    <Modal title={job.name} close={dismiss}>
      <div className="entry-browser">
        <div className="review-tools">
          <div className="review-filters">
            <button
              aria-pressed={
                !active.length && !query && !language && !priority && !category
              }
              onClick={reset}
            >
              All entries <span>{rows.length}</span>
            </button>
            {filters.map(
              (f, i) =>
                (hybrid || (f !== "LLM unsure" && f !== "Non-primary")) &&
                (subtitle || f !== "Cue checks") &&
                (hasContext || f !== "Contextual") && (
                  <button
                    key={f}
                    aria-pressed={active.includes(f)}
                    onClick={() => {
                      toggle(
                        active.includes(f)
                          ? active.filter((a) => a !== f)
                          : [...active, f],
                      );
                      go(0);
                    }}
                  >
                    {f} <span>{counts[i]}</span>
                  </button>
                ),
            )}
          </div>
          {hybrid && (
            <select
              aria-label="LLM selected language"
              value={language}
              onChange={(e) => {
                chooseLanguage(e.target.value);
                go(0);
              }}
            >
              <option value="">All LLM picks</option>
              {langs.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
          )}
          <label className="review-search">
            <Search size={15} />
            <input
              type="search"
              placeholder="Find text or #cue"
              aria-label="Find text or cue number"
              value={query}
              onChange={(e) => {
                search(e.target.value);
                go(0);
              }}
            />
          </label>
          <div className="review-queue">
            <button
              className="queue-toggle"
              aria-pressed={priority === "open"}
              onClick={() => {
                setPriority(priority === "open" ? "" : "open");
                go(0);
              }}
            >
              Needs review · {levels[0] + levels[1]}
            </button>
            <select
              aria-label="Review priority"
              value={priority}
              onChange={(e) => {
                setPriority(e.target.value);
                go(0);
              }}
            >
              <option value="">All priorities</option>
              <option value="open">
                Needs review · {levels[0] + levels[1]}
              </option>
              {priorities.map((p, i) => (
                <option key={p} value={p}>
                  {p} · {levels[i]}
                </option>
              ))}
            </select>
            <select
              aria-label="Issue type"
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                go(0);
              }}
            >
              <option value="">All issue types</option>
              {category && !reasons.some(([key]) => key === category) && (
                <option value={category}>{category} · 0</option>
              )}
              {reasons.map(([key, n]) => (
                <option key={key} value={key}>
                  {key} · {n}
                </option>
              ))}
            </select>
            <span className="spacer" />
            {local &&
              (analyzing ? (
                <button
                  onClick={() => {
                    stop.current = true;
                  }}
                >
                  Analyzing {analyzing} · Stop after group
                </button>
              ) : (
                <button
                  className="blue"
                  disabled={saving || !toAnalyze.length}
                  title="Ask the job’s local model to check unreviewed, saved lines on this page. No text will change."
                  onClick={() => review(toAnalyze, "analyze")}
                >
                  Analyze page locally ({toAnalyze.length})
                </button>
              ))}
          </div>
        </div>
        <div className="review-help">
          {priority === "open"
            ? "Likely issues first, then lines to check. Hints and reviewed lines are hidden. "
            : active.includes("Contextual")
              ? "Entries with a contextual option. Select Contextual in All LLM picks to see only model selections. "
              : active.includes("Cue checks")
                ? "Cue checks use the saved wording and update after saving. "
                : hybrid && "LLM filters use the original pick. "}
          {active.length > 1 &&
            "Showing entries that match all active filters. "}
          Edit the final translation and press Ctrl+Enter to save a row.
        </div>
        {error && (
          <div role="alert" className="danger">
            {error}
          </div>
        )}
        <div className="review-scroll" ref={scroller}>
          {loading ? (
            <p>Loading entries…</p>
          ) : !filtered.length ? (
            <div className="row">
              <p>No matching entries</p>
              <button onClick={reset}>Clear filters</button>
            </div>
          ) : (
            pageRows.map((e) => {
              const r = e.result,
                index = e.index,
                cue = e.cue || index + 1,
                draft = drafts[index];
              const cols = r?.candidates || [];
              const nearby = subtitle
                ? [rows[e.position - 1], rows[e.position + 1]].filter((o) =>
                    adjacent(e, o),
                  )
                : [];
              return (
                <article key={index} className="cue">
                  <div className="cue-heading">
                    <strong>#{cue}</strong>
                    {r && e.priority !== "No alert" && (
                      <small className="priority" data-level={e.priority}>
                        {e.priority}
                      </small>
                    )}
                    {r?.flagged && <small className="unsure">LLM unsure</small>}
                    {r && pick(r) && <small>LLM · {pick(r)!.language}</small>}
                    {r && (r.beforeEdit || r.override !== undefined) && (
                      <small>Edited</small>
                    )}
                    {r?.memory && <small>From memory</small>}
                    {draft && <small className="unsure">Unsaved</small>}
                    <span className="spacer" />
                    {local && r && !r.reviewed && (
                      <button
                        disabled={saving || !!draft}
                        onClick={() => review([e], "analyze")}
                      >
                        {r.diagnosis ? "Recheck locally" : "Analyze locally"}
                      </button>
                    )}
                    {r && (
                      <button
                        disabled={saving || !!draft}
                        onClick={() =>
                          review([e], r.reviewed ? "reopen" : "reviewed")
                        }
                      >
                        {r.reviewed ? (
                          "Reopen"
                        ) : (
                          <>
                            <Check size={14} />
                            Mark reviewed
                          </>
                        )}
                      </button>
                    )}
                  </div>
                  {r && (e.issues.length > 0 || r.diagnosis) && (
                    <details
                      className="review-explanation"
                      open={!r.reviewed && e.priority !== "Hint"}
                    >
                      <summary>
                        {e.issues.length
                          ? [...new Set(e.issues.map((s) => s.category))].join(
                              " · ",
                            )
                          : "Local review"}
                        {r.diagnosis && <span> · {r.diagnosis.model}</span>}
                      </summary>
                      {e.issues.map((issue, k) => (
                        <p key={k}>{issue.detail}</p>
                      ))}
                      {r.diagnosis?.verdict === "ok" && (
                        <p>{r.diagnosis.reason}</p>
                      )}
                      {r.diagnosis?.suggestion && (
                        <div className="review-suggestion">
                          <span lang={codeOf(job.target)} dir="auto">
                            {r.diagnosis.suggestion}
                          </span>
                          <button
                            disabled={saving || !!draft}
                            onClick={() => change(e, r.diagnosis!.suggestion)}
                          >
                            Use as draft
                          </button>
                        </div>
                      )}
                    </details>
                  )}
                  {r?.contextGroup && (
                    <div className="cue-sentence">
                      <div>
                        <strong>
                          Full sentence · #{r.contextGroup.cues.join("–")}
                        </strong>
                        {r.contextGroup.manual && (
                          <small className="unsure">Manual review</small>
                        )}
                        <span>{r.contextGroup.source}</span>
                        <span lang={codeOf(job.target)} dir="auto">
                          {r.contextGroup.translation}
                        </span>
                      </div>
                      <button
                        disabled={saving}
                        onClick={() => stageSentence(e.position)}
                      >
                        Draft whole sentence
                      </button>
                    </div>
                  )}
                  {nearby.length > 0 && (
                    <details
                      className="cue-context"
                      open={
                        active.includes("Cue checks") ||
                        e.categories.includes("Missing or extra text")
                      }
                    >
                      <summary>Nearby dialogue</summary>
                      {nearby.map((o) => (
                        <div key={o.index}>
                          <strong>
                            {o.index < index ? "Before" : "After"} #
                            {o.cue || o.index + 1}
                          </strong>
                          <span>{o.source}</span>
                          <span lang={codeOf(job.target)} dir="auto">
                            {drafts[o.index]?.text ??
                              o.result?.translation ??
                              "…"}
                          </span>
                        </div>
                      ))}
                    </details>
                  )}
                  {!r ? (
                    <>
                      <p>{e.source}</p>
                      <p>{e.error || "Pending"}</p>
                    </>
                  ) : (
                    <div className="cue-content">
                      <div className="cue-options">
                        {!cols.length && (
                          <div className="cue-source">{e.source}</div>
                        )}
                        {cols.map((c, k) => {
                          const selected = k === (r.override ?? r.selected);
                          return (
                            <button
                              type="button"
                              key={k}
                              disabled={!c.eligible || saving}
                              aria-pressed={selected}
                              onClick={() => commit([index], k)}
                              title={
                                !c.eligible
                                  ? "The source layout differs"
                                  : "Use this candidate for export"
                              }
                            >
                              <strong>
                                {!c.contextual && <Flag lang={c.language} />}
                                {c.language}
                              </strong>
                              <span className="cue-source">{c.source}</span>
                              <span lang={codeOf(job.target)} dir="auto">
                                {c.translation}
                              </span>
                              {c.boundaryRisk && (
                                <small className="unsure">
                                  May include the next cue · manual only
                                </small>
                              )}
                              <span className="cue-action">
                                {!c.eligible
                                  ? "Reference only"
                                  : selected
                                    ? r.beforeEdit
                                      ? "Edit base"
                                      : r.override !== undefined
                                        ? "Your choice"
                                        : "LLM pick"
                                    : k === r.selected
                                      ? "Restore LLM pick"
                                      : c.contextual
                                        ? "Use this cue only"
                                        : k === r.originalPick
                                          ? "Use previous pick"
                                          : "Use this version"}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                      <div className="cue-final">
                        <label>
                          Final translation
                          <textarea
                            aria-label={"Final translation " + cue}
                            lang={codeOf(job.target)}
                            dir="auto"
                            value={draft?.text ?? r.translation}
                            rows={Math.max(
                              3,
                              Math.ceil(
                                (draft?.text ?? r.translation).length / 36,
                              ),
                            )}
                            disabled={saving}
                            onChange={(event) => change(e, event.target.value)}
                            onKeyDown={(event) => {
                              if (
                                (event.ctrlKey || event.metaKey) &&
                                (event.key === "Enter" || event.key === "s")
                              ) {
                                event.preventDefault();
                                if (draft) commit([index]);
                              }
                            }}
                          />
                        </label>
                        <div className="cue-buttons">
                          {draft ? (
                            <>
                              <button
                                disabled={saving}
                                onClick={() => change(e, r.translation)}
                              >
                                Discard
                              </button>
                              <button
                                className="solid"
                                disabled={saving}
                                onClick={() => commit([index])}
                              >
                                Save
                              </button>
                            </>
                          ) : r.beforeEdit ? (
                            <>
                              <span>
                                <Check size={14} /> Saved
                              </span>
                              <button
                                disabled={saving}
                                onClick={() => commit([index], undefined, true)}
                              >
                                <RotateCcw size={14} /> Restore
                              </button>
                            </>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  )}
                </article>
              );
            })
          )}
        </div>
        <div className="review-footer">
          <button
            disabled={!current}
            onClick={() => go(current - 1)}
            aria-label="Previous entries"
          >
            <ChevronLeft />
          </button>
          <span>
            {filtered.length ? start + 1 : 0}–
            {Math.min(start + pageSize, filtered.length)} of {filtered.length}
          </span>
          <button
            disabled={start + pageSize >= filtered.length}
            onClick={() => go(current + 1)}
            aria-label="Next entries"
          >
            <ChevronRight />
          </button>
          <span className="spacer" />
          {pending > 0 ? (
            <button
              disabled={saving}
              className="solid"
              onClick={() => commit(Object.keys(drafts).map(Number))}
            >
              Save all edits ({pending})
            </button>
          ) : (
            !saving && (
              <a className="solid" href={"/api/jobs/" + job.id + "/export"}>
                <Download />
                Export {job.done < job.total ? "partial" : "all"}
              </a>
            )
          )}
        </div>
      </div>
    </Modal>
  );
}
