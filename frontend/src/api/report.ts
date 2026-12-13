// Отчёт преподавателя и работа студента: запросы к /api/teacher и перевод ответов в форму экранов.
import type {
  CodeLine,
  Flag,
  Ref,
  Student,
  Task,
  Work,
  WorkStyle,
} from "../demo/types";
import { api } from "./http";

const BASE = "/api/teacher";

// --- ответы API (backend/app/api/teacher.py) --------------------------------

type TaskApi = {
  id: number;
  position: number;
  title: string;
  statement_md: string;
  examples: { input: string; output: string }[];
  time_limit_ms: number;
  memory_mb: number;
  max_score: number;
  starred: boolean;
  rules: Record<string, unknown>;
  /** черновик видит только редактор задач: в отчёте его нет */
  draft?: boolean;
};
type PracticeApi = {
  id: number;
  title: string;
  course: string;
  tasks: TaskApi[];
};
export type GroupApi = { group_id: number; name: string };
/** analysis/rules.py Finding; анализ пока не в main — поля проверяются */
type Finding = { kind?: string; text?: string; line?: number };
type TaskResult = {
  task_id: number;
  submission_id: number | null;
  passed: number;
  total: number;
  /** балл прогона */
  score: number | null;
  /** балл, выставленный преподавателем, — главнее балла прогона */
  manual_score: number | null;
  late: boolean;
  ai_level: string | null;
  findings: unknown[];
  similar_to: unknown[];
  failed_labels?: string[];
  style?: WorkStyle | null;
  /** все примеры проходят, все скрытые тесты — нет */
  only_examples: boolean;
  /** время засчитанной отправки */
  submitted_at?: string | null;
};
type ReportRow = {
  user: { id: number; name: string };
  tasks: TaskResult[];
  prelim_score: number | null;
  final_score: number | null;
  comment: string | null;
  locked_in_person: boolean;
  published_at: string | null;
};
type ReportApi = {
  summary: { works: number; flagged: number };
  rows: ReportRow[];
};
export type RunApi = {
  id: number;
  group_id: number;
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
};
export type PublishApi = {
  sent: number;
  /** в журнале уже стоят этот балл и комментарий */
  unchanged: number;
  skipped_locked: number;
  skipped_overridden: number;
  failed: number;
  /** отправлены, но СДО не ответило, какие оценки поставлены вручную */
  unchecked: number;
};
type SubmissionApi = {
  id: number;
  user: { id: number; name: string };
  task_id: number;
  lang: string;
  /** «C++ 20 (GCC 9.2.0)» */
  lang_name: string;
  source: string;
  created_at: string;
  late: boolean;
  tests: {
    /** id теста */
    id: number;
    label: string;
    position: number;
    verdict: string | null;
    time_ms: number | null;
    memory_kb: number | null;
    /** начало ввода, ответа и вывода работы (до 2000 символов) */
    input?: string;
    expected?: string;
    /** вывод, ошибка или сообщение компилятора — только у непройденного */
    output?: string | null;
    truncated?: boolean;
  }[];
  ai_level: string | null;
  findings: unknown[];
  reasons: unknown[];
  similar_to: SimilarApi[];
  style?: WorkStyle | null;
};
/** похожая работа, как её отдаёт analysis/analyze.py */
type SimilarApi = {
  submission_id: number;
  user_id: number;
  name: string;
  group: string;
  /** нет у анализа старше 03.12: тогда работу ищем по id отправки */
  group_id?: number | null;
  percent: number;
  /** когда студент впервые отправил похожее решение и раньше ли этой работы;
   * нет у анализа старше 13.12 */
  sent_at?: string;
  earlier?: boolean;
};
export type GradeBody = {
  /** null — итог снова считается по задачам */
  final_score?: number | null;
  /** id задачи → ручной балл, null — снять ручной балл */
  task_scores?: Record<number, number | null>;
  final_comment: string;
  locked_in_person: boolean;
};
export type GradeApi = {
  final_score: number | null;
  final_comment: string | null;
  locked_in_person: boolean;
};

