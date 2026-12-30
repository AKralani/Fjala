import { useState, useEffect, type ReactNode } from "react";
import { ChevronDown, Globe2, X, Check, Search } from "lucide-react";
import codes from "../backend/languages.json";
export const targets = Object.keys(codes).sort();
export const codeOf = (name: string) =>
  (codes as Record<string, string>)[name] || "sq";
export const stylesFor = (name: string) => [
  "Standard",
  ...(name === "Albanian" ? ["Kosovo"] : []),
  "Formal",
  "Conversational",
];
export const urls: Record<string, string> = {
  "llama.cpp": "http://127.0.0.1:8089/v1",
  Ollama: "http://127.0.0.1:11434",
  "LM Studio": "http://127.0.0.1:1234/v1",
  "OpenAI compatible": "http://127.0.0.1:8080/v1",
};
export const defaults = {
  provider: "llama.cpp",
  url: urls["llama.cpp"],
  model: "",
  target: "Albanian",
  verifier: "",
  style: "Standard",
  mode: "Balanced",
  temperature: 0.15,
  top_p: 0.9,
  top_k: 40,
  context: 4096,
  tokens: 1024,
  reuse: true,
};
export type Settings = typeof defaults;
export type Src = { language: string; text: string; enabled: boolean };
export type Note = { type: string; text: string };
export type Result = {
  translation: string;
  review: Note[];
  memory?: boolean;
  candidates?: {
    language: string;
    source: string;
    translation: string;
    eligible: boolean;
    boundaryRisk?: boolean;
    contextual?: boolean;
  }[];
  contextGroup?: {
    cues: string[];
    source: string;
    translation: string;
    manual: boolean;
  };
  originalPick?: number;
  reviewed?: boolean;
  diagnosis?: {
    model: string;
    verdict: "fix" | "check" | "ok";
    category: string;
    reason: string;
    suggestion: string;
  };
  selected?: number;
  override?: number;
  flagged?: boolean;
  judge?: string;
  beforeEdit?: { translation: string; review: Note[] };
};
export function allowGoogle(batch = false, contextual = false) {
  return window.confirm(
    "Google GTX is an unofficial online service. Send uncached text from " +
      (batch ? "the mapped source fields in this job" : "the active sources") +
      " to Google for translation? " +
      (contextual
        ? "For split sentences this includes the joined primary text and up to one nearby cue on each side. "
        : "") +
      "Fjala saves the candidates and selects one locally.",
  );
}
export type JobRequest = { primary: Src; secondary: Src[]; settings: Settings };
export type History = Result & {
  id: number;
  created: string;
  request: JobRequest;
};
export const blank = (language: string, text = ""): Src => ({
  language,
  text,
  enabled: true,
});
export const langs: Record<string, string> = {
  English: "gb",
  Italian: "it",
  Spanish: "es",
  German: "de",
  French: "fr",
  Portuguese: "pt",
  Turkish: "tr",
  Serbian: "rs",
  Macedonian: "mk",
  Greek: "gr",
  Bosnian: "ba",
  Croatian: "hr",
  Dutch: "nl",
  Russian: "ru",
  Romanian: "ro",
  Swedish: "se",
  Norwegian: "no",
  Danish: "dk",
  Polish: "pl",
  Arabic: "sa",
  Japanese: "jp",
  Chinese: "cn",
  Korean: "kr",
  Hindi: "in",
  Bulgarian: "bg",
  Ukrainian: "ua",
  Hungarian: "hu",
  Czech: "cz",
  Albanian: "al",
};
const flags = import.meta.glob<string>(
  "../node_modules/flag-icons/flags/4x3/*.svg",
  { eager: true, query: "?url", import: "default" },
);
export function Flag({ lang }: { lang: string }) {
  const url =
    flags["../node_modules/flag-icons/flags/4x3/" + langs[lang] + ".svg"];
  return url ? <img className="flag" alt="" src={url} /> : <Globe2 size={20} />;
}
export function useLocal<T>(key: string, init: T) {
  const state = useState<T>(
    () => JSON.parse(localStorage.getItem(key) || "null") ?? init,
  );
  useEffect(
    () => localStorage.setItem(key, JSON.stringify(state[0])),
    [state[0], key],
  );
  return state;
}
export async function api<T = any>(
  path: string,
  data?: unknown,
  method = data === undefined ? "GET" : "POST",
): Promise<T> {
  const form = data instanceof FormData;
  const res = await fetch("/api/" + path, {
    method,
    headers: form ? {} : { "Content-Type": "application/json" },
    body: form ? data : JSON.stringify(data),
  });
  const json = await res.json().catch(() => null);
  if (!res.ok)
    throw Error(
      typeof json?.detail === "string"
        ? json.detail
        : json?.detail?.[0]?.msg || "Request failed. Check the local server.",
    );
  return json;
}
export function Select({
  value,
  onChange,
  options,
  label,
  children,
  disabled = false,
}: {
  value: string;
  onChange: (v: string) => void;
  options: string[];
  label: string;
  children?: ReactNode;
  disabled?: boolean;
}) {
  return (
    <span className="choice">
      {children}
      <span>{value || label}</span>
      <ChevronDown size={15} />
      <select
        disabled={disabled}
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {!value && (
          <option disabled value="">
            {label}
          </option>
        )}
        {options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    </span>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", f);
    return () => window.removeEventListener("keydown", f);
  }, [close]);
  return (
    <div
      className="veil"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div className="dialog card" role="dialog" aria-label={title}>
        <div className="row">
          <h2>{title}</h2>
          <button aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
export function Language({
  value,
  change,
}: {
  value: string;
  change: (v: string) => void;
}) {
  const [open, set] = useState(false),
    [q, query] = useState("");
  const choose = (l: string) => {
    change(l);
    query("");
    set(false);
  };
  const options = Object.keys(langs).filter((l) =>
    l.toLowerCase().includes(q.toLowerCase().trim()),
  );
  return (
    <>
      <button className="lang" onClick={() => set(true)}>
        <Flag lang={value} />
        {value}
        <ChevronDown size={15} />
      </button>
      {open && (
        <Modal title="Source language" close={() => set(false)}>
          <div className="search">
            <Search />
            <input
              autoFocus
              placeholder="Find or enter any language"
              value={q}
              onChange={(e) => query(e.target.value)}
              onKeyDown={(e) =>
                e.key === "Enter" && q.trim() && choose(options[0] || q.trim())
              }
            />
          </div>
          <div className="languageList">
            {q.trim() && !options.length && (
              <button onClick={() => choose(q.trim())}>Use “{q.trim()}”</button>
            )}
            {options.map((l) => (
              <button key={l} onClick={() => choose(l)}>
                <Flag lang={l} />
                {l}
                {value === l && <Check />}
              </button>
            ))}
          </div>
        </Modal>
      )}
    </>
  );
}
export function save(text: string, ext: string, language: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([text], { type: "text/plain;charset=utf-8" }),
  );
  link.download = "Fjala-" + language + "." + ext;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
