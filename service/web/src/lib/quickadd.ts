import { parseWhen } from "./dates";

export interface QuickChip {
  text: string;
  bad?: boolean;
}

export interface ParsedQuick {
  title: string;
  project: string;
  deadline: string;
  priority: string;
  focus: boolean;
  kind: "" | "reading" | "review";
  chips: QuickChip[];
}

/**
 * The quick-add mini syntax: `#project`, `!N` / `!pN` (priority), `^<date phrase>` (deadline,
 * which may span two words such as `^next mon`), `+today`/`+t`/`+focus`, `+read`/`+reading`,
 * `+review`. Everything else joins the title.
 */
export function parseQuick(text: string, today: Date, projects: Record<string, string>): ParsedQuick {
  const out: ParsedQuick = { title: "", project: "", deadline: "", priority: "", focus: false, kind: "", chips: [] };
  const words = text.split(/\s+/);
  const rest: string[] = [];
  const slugs = Object.keys(projects);

  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    if (!w) continue;
    let m: RegExpMatchArray | null;

    if ((m = w.match(/^#([\w.-]+)$/))) {
      const key = m[1].toLowerCase();
      let hit = slugs.find((slug) => slug === key || projects[slug].toLowerCase().replace(/\s+/g, "-") === key);
      if (!hit) {
        hit = slugs.find((slug) => {
          const name = projects[slug].toLowerCase();
          return slug.indexOf(key) === 0 || name.indexOf(key) === 0 || name.replace(/\s+/g, "").indexOf(key) === 0;
        });
      }
      if (hit) {
        out.project = hit;
        out.chips.push({ text: projects[hit] });
      } else {
        out.chips.push({ text: `No project "${m[1]}"`, bad: true });
      }
      continue;
    }

    if ((m = w.match(/^!p?(\d{1,3})$/i))) {
      out.priority = m[1];
      out.chips.push({ text: `Priority ${m[1]}` });
      continue;
    }

    if (w[0] === "^" && w.length > 1) {
      const one = w.slice(1);
      const two = words[i + 1] ? `${one} ${words[i + 1]}` : null;
      const d2 = two != null ? parseWhen(two, today) : null;
      let deadline: string | null;
      if (d2) {
        deadline = d2;
        i++;
      } else {
        deadline = parseWhen(one, today);
        if (!deadline) {
          out.chips.push({ text: `Not a date: "${one}"`, bad: true });
          continue;
        }
      }
      out.deadline = deadline;
      out.chips.push({ text: deadline });
      continue;
    }

    const lw = w.toLowerCase();
    if (lw === "+today" || lw === "+t" || lw === "+focus") {
      out.focus = true;
      out.chips.push({ text: "Today" });
      continue;
    }
    if (lw === "+read" || lw === "+reading") {
      out.kind = "reading";
      out.chips.push({ text: "Reading" });
      continue;
    }
    if (lw === "+review") {
      out.kind = "review";
      out.chips.push({ text: "Review" });
      continue;
    }
    rest.push(w);
  }
  out.title = rest.join(" ");
  return out;
}