// --- форма экранов ----------------------------------------------------------

/** строка отчёта: демо-форма Student + отправки и предварительный итог */
export type ReportStudent = Student & {
  /** id засчитанной отправки по каждой задаче, null — не сдано */
  submissions: (number | null)[];
  /** названия непройденных тестов по задачам; пусто, если не пройден ни один тест:
   * такая работа не говорит, что именно не понято */
  failed: string[][];
  /** баллы прогона по задачам; в scores — ручной балл, если выставлен */
  runScores: (number | null)[];
  /** балл задачи правлен вручную */
  manual: boolean[];
  prelim: number | null;
  /** когда итог выставлен в журнал СДО, ISO; null — не выставлялся */
  published: string | null;
  /** последняя засчитанная отправка, ISO; null — отправок нет */
  changed: string | null;
};

const AI_LEVEL: Record<string, string> = { strong: "сильное", weak: "слабое" };

const findings = (list: unknown[]) =>
  list.filter((f): f is Finding => typeof (f as Finding)?.text === "string");

const sentFirst = (similar: SimilarApi[]) =>
  similar.length > 0 && similar.every((s) => s.earlier === false);

/** кто из похожих отправил решение раньше всех; undefined — эта работа первая */
const firstOf = (similar: SimilarApi[]) =>
  similar
    .filter((s) => s.earlier && s.sent_at)
    .sort((a, b) => Date.parse(a.sent_at!) - Date.parse(b.sent_at!))
    .at(0);

const initials = (name: string) => {
  const [last, first] = name.split(" ");
  return first ? `${last} ${first[0]}.` : last;
};

export function flagsOf(r: TaskResult): Flag[] {
  const all = findings(r.findings);
  const style = all.filter((f) => f.kind === "formatting");
  const flags: Flag[] = all
    .filter((f) => f.kind !== "formatting")
    .map((f) => ({ kind: "bad", title: f.text! }));
  // замечаний к оформлению бывает десяток — в отчёте одна отметка, подробности в работе
  if (style.length === 1) flags.push({ kind: "warn", title: style[0].text! });
  else if (style.length > 1)
    flags.push({
      kind: "warn",
      title: `Замечания к оформлению: ${style.length}`,
    });
  const level = AI_LEVEL[r.ai_level ?? ""];
  if (level)
    flags.push({
      kind: r.ai_level === "strong" ? "bad" : "warn",
      title: `Подозрение на использование ИИ: ${level}`,
    });
  const similar = r.similar_to as SimilarApi[];
  const origin = firstOf(similar);
  if (sentFirst(similar))
    flags.push({
      kind: "first",
      title: "Есть похожие работы, эта сдана первой",
    });
  else if (origin)
    flags.push({
      kind: "warn",
      title: `Похожа на другие работы, первым сдал ${initials(origin.name)}`,
    });
  else if (similar.length)
    flags.push({ kind: "warn", title: "Похожа на другие работы" });
  if (r.style?.state === "changed")
    flags.push({ kind: "warn", title: "Почерк отличается от прошлых работ" });
  if (r.only_examples)
    flags.push({ kind: "bad", title: "Проходит только примеры" });
  if (r.late) flags.push({ kind: "late", title: "После дедлайна" });
  return flags;
}

/** как на бэкенде (_flagged): опоздание само по себе — не флаг */
export const hasFlags = (s: Student) =>
  s.flags.some((fs) => fs.some((f) => f.kind !== "late"));

export const sum = (s: Student) =>
  s.scores.reduce<number>((a, b) => a + (b ?? 0), 0);

export const round2 = (x: number) => Math.round(x * 100) / 100;

/** итог строки: ручной, иначе предварительный, иначе сумма по задачам */
export const currentTotal = (s: ReportStudent) =>
  round2(s.total ?? s.prelim ?? sum(s));

/** балл из поля: пусто → null, запятая как точка; вне 0…max — текст ошибки */
export function parseScore(text: string, max: number): number | null | string {
  const t = text.trim().replace(",", ".");
  if (!t) return null;
  const v = Number(t);
  if (!Number.isFinite(v) || v < 0 || v > max)
    return `Балл должен быть от 0 до ${max}`;
  return round2(v);
}

