// Кто вошёл и разбор строки флага; запросы к API — в api/.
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
