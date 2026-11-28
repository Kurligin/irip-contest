// Единая точка доступа к данным. Пока — демо-фикстуры; функции потом станут запросами к API.
import { groups, tests, testsMeta } from "./demo/teacher";
import {
  passedTopics,
  practice,
  referenceCode,
  ruleCatalog,
  sampleCode,
  tasks,
} from "./demo/practice";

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
