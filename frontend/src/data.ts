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
import { work } from "./demo/work";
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

// shortcut: в демо одна разобранная работа, sid игнорируется до перехода на API
export async function getWork(id: string, _sid: string) {
  const { practice, tasks } = await getPractice(id);
  const student = students.find((s) => s.id === work.studentId)!;
  return {
    practice,
    work,
    student,
    task: tasks.find((t) => t.n === work.task)!,
  };
}