const toStudent = (r: ReportRow): ReportStudent => ({
  id: r.user.id,
  name: r.user.name,
  scores: r.tasks.map((t) => t.manual_score ?? t.score),
  runScores: r.tasks.map((t) => t.score),
  manual: r.tasks.map((t) => t.manual_score !== null),
  submissions: r.tasks.map((t) => t.submission_id),
  failed: r.tasks.map((t) => (t.passed ? (t.failed_labels ?? []) : [])),
  flags: r.tasks.map(flagsOf),
  locked: r.locked_in_person,
  comment: r.comment ?? "",
  total: r.final_score ?? undefined,
  prelim: r.prelim_score,
  published: r.published_at,
  changed:
    r.tasks
      .map((t) => t.submitted_at ?? "")
      .sort()
      .at(-1) || null,
});

const toTask = (t: TaskApi, i: number): Task => ({
  n: i + 1,
  title: t.title,
  short: t.title,
  star: t.starred,
  maxScore: t.max_score,
  timeLimit: t.time_limit_ms / 1000,
  memoryLimit: t.memory_mb,
  statement: t.statement_md,
  inputFormat: "",
  examples: t.examples,
  forbidden: (t.rules.forbidden as string[] | undefined) ?? [],
  method: (t.rules.required_method as string | undefined) ?? "",
});

/** раздела курса API не отдаёт — крошка раздела пустая */
const toPractice = (p: PracticeApi, group: string) => ({
  id: p.id,
  title: p.title,
  course: p.course,
  section: "",
  group,
});

/** практика без черновиков: строки отчёта на backend идут по опубликованным задачам,
 * с черновиком в колонках баллы съехали бы в чужие задачи */
async function getPractice(id: string): Promise<PracticeApi> {
  const p = await api.get<PracticeApi>(`${BASE}/practices/${id}`);
  return { ...p, tasks: p.tasks.filter((t) => !t.draft) };
}

async function loadPractice(id: string) {
  const [p, groups] = await Promise.all([
    getPractice(id),
    api.get<GroupApi[]>(`${BASE}/practices/${id}/groups`),
  ]);
  return { p, groups };
}

async function loadGroup(
  id: string,
  p: PracticeApi,
  groups: GroupApi[],
  group: GroupApi | undefined,
) {
  const report = group
    ? await api.get<ReportApi>(
        `${BASE}/practices/${id}/groups/${group.group_id}/report`,
      )
    : { summary: { works: 0, flagged: 0 }, rows: [] };
  return {
    practice: toPractice(p, group?.name ?? ""),
    tasks: p.tasks.map(toTask),
    groups,
    group,
    summary: report.summary,
    students: report.rows.map(toStudent),
  };
}

/** отчёт по группе; без groupId — первая группа практики */
export async function getReport(id: string, groupId?: number) {
  const { p, groups } = await loadPractice(id);
  const group = groups.find((g) => g.group_id === groupId) ?? groups[0];
  return loadGroup(id, p, groups, group);
}

export type GradeStatus = "none" | "submitted" | "graded";

/** состояние как в журнале Moodle: оценено — итог выставлен преподавателем или ушёл
 * в журнал после последней отправки; сдал позже выставления — снова ждёт оценки */
export function gradeStatus(s: ReportStudent): GradeStatus {
  const fresh =
    s.published !== null &&
    (s.changed === null || Date.parse(s.published) >= Date.parse(s.changed));
  if (fresh || s.locked || s.total !== undefined) return "graded";
  return s.submissions.some((x) => x !== null) ? "submitted" : "none";
}

export type CommonFailure = {
  /** номер задачи */
  n: number;
  label: string;
  students: number[];
  /** сколько студентов сдали задачу */
  works: number;
};

