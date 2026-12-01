import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// ответы в форме backend/app/api/teacher.py
const T = "/api/teacher/practices/1";
const practice = {
  id: 1,
  title: "Практика. Массивы",
  course: "Информатика (демо)",
  tasks: [],
  rule_catalog: {},
};
const group = (group_id: number, name: string) => ({
  group_id,
  name,
  deadline: null,
  strictness: "normal",
  run_hour: null,
});
const run = (id: number, group_id: number, status: string, extra = {}) => ({
  id,
  group_id,
  scheduled_at: "2026-11-28T10:00:00Z",
  nightly: false,
  status,
  started_at: null,
  finished_at: null,
  error: null,
  ...extra,
});
const reportRow = (id: number, submitted: boolean) => ({
  user: { id, name: `Студент ${id}` },
  tasks: [{ task_id: 10, submission_id: submitted ? id : null }],
});

let routes: Record<string, unknown>;
let calls: string[];

beforeEach(() => {
  calls = [];
  routes = {
    "GET /api/me": { name: "Препод", role: "teacher" },
    [`GET ${T}`]: practice,
    [`GET ${T}/groups`]: [group(4, "БСБО-01-24"), group(5, "БСБО-02-24")],
    [`GET ${T}/runs`]: [
      run(2, 5, "failed", { error: "Песочница недоступна" }),
      run(1, 4, "done", { nightly: true }),
    ],
    [`GET ${T}/groups/4/report`]: {
      summary: { works: 2, flagged: 0 },
      rows: [reportRow(1, true), reportRow(2, true), reportRow(3, false)],
    },
    [`GET ${T}/groups/5/report`]: { summary: {}, rows: [] },
    [`POST ${T}/groups/4/run`]: run(3, 4, "queued"),
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const key = `${init?.method ?? "GET"} ${String(input)}`;
    calls.push(key);
    return key in routes
      ? new Response(JSON.stringify(routes[key]))
      : new Response(JSON.stringify({ detail: key }), { status: 404 });
  });
});

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

describe("группы и прогон", () => {
  it("таблица групп: студентов, сдали, последний прогон", async () => {
    renderAt("/teacher/practice/1/groups");
    const rows = await screen.findAllByTestId("group-row");
    expect(rows).toHaveLength(2);
    await waitFor(() =>
      expect(
        within(rows[0])
          .getAllByRole("cell")
          .slice(0, 3)
          .map((c) => c.textContent),
      ).toEqual(["БСБО-01-24", "3", "2"]),
    );
    expect(rows[0].textContent).toContain("Готово");
    expect(rows[1].textContent).toContain("Ошибка");
  });

  it("история прогонов — таблицей, с текстом ошибки", async () => {
    renderAt("/teacher/practice/1/groups");
    const history = await screen.findByTestId("runs");
    const rows = within(history).getAllByRole("row").slice(1);
    expect(
      rows.map((r) => within(r).getAllByRole("cell")[0].textContent),
    ).toEqual(["БСБО-02-24", "БСБО-01-24"]);
    expect(rows[0].textContent).toContain("Песочница недоступна");
    expect(rows[1].textContent).toContain("По расписанию");
  });

  it("«Запустить прогон» запускает прогон своей группы", async () => {
    renderAt("/teacher/practice/1/groups");
    const [row] = await screen.findAllByTestId("group-row");
    await userEvent.click(
      within(row).getByRole("button", { name: "Запустить прогон" }),
    );
    await waitFor(() => expect(calls).toContain(`POST ${T}/groups/4/run`));
  });
});
