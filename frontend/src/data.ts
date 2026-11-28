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
import type { Submission } from "./demo/types";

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

const AI = "Подозрение на использование ИИ: ";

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
