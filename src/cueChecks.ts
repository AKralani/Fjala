import type { Result } from "./common";

export type Entry = {
  index: number;
  cue?: string;
  source: string;
  result: Result | null;
  error?: string;
};

// Look up rows in file order, never in the filtered or paginated list.
export function adjacent(a: Entry, b?: Entry) {
  if (!b || Math.abs(a.index - b.index) !== 1) return false;
  if (a.cue && b.cue && /^\d+$/.test(a.cue) && /^\d+$/.test(b.cue))
    return Number(b.cue) - Number(a.cue) === b.index - a.index;
  return true;
}

const plain = (s: string) =>
  s
    .replace(/<[^>]*>|\{[^}]*\}/g, "")
    .replace(/\s+/g, " ")
    .trim();
const words = (s: string) =>
  plain(s)
    .toLowerCase()
    .match(/[\p{L}\p{N}]+/gu) || [];

function overlap(left: string, right: string) {
  const a = words(left),
    b = words(right);
  for (let n = Math.min(a.length, b.length, 12); n >= 2; n--) {
    const phrase = a.slice(-n).join(" ");
    if (phrase === b.slice(0, n).join(" ") && (n >= 3 || phrase.length >= 9))
      return phrase;
  }
  return "";
}

// Advisory checks on the saved text. Preserve intentional repetition and
// distinguish translation issues from the judge's original uncertainty flag.
export function cueChecks(
  row: Entry,
  prev?: Entry,
  next?: Entry,
  language = "Albanian",
): string[] {
  const r = row.result;
  if (!r) return [];
  const notes: string[] = [];
  const text = plain(r.translation),
    source = plain(row.source);
  const primary = r.candidates?.[0];
  const base = primary && plain(primary.translation);
  if (base && text !== base) {
    for (const other of [prev, next]) {
      if (!other?.result || !adjacent(row, other)) continue;
      const before = other.index < row.index;
      const match = (s: string, t: string) =>
        before ? overlap(t, s) : overlap(s, t);
      const phrase = match(text, other.result.translation);
      if (
        phrase &&
        words(text).length > words(phrase).length &&
        !match(source, other.source) &&
        !match(base, other.result.translation)
      )
        notes.push(
          "“" +
            phrase +
            "” also appears in #" +
            (other.cue || other.index + 1) +
            ". Check where the dialogue belongs.",
        );
    }
    if (
      text.length > Math.max(base.length * 1.7, base.length + 15) &&
      !(/\d/.test(base) && !/\d/.test(text))
    )
      notes.push(
        "Much longer than the primary translation. Check for extra dialogue.",
      );
    else if (base.length > Math.max(text.length * 1.9, text.length + 18))
      notes.push(
        "Much shorter than the primary translation. Check for missing dialogue.",
      );
    const after = next && adjacent(row, next) ? plain(next.source) : "";
    const end = (s: string) => s.replace(/["'”’»]+$/u, "").slice(-1);
    if (
      after &&
      /[\p{L}\p{N},]$/u.test(source) &&
      !/[.?!…]/.test(end(base)) &&
      end(text) === end(after) &&
      ((/[?!]/.test(end(text)) && text.length > base.length + 6) ||
        (end(text) === "." &&
          /^\p{Ll}/u.test(after) &&
          !after.endsWith("...") &&
          text.length > base.length * 1.25 + 6))
    )
      notes.push(
        "The original continues. Check whether this translation includes the next cue.",
      );
  }
  if (!/--|[–—]|(?:^|\s)-/.test(source) && /[.?!]\s+[-–—]\s+\p{L}/u.test(text))
    notes.push("Possible extra speaker. Compare the nearby dialogue.");
  if (
    r.candidates?.some((c) => c.boundaryRisk) &&
    !r.beforeEdit &&
    r.override === undefined
  )
    notes.push(
      "A candidate may include the next cue. Check the selected fragment in context.",
    );
  if (language !== "Albanian") return notes;
  if (
    /^(english|en)$/i.test(primary?.language || "") &&
    /\bNo\./i.test(source) &&
    /\bNr\.(?!\s*\d)/i.test(text)
  )
    notes.push("Check “Nr.”. In dialogue, “No.” usually means “Jo.”");
  const spelling: Record<string, string> = {
    eshte: "është",
    ështe: "është",
    eshtë: "është",
    cfare: "çfarë",
    çfare: "çfarë",
    cfarë: "çfarë",
    shume: "shumë",
    mire: "mirë",
    nje: "një",
    per: "për",
    une: "unë",
  };
  const fixes = [
    ...new Set(
      words(text)
        .filter((w) => Object.hasOwn(spelling, w))
        .map((w) => w + " → " + spelling[w]),
    ),
  ];
  if (fixes.length) notes.push("Check Albanian spelling · " + fixes.join(", "));
  return notes;
}

export const priorities = [
  "Likely issue",
  "Check",
  "Hint",
  "Looks OK",
  "No alert",
  "Reviewed",
] as const;
export type Priority = (typeof priorities)[number];
type Signal = { level: 0 | 1 | 2; category: string; detail: string };
export type Assessment = {
  priority: Priority;
  issues: Signal[];
  categories: string[];
};

// Rank concrete evidence above generic prompts. A saved review is the user's
// decision. A positive model opinion cannot clear an independent cue check.
export function assess(
  row: Entry,
  notes: string[],
  language = "Albanian",
): Assessment {
  const r = row.result;
  const issues: Signal[] = [];
  const add = (level: Signal["level"], category: string, detail: string) =>
    issues.push({ level, category, detail });
  if (!r) return { priority: "No alert", issues, categories: [] };
  const cols = r.candidates || [];
  const primary = cols[0];
  const text = plain(r.translation);
  const source = plain(row.source);
  const edited = !!r.beforeEdit || r.override !== undefined;
  const d = r.diagnosis;
  if (d && d.verdict !== "ok")
    add(
      d.verdict === "fix" ? 0 : 1,
      d.category === "None" ? "Meaning" : d.category,
      d.reason,
    );
  for (const note of notes) {
    if (note.includes("spelling")) add(0, "Spelling", note);
    else if (note.includes("“Nr.”")) add(0, "Meaning", note);
    else if (note.includes("speaker")) add(1, "Speaker or tone", note);
    else if (note.startsWith("A candidate")) add(2, "Context", note);
    else
      add(note.includes("also appears") ? 0 : 1, "Missing or extra text", note);
  }
  const values = (s: string) => plain(s).match(/\d+/g) || [];
  const srcNums = values(source),
    outNums = values(text);
  if ([...srcNums].sort().join(",") !== [...outNums].sort().join(","))
    add(
      srcNums.length && outNums.length ? 0 : 1,
      "Names or numbers",
      "Original digits " +
        (srcNums.join(", ") || "—") +
        " · " +
        language +
        " digits " +
        (outNums.join(", ") || "—") +
        ". Check the value, including numbers written as words.",
    );
  const eligible = cols.filter(
    (c) => c.eligible && !c.boundaryRisk && !c.contextual,
  );
  if (/^(english|en)$/i.test(primary?.language || "")) {
    const negation = source.match(
      /(?:\b(?:not|never|nobody|nothing|nowhere)\b|[a-z]+n['’]t\b)/i,
    );
    const negative = (s: string) =>
      /(?:\b(?:nuk|mos|jo|asnjë|kurrë|askush|asgjë|s['’]\p{L}+)|(?<!\p{L})s['’]\p{L})/iu.test(
        s,
      );
    const support = eligible.filter((c) => negative(c.translation));
    if (
      language === "Albanian" &&
      negation &&
      !negative(text) &&
      support.length >= 2 &&
      support.length > eligible.length / 2
    )
      add(
        1,
        "Meaning",
        "Check “" +
          negation[0] +
          "”. The " +
          support.map((c) => c.language).join(" and ") +
          " versions contain a negative expression that may be missing here.",
      );
    if (
      language !== "English" &&
      words(source).length >= 4 &&
      words(source).join(" ") === words(text).join(" ")
    )
      add(
        0,
        "Meaning",
        "The entire English wording is unchanged. Verify that it should remain in English.",
      );
    if (
      /(?:^|\n)\s*[-–—]\s*[A-Z]/.test(row.source) &&
      /(?:^|\n)\s*[-–—]\s*\p{Ll}/u.test(r.translation)
    )
      add(
        1,
        "Spelling",
        "A speaker’s line begins in lowercase. Check whether it starts a new sentence.",
      );
  }
  for (const n of r.review) {
    if (
      /^(No strong match|Check the split sentence|Numbers in the output)/.test(
        n.text,
      )
    )
      continue;
    const hint =
      /^(Confirm the person|English “you”|Check the intended meaning|Numbers differ in)/.test(
        n.text,
      );
    if (hint && d) continue;
    const category = n.text.startsWith("Numbers differ")
      ? "Names or numbers"
      : n.type === "grammar"
        ? "Grammar"
        : /gender|pronoun|formality/i.test(n.text)
          ? "Speaker or tone"
          : "Meaning";
    add(hint ? 2 : 1, category, n.text);
  }
  if (r.flagged && !edited && !d) {
    const groups = new Set(eligible.map((c) => words(c.translation).join(" ")))
      .size;
    const evidence =
      groups <= 1
        ? "Only one distinct eligible wording was available."
        : groups +
          " distinct wordings across " +
          eligible.length +
          " eligible language versions.";
    add(
      1,
      "Model uncertainty",
      evidence +
        " The original judge gave no specific reason. Analyze this line for details.",
    );
  }
  if (r.contextGroup?.manual && !edited && !d)
    add(
      1,
      "Context",
      "Compare the full contextual sentence with these cues. Check the break between lines before choosing it.",
    );
  issues.sort((a, b) => a.level - b.level);
  const priority: Priority = r.reviewed
    ? "Reviewed"
    : issues.length
      ? priorities[issues[0].level]
      : d?.verdict === "ok"
        ? "Looks OK"
        : "No alert";
  return {
    priority,
    issues,
    categories: [...new Set(issues.map((s) => s.category))],
  };
}
