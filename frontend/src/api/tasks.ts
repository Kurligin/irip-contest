// Задача, тесты, эталон и группы преподавателя: формы — из backend/app/api/teacher.py.
import { api, ApiError } from "./http";

export type Rules = {
  forbidden: string[];
  passed_topics: string[] | null;
  required_method: string | null;
  forbidden_libs: string[];
};

export type ApiTask = {
  id: number;
  position: number;
  title: string;
  statement_md: string;
  examples: { input: string; output: string }[];
  time_limit_ms: number;
  memory_mb: number;
  max_score: number;
  languages: string[];
  scoring: "proportional" | "all_or_nothing";
  starred: boolean;
  reference_lang: string | null;
  reference_source: string | null;
  /** «Python 3.12.3»: язык эталона с версией, как его гоняет сервер */
  reference_name?: string | null;
  rules: Rules;
  /** черновик из генерации по материалам: студенты не видят до публикации */
  draft?: boolean;
  draft_note?: string;
};

export type TaskBody = Omit<
  ApiTask,
  "id" | "position" | "reference_lang" | "reference_source"
>;

export type ApiPractice = {
  id: number;
  title: string;
  course: string;
  tasks: ApiTask[];
  /** id конструкции → подпись */
  rule_catalog: Record<string, string>;
};

export type TestKind =
  "example" | "killer" | "easy" | "medium" | "edge" | "custom";

export type ApiTest = {
  id: number;
  position: number;
  label: string;
  kind: TestKind;
  input: string;
  expected: string;
  valid: boolean;
  invalid_reason: string;
  /** что вывел эталон, когда он не согласен с ответом преподавателя */
  reference_output: string | null;
  /** false — ответ ждёт эталона: песочница была недоступна */
  ref_checked: boolean;
  /** ввод или ответ обрезаны; полный текст — getTest */
  truncated: boolean;
  input_size: number;
  expected_size: number;
};

/** без input/expected у теста с id сервер оставляет его прежний текст */
export type TestBody = {
  id?: number;
  label: string;
  kind: TestKind;
  input?: string;
  expected?: string;
  valid: boolean;
  invalid_reason: string;
};

export type Strictness = "soft" | "normal" | "strict";

export type GroupSettings = {
  group_id: number;
  name: string;
  deadline: string | null;
  strictness: Strictness;
  run_hour: number | null;
  /** студентов в группе и сколько из них сдали хоть одну задачу */
  students: number;
  submitted: number;
};

export type Run = {
  id: number;
  group_id: number;
  scheduled_at: string;
  nightly: boolean;
  status: "queued" | "running" | "done" | "failed";
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
};

const T = "/api/teacher";

export const getTeacherPractice = (id: string) =>
  api.get<ApiPractice>(`${T}/practices/${id}`);
export const renamePractice = (id: string, title: string) =>
  api.put<ApiPractice>(`${T}/practices/${id}`, { title });
export const addTask = (id: string, body: Partial<TaskBody>) =>
  api.post<ApiTask>(`${T}/practices/${id}/tasks`, body);
export const saveTask = (taskId: number, body: TaskBody) =>
  api.put<ApiTask>(`${T}/tasks/${taskId}`, body);
export const deleteTask = (taskId: number) => api.del(`${T}/tasks/${taskId}`);

export const saveReference = (taskId: number, lang: string, source: string) =>
  api.put<ApiTask>(`${T}/tasks/${taskId}/reference`, { lang, source });
export const generateReference = (taskId: number, lang: string) =>
  api.post<{ lang: string; source: string; example_outputs: string[] }>(
    `${T}/tasks/${taskId}/reference/generate?lang=${lang}`,
  );

export const getTests = (taskId: number) =>
  api.get<ApiTest[]>(`${T}/tasks/${taskId}/tests`);
export const getTest = (testId: number) =>
  api.get<Omit<ApiTest, "truncated" | "input_size" | "expected_size">>(
    `${T}/tests/${testId}`,
  );
export const saveTests = (taskId: number, body: TestBody[]) =>
  api.put<ApiTest[]>(`${T}/tasks/${taskId}/tests`, body);
/** эталон не согласен с ответом: оставить ответ преподавателя */
export const keepOwnAnswer = (testId: number) =>
  api.post<ApiTest>(`${T}/tests/${testId}/keep`);
/** эталон не согласен с ответом: взять ответ эталона */
export const takeReferenceAnswer = (testId: number) =>
  api.post<ApiTest>(`${T}/tests/${testId}/take-reference`);
export const generateTests = (taskId: number) =>
  api.post<ApiTest[]>(`${T}/tasks/${taskId}/tests/generate`);

export const getGroups = (id: string) =>
  api.get<GroupSettings[]>(`${T}/practices/${id}/groups`);
export const saveGroups = (
  id: string,
  body: Omit<GroupSettings, "name" | "students" | "submitted">[],
) => api.put<GroupSettings[]>(`${T}/practices/${id}/groups`, body);
export const syncGroups = (id: string) =>
  api.post<{ groups: number }>(`${T}/practices/${id}/groups/sync`);
export const getRuns = (id: string) =>
  api.get<Run[]>(`${T}/practices/${id}/runs`);
export const runNow = (id: string, groupId: number) =>
  api.post<Run>(`${T}/practices/${id}/groups/${groupId}/run`);

export const SDO = "Откройте практику из курса в СДО";

/** текст ошибки рядом с действием */
export function errorText(e: unknown): string {
  if (!(e instanceof ApiError)) return "Сервер недоступен, повторите позже";
  return e.status === 401 || e.status === 403 ? SDO : e.message;
}

/** заголовок для TeacherLayout; раздела курса API не отдаёт */
export const layoutPractice = (p: ApiPractice) => ({
  title: p.title,
  course: p.course,
  section: "",
});

export const LANG_LABEL: Record<string, string> = {
  python: "Python 3",
  cpp: "C++ 17",
  go: "Go",
};

/** для useLoad: ошибка загрузки — текстом, а не необработанным отказом */
export const orError = <T>(p: Promise<T>): Promise<T | { error: string }> =>
  p.catch((e: unknown) => ({ error: errorText(e) }));