/** тесты, которые не прошли хотя бы двое, самые частые первыми */
export function commonFailures(students: ReportStudent[], top = 3) {
  const found = new Map<string, CommonFailure>();
  for (const s of students)
    s.failed.forEach((labels, i) => {
      for (const label of new Set(labels.filter(Boolean))) {
        const key = `${i} ${label}`;
        const f = found.get(key) ?? {
          n: i + 1,
          label,
          students: [],
          works: students.filter((x) => x.submissions[i] !== null).length,
        };
        f.students.push(s.id);
        found.set(key, f);
      }
    });
  return [...found.values()]
    .filter((f) => f.students.length > 1)
    .sort((a, b) => b.students.length - a.students.length || a.n - b.n)
    .slice(0, top);
}

/** последний прогон группы или null */
export async function lastRun(id: string, groupId: number) {
  const runs = await api.get<RunApi[]>(`${BASE}/practices/${id}/runs`);
  return runs.find((r) => r.group_id === groupId) ?? null;
}

/** «Отправлено: 8 · поставлены вручную в СДО: 1 · очно: 1», без нулевых частей */
export function publishSummary(r: PublishApi): string {
  const counts: [string, number][] = [
    ["отправлено", r.sent],
    ["без изменений", r.unchanged],
    ["поставлены вручную в СДО", r.skipped_overridden],
    ["очно", r.skipped_locked],
    ["не отправлено", r.failed],
  ];
  const parts = counts.filter(([, n]) => n > 0).map(([s, n]) => `${s}: ${n}`);
  if (r.unchecked > 0) parts.push("ручные оценки в СДО проверить не удалось");
  const text = parts.join(" · ") || "нет оценок для отправки";
  return text[0].toUpperCase() + text.slice(1);
}

export const publish = (id: string, groupId: number) =>
  api.post<PublishApi>(`${BASE}/practices/${id}/groups/${groupId}/publish`);

/** «Показать полностью» на экране работы: ввод, ответ и вывод теста целиком */
export const getRunFull = (sid: number, testId: number) =>
  api.get<{ input: string; expected: string; output: string | null }>(
    `${BASE}/submissions/${sid}/runs/${testId}`,
  );

export const saveGrade = (uid: number, practiceId: string, body: GradeBody) =>
  api.put<GradeApi>(`${BASE}/grades/${uid}/${practiceId}`, body);

// --- работа студента --------------------------------------------------------

const ru = (options: Intl.DateTimeFormatOptions, at: Date) =>
  new Intl.DateTimeFormat("ru-RU", options).format(at);
const seconds = (ms: number) => `${(ms / 1000).toLocaleString("ru-RU")} с`;
const megabytes = (kb: number) => `${Math.round(kb / 1024)} МБ`;
const moment = (at: Date) =>
  `${ru({ day: "numeric", month: "short" }, at)}, ${ru({ hour: "2-digit", minute: "2-digit" }, at)}`;
const capitalized = (text: string) => text[0].toUpperCase() + text.slice(1);
const lineRef = (line: unknown): Ref | undefined =>
  typeof line === "number" ? { line, label: `строка ${line}` } : undefined;

