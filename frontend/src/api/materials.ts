// Задачи по материалам курса: формы — из backend/app/api/materials.py.
import { api } from "./http";
import type { ApiTask } from "./tasks";

export type MaterialNode = {
  id: string;
  kind: "section" | "module" | "file";
  type: string;
  name: string;
  path: string;
  /** false — серым, без галочки */
  has_text: boolean;
  checked: boolean;
  children: MaterialNode[];
};

export type OwnMaterial = {
  id: number;
  name: string;
  chars: number;
  created_at: string;
};

export type Difficulty = "easy" | "medium" | "hard";

export type GenerateBody = {
  material_ids: string[];
  own_ids: number[];
  prompt: string;
  difficulty: Difficulty;
  count: number;
};

export type Job = {
  id: number;
  practice_id: number;
  status: "running" | "done" | "failed";
  /** «Пишу условие задачи 1 из 2…» */
  stage: string;
  task_ids: number[];
  skipped: string[];
  error: string;
  created_at: string;
  finished_at: string | null;
};

const T = "/api/teacher";

export const getTree = (id: string) =>
  api.get<{ nodes: MaterialNode[]; reason: string | null }>(
    `${T}/practices/${id}/materials/tree`,
  );
export const getOwn = (id: string) =>
  api.get<OwnMaterial[]>(`${T}/practices/${id}/materials/own`);
export function uploadOwn(id: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return api.post<OwnMaterial>(`${T}/practices/${id}/materials/own`, form);
}
export const deleteOwn = (materialId: number) =>
  api.del(`${T}/materials/${materialId}`);

export const generate = (id: string, body: GenerateBody) =>
  api.post<Job>(`${T}/practices/${id}/generate`, body);
export const getJob = (jobId: number) =>
  api.get<Job>(`${T}/generation/${jobId}`);
export const getLastJob = (id: string) =>
  api.get<Job | null>(`${T}/practices/${id}/generation`);

export const publishTask = (taskId: number) =>
  api.post<ApiTask>(`${T}/tasks/${taskId}/publish`);
