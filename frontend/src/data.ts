// Единая точка доступа к данным. Пока — демо-фикстуры; функции потом станут запросами к API.
import { groups, tests, testsMeta } from "./demo/teacher";
import {
  myStatus,
  mySubmissions,
  passedTopics,
  practice,
  referenceCode,
  ruleCatalog,
  sampleCode,
  tasks,
} from "./demo/practice";
import { students } from "./demo/students";
import { stubCode, work } from "./demo/work";
import type { Student, Submission, Task, Work } from "./demo/types";

export type Me = { name: string; role: "student" | "teacher" | "guest" };

export const GUEST: Me = { name: "Гость", role: "guest" };

export async function getMe(): Promise<Me> {
  try {
    const response = await fetch("/api/me");
    return response.ok ? ((await response.json()) as Me) : GUEST;
  } catch {
    return GUEST;
  }
}

// shortcut: демо одной практики — id игнорируется до перехода на API
export async function getPractice(_id: string) {
  return { practice, tasks };
}

export async function getLesson(id: string) {
  return { ...(await getPractice(id)), status: myStatus };
}

export async function getStudentTask(id: string, n: number) {
  const { practice, tasks } = await getPractice(id);
  return {
    practice,
    tasks,
    task: tasks.find((t) => t.n === n),
    submissions: [...(mySubmissions[n] ?? [])],
    code: sampleCode,
  };
}

const ru = (options: Intl.DateTimeFormatOptions, at: Date) =>
  new Intl.DateTimeFormat("ru-RU", options).format(at);

export async function submitSolution(
  _id: string,
  n: number,
  language: string,
  _source: string | File,
): Promise<Submission> {
  const at = new Date();
  const time = ru({ hour: "2-digit", minute: "2-digit" }, at);
  const previous = mySubmissions[n] ?? [];
  const sent: Submission = {
    n: previous.length + 1,
    when: `${ru({ day: "numeric", month: "short" }, at)}, ${time}`,
    sent: `${ru({ day: "numeric", month: "long" }, at)} в ${time}`,
    language: language.split(" ")[0],
    score: null,
  };
  mySubmissions[n] = [sent, ...previous];
  return sent;
}

export async function getReport(id: string) {
  return { ...(await getPractice(id)), students: structuredClone(students) };
}

export async function getTaskEdit(id: string) {
  return {
    ...(await getPractice(id)),
    passedTopics,
    ruleCatalog,
    referenceCode,
  };
}

export async function getTests(_id: string) {
  return { tests, meta: testsMeta };
}

export async function getGroups(_id: string) {
  return { groups };
}

const RULE = "Нарушено правило: ";
const SIMILAR = /^Похожа на работу: (.+), (\d+)%$/;
const AI = "Подозрение на использование ИИ: ";

const hasFlags = (s: Student) => s.flags.some((f) => f.length > 0);

/** «Подозрение на использование ИИ: сильное (скрытые символы, стиль)» → уровень и причины */
export function parseAiFlag(
  title: string,
): { level: string; reasons: string[] } | null {
  if (!title.startsWith(AI)) return null;
  const [, level, reasons] = /^(\S+)(?: \((.+)\))?$/.exec(
    title.slice(AI.length),
  ) ?? [null, title.slice(AI.length), undefined];
  return { level, reasons: reasons ? reasons.split(", ") : [] };
}

const capitalized = (text: string) => text[0].toUpperCase() + text.slice(1);

/** работа студента по задаче; null — не сдано */
export function cellWork(student: Student, task: Task): Work | null {
  const score = student.scores[task.n - 1];
  if (score === null) return null;
  // shortcut: разобрана одна работа из макета, остальные собираются из ячейки отчёта и кода-заглушки
  if (student.id === work.studentId && task.n === work.task) return work;
  const titles = student.flags[task.n - 1].map((f) => f.title);
  const banned = titles
    .filter((t) => t.startsWith(RULE))
    .map((t) => t.slice(RULE.length));
  const source = stubCode[task.n] ?? sampleCode;
  const lines = [...banned.map((b) => `import ${b}`), source]
    .join("\n")
    .split("\n");
  const ref = (token: string) => {
    const i = lines.findIndex((l) => l.includes(token));
    return i < 0 ? undefined : { line: i + 1, label: `строка ${i + 1}` };
  };
  const testScore = banned.length ? task.maxScore : score;
  const failed = Math.round(
    ((task.maxScore - testScore) / task.maxScore) * work.tests.length,
  );
  const late = titles.includes("После дедлайна");
  const ai = titles.map(parseAiFlag).find((f) => f !== null) ?? null;
  return {
    studentId: student.id,
    task: task.n,
    header: late
      ? "Отправка №1 · 4 дек., 09:12 · после дедлайна"
      : `Отправка №1 · ${20 + (student.id % 6)} нояб., 18:${10 + student.id + task.n}`,
    language: "Python 3",
    code: lines.map((text, i) =>
      i < banned.length
        ? { text, hl: "bad", note: "запрещено заданием" }
        : { text },
    ),
    score,
    testScore,
    comment: "",
    tests: work.tests.map((t, i) => ({
      ...t,
      ok: i < work.tests.length - failed,
    })),
    maxTime: `0,05 с из ${task.timeLimit} с`,
    maxMemory: `9 МБ из ${task.memoryLimit} МБ`,
    rules: banned.map((b) => ({
      before: "",
      code: b,
      after: " запрещено заданием",
      ref: ref(b),
    })),
    similar: titles.flatMap((t) => {
      const m = SIMILAR.exec(t);
      return m ? [{ name: m[1], percent: Number(m[2]) }] : [];
    }),
    // нарушения правил — свой флаг, в подозрение на ИИ не входят
    ai: {
      level: ai?.level ?? null,
      reasons: (ai?.reasons ?? []).map((r) => ({ text: capitalized(r) })),
    },
  };
}

const initials = (name: string) => {
  const [last, first] = name.split(" ");
  return `${last} ${first[0]}.`;
};

/** работа студента по задаче и соседи по порядку отчёта (с фильтром флагов — только среди них) */
export async function getWork(
  id: string,
  uid: number,
  n: number,
  flaggedOnly: boolean,
) {
  const { practice, tasks } = await getPractice(id);
  const student = students.find((s) => s.id === uid);
  const task = tasks.find((t) => t.n === n);
  if (!student || !task) return null;
  const order = flaggedOnly ? students.filter(hasFlags) : students;
  const at = order.indexOf(student);
  const cells = students.flatMap((s) =>
    tasks.map((t) => ({ s, n: t.n, flagged: s.flags[t.n - 1].length > 0 })),
  );
  const here = cells.findIndex((c) => c.s === student && c.n === n);
  const next = cells.slice(here + 1).find((c) => c.flagged);
  return {
    practice,
    tasks,
    student,
    task,
    work: cellWork(student, task),
    prev: at > 0 ? order[at - 1] : undefined,
    next: order[at + 1],
    nextFlagged: next && {
      uid: next.s.id,
      n: next.n,
      label: initials(next.s.name),
    },
  };
}