function toWork(
  sub: SubmissionApi,
  task: Task,
  score: number,
  testScore: number,
): Work {
  const at = new Date(sub.created_at);
  const origin = firstOf(sub.similar_to);
  const found = findings(sub.findings);
  const runs = sub.tests.filter((t) => t.verdict !== null);
  // null — песочница не сообщила (Jobe не меряет время и память)
  const maxOf = (k: "time_ms" | "memory_kb") => {
    const known = runs.map((t) => t[k]).filter((v) => v !== null);
    return known.length ? Math.max(...known) : null;
  };
  const time = maxOf("time_ms");
  const memory = maxOf("memory_kb");
  const code: CodeLine[] = sub.source.split("\n").map((text, i) => {
    const f = found.find((x) => x.line === i + 1);
    if (!f) return { text };
    return { text, hl: f.kind === "formatting" ? "warn" : "bad", note: f.text };
  });
  const reasons = sub.reasons.filter(
    (r): r is { text: string; line?: number } =>
      typeof (r as { text?: unknown })?.text === "string",
  );
  return {
    studentId: sub.user.id,
    task: task.n,
    header: `Отправка · ${moment(at)}${sub.late ? " · после дедлайна" : ""}`,
    language: sub.lang_name,
    code,
    score,
    testScore,
    comment: "",
    sid: sub.id,
    tests: runs.map((t) => ({
      name: t.label || `Тест ${t.position}`,
      time: t.time_ms === null ? "—" : seconds(t.time_ms),
      memory: t.memory_kb === null ? "—" : megabytes(t.memory_kb),
      ok: t.verdict === "OK",
      verdict: t.verdict ?? "",
      testId: t.id,
      input: t.input ?? "",
      expected: t.expected ?? "",
      output: t.output ?? null,
      truncated: t.truncated ?? false,
    })),
    maxTime: time === null ? "—" : `${seconds(time)} из ${task.timeLimit} с`,
    maxMemory:
      memory === null ? "—" : `${megabytes(memory)} из ${task.memoryLimit} МБ`,
    rules: found.map((f) => ({
      before: f.text!,
      code: "",
      after: "",
      ref: lineRef(f.line),
    })),
    similar: sub.similar_to.map((s) => ({
      name: s.name,
      group: s.group,
      percent: s.percent,
      sid: s.submission_id,
      uid: s.user_id,
      groupId: s.group_id ?? undefined,
      sent: s.sent_at && moment(new Date(s.sent_at)),
      first: s === origin,
    })),
    sentFirst: sentFirst(sub.similar_to),
    style: sub.style,
    ai: {
      level: AI_LEVEL[sub.ai_level ?? ""] ?? null,
      reasons: reasons.map((r) => ({
        text: capitalized(r.text),
        ref: lineRef(r.line),
      })),
    },
  };
}

/** работа студента по задаче и соседи по порядку отчёта (с фильтром флагов — только среди них) */
export async function getWork(
  id: string,
  uid: number,
  n: number,
  flaggedOnly: boolean,
  groupId?: number,
  /** именно эта отправка, а не засчитанная: открыта из «Похожесть» */
  only?: number,
) {
  const { p, groups } = await loadPractice(id);
  const tried = groups.filter((g) => !groupId || g.group_id === groupId);
  for (const group of tried) {
    const data = await loadGroup(id, p, groups, group);
    const student = data.students.find((s) => s.id === uid);
    const task = data.tasks.find((t) => t.n === n);
    if (!student) continue;
    if (!task) return undefined;
    const sid = only ?? student.submissions[n - 1];
    const sub = sid
      ? await api.get<SubmissionApi>(`${BASE}/submissions/${sid}`)
      : null;
    const order = flaggedOnly ? data.students.filter(hasFlags) : data.students;
    const at = order.indexOf(student);
    const cells = data.students.flatMap((s) =>
      data.tasks.map((t) => ({
        s,
        n: t.n,
        flagged: s.flags[t.n - 1].some((f) => f.kind !== "late"),
      })),
    );
    const here = cells.findIndex((c) => c.s === student && c.n === n);
    const next = cells.slice(here + 1).find((c) => c.flagged);
    return {
      ...data,
      group: group.group_id,
      student,
      task,
      taskId: p.tasks[n - 1].id,
      work:
        sub &&
        toWork(
          sub,
          task,
          student.scores[n - 1] ?? 0,
          student.runScores[n - 1] ?? 0,
        ),
      prev: at > 0 ? order[at - 1] : undefined,
      next: at >= 0 ? order[at + 1] : undefined,
      nextFlagged: next && {
        uid: next.s.id,
        n: next.n,
        label: initials(next.s.name),
      },
    };
  }
  return undefined;
}

/** старый адрес work/:sid: студент и номер задачи по отправке */
export async function locateSubmission(id: string, sid: string) {
  const [p, sub] = await Promise.all([
    getPractice(id),
    api.get<SubmissionApi>(`${BASE}/submissions/${sid}`),
  ]);
  return {
    uid: sub.user.id,
    n: p.tasks.findIndex((t) => t.id === sub.task_id) + 1,
  };
}
