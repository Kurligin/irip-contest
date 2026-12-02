// API студента: практика, задача, отправки (backend/app/api/student.py).
import type { LangOption } from "../LanguagePicker";
import { api, ApiError } from "./http";

export type TaskItem = {
  id: number;
  position: number;
  title: string;
  max_score: number;
  starred: boolean;
  solved: boolean;
  submitted: boolean;
  /** опубликованный балл задачи; null — не опубликован или не сдано */
  score: number | null;
};

export type PracticeOut = {
  id: number;
  title: string;
  course: string;
  deadline: string | null;
  tasks: TaskItem[];
  progress: { solved: number; total: number };
  /** null — итог ещё не опубликован */
  published: {
    score: number | null;
    comment: string | null;
    /** когда выставлено: сданное позже в комментарии не учтено */
    at?: string | null;
  } | null;
};

export type TaskOut = {
  id: number;
  practice_id: number;
  position: number;
  title: string;
  statement_md: string;
  examples: { input: string; output: string }[];
  time_limit_ms: number;
  memory_mb: number;
  max_score: number;
  starred: boolean;
  languages: string[];
  /** варианты задачи с версиями: «C++ 20 (GCC 9.2.0)» */
  variants: LangOption[];
};

export type HistoryItem = {
  id: number;
  created_at: string;
  lang: string;
  /** «C++ 20 (GCC 9.2.0)», готовым с бэкенда */
  lang_name: string;
  filename: string;
  late: boolean;
  status_text: string;
  /** только из опубликованного снимка */
  verdicts: string[] | null;
  /** примеры из условия сразу после сдачи; null — их нет или отправка заменена */
  examples?: Examples | null;
};

/** state: queued, running, passed, ce, failed, unavailable */
export type Examples = { state: string; text: string };

/** пока примеры проверяются, история перечитывается */
export const examplesPending = (e?: Examples | null) =>
  e?.state === "queued" || e?.state === "running";

export const getHistory = (taskId: number) =>
  api.get<History>(`/api/tasks/${taskId}/submissions`);

export type History = { score: number | null; submissions: HistoryItem[] };

type Created = {
  id: number;
  created_at: string;
  status_text: string;
  lang: string;
  lang_name: string;
  examples?: Examples | null;
};

export type Failed = { error: string };

export const WAITING = "Ожидает проверки";
export const OPEN_FROM_SDO = "Откройте практику из курса в СДО";

/** расширение → язык, как _LANG_BY_SUFFIX в backend/app/judging/source.py */
const LANG_BY_EXT = new Map([
  [".cpp", "cpp"],
  [".cc", "cpp"],
  [".cxx", "cpp"],
  [".py", "python"],
  [".ipynb", "python"],
  [".c", "c"],
  [".go", "go"],
  [".rs", "rust"],
  [".java", "java"],
]);

/** accept поля файла: все расширения, которые принимает сервер */
export const ACCEPT = [...LANG_BY_EXT.keys()].join(",");

/** язык по расширению файла — как lang_from_filename на бэкенде */
export function langOfFile(name: string): string | null {
  const ext = /\.[^.]*$/.exec(name.toLowerCase())?.[0] ?? "";
  return LANG_BY_EXT.get(ext) ?? null;
}

export function errorText(e: unknown): string {
  if (!(e instanceof ApiError)) return "Нет связи с сервером";
  return e.status === 401 || e.status === 403 ? OPEN_FROM_SDO : e.message;
}

async function orFailed<T>(load: () => Promise<T>): Promise<T | Failed> {
  try {
    return await load();
  } catch (e) {
    return { error: errorText(e) };
  }
}

export const getLesson = (id: string) =>
  orFailed(() => api.get<PracticeOut>(`/api/practices/${id}`));

/** n — номер задачи в практике (как в URL), API — по id задачи */
export const getStudentTask = (id: string, n: number) =>
  orFailed(async () => {
    const practice = await api.get<PracticeOut>(`/api/practices/${id}`);
    const item = practice.tasks.find((t) => t.position === n);
    if (!item) return { practice, task: null, history: null };
    const [task, history] = await Promise.all([
      api.get<TaskOut>(`/api/tasks/${item.id}`),
      api.get<History>(`/api/tasks/${item.id}/submissions`),
    ]);
    return { practice, task, history };
  });

/** файл уходит multipart-ом, код — JSON; оба — с выбранным вариантом языка */
export async function submitSolution(
  taskId: number,
  lang: string,
  source: string | File,
): Promise<HistoryItem> {
  let body: FormData | { lang: string; source: string };
  if (typeof source === "string") body = { lang, source };
  else {
    body = new FormData();
    body.append("file", source);
    body.append("lang", lang);
  }
  const sent = await api.post<Created>(
    `/api/tasks/${taskId}/submissions`,
    body,
  );
  return {
    ...sent,
    filename: typeof source === "string" ? "" : source.name,
    late: false, // shortcut: ответ на отправку не несёт late, в таблице он не виден
    verdicts: null,
  };
}

const ru = (options: Intl.DateTimeFormatOptions, at: string) =>
  new Intl.DateTimeFormat("ru-RU", options).format(new Date(at));
const time = (at: string) => ru({ hour: "2-digit", minute: "2-digit" }, at);

/** «26 нояб., 21:40» */
export const shortWhen = (at: string) =>
  `${ru({ day: "numeric", month: "short" }, at)}, ${time(at)}`;

/** «26 ноября в 21:40» */
export const sentWhen = (at: string) =>
  `${ru({ day: "numeric", month: "long" }, at)} в ${time(at)}`;

/** «3 декабря, 23:59»; с годом — «3 декабря 2026, 23:59» */
export const deadlineText = (at: string, withYear = false) =>
  `${ru({ day: "numeric", month: "long" }, at)}${withYear ? ` ${ru({ year: "numeric" }, at)}` : ""}, ${time(at)}`;

/** 4.5 → «4,5» */
export const num = (value: number) => value.toLocaleString("ru-RU");
