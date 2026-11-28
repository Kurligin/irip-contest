import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import {
  beforeEach,
  describe,
  expect,
  it,
  vi,
  type MockInstance,
} from "vitest";
import { App } from "./App";

// ответы в форме backend/app/api/teacher.py
const task = (id: number, position: number, title: string) => ({
  id,
  position,
  title,
  statement_md: "",
  examples: [],
  time_limit_ms: 1000,
  memory_mb: 256,
  max_score: 5,
  languages: ["python"],
  scoring: "proportional",
  starred: false,
  reference_lang: null,
  reference_source: null,
  rules: {},
});
const practice = {
  id: 1,
  title: "Практика. Массивы",
  tasks: [task(10, 0, "Сумма"), task(11, 1, "Слияние")],
};
const groups = [
  {
    group_id: 5,
    name: "ИКБО-01-26",
    deadline: null,
    strictness: "normal",
    run_hour: null,
  },
];
const result = (
  task_id: number,
  submission_id: number | null,
  score: number | null,
  ai_level: string | null = null,
) => ({
  task_id,
  submission_id,
  passed: 1,
  total: 2,
  failed_labels: [],
  score,
  late: false,
  ai_level,
  findings: [],
  similar_to: [],
});
const row = (
  id: number,
  name: string,
  tasks: ReturnType<typeof result>[],
  extra: object = {},
) => ({
  user: { id, name },
  tasks,
  prelim_score: null,
  final_score: null,
  comment: null,
  locked_in_person: false,
  published_at: null,
  ...extra,
});
const report = {
  summary: { works: 3, flagged: 1 },
  rows: [
    row(
      1,
      "Орлова Полина",
      [result(10, 100, 5, "strong"), result(11, 101, 3)],
      {
        prelim_score: 8,
        comment: "ок",
      },
    ),
    row(2, "Петров Иван", [result(10, 102, 4), result(11, null, null)], {
      final_score: 9,
      locked_in_person: true,
    }),
    row(3, "Яковлев Олег", [result(10, null, null), result(11, null, null)]),
  ],
};
const verdict = (
  position: number,
  label: string,
  v: string,
  time_ms: number,
  memory_kb: number,
) => ({
  id: position + 1,
  position,
  label,
  kind: "custom",
  input: "",
  expected: "",
  valid: true,
  invalid_reason: "",
  verdict: v,
  time_ms,
  memory_kb,
});
const submission = {
  id: 101,
  user: { id: 1, name: "Орлова Полина" },
  task_id: 11,
  lang: "python",
  source: "import heapq\nprint(1)",
  filename: "main.py",
  created_at: "2026-11-20T15:10:00Z",
  late: false,
  status: "done",
  tests: [
    verdict(0, "пример", "OK", 50, 9216),
    verdict(1, "свой", "WA", 12, 3000),
  ],
  ai_level: "none",
  findings: [],
  reasons: [],
  similar_to: [],
};

type Reply = { status?: number; body: unknown };
let routes: Record<string, Reply>;
let fetchMock: MockInstance<typeof fetch>;

const json = ({ status = 200, body }: Reply) =>
  new Response(JSON.stringify(body), { status });

beforeEach(() => {
  const T = "/api/teacher/practices/1";
  routes = {
    "GET /api/me": { body: { name: "Орлова Полина", role: "teacher" } },
    [`GET ${T}`]: { body: practice },
    [`GET ${T}/groups`]: { body: groups },
    [`GET ${T}/groups/5/report`]: { body: report },
    [`GET ${T}/runs`]: { body: [] },
    "GET /api/teacher/submissions/101": { body: submission },
  };
  fetchMock = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input, init) => {
      const key = `${init?.method ?? "GET"} ${String(input)}`;
      return json(routes[key] ?? { status: 404, body: { detail: key } });
    });
});

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

/** тело последнего запроса method url */
const sent = (method: string, url: string) => {
  const call = fetchMock.mock.calls
    .filter(([u, i]) => String(u) === url && i?.method === method)
    .at(-1);
  return call && JSON.parse(String(call[1]?.body ?? "null"));
};

describe("отчёт на живом API", () => {
  it("сводка из API и фильтр «только с флагами»", async () => {
    renderAt("/teacher/practice/1/report");
    expect(await screen.findAllByTestId("student-row")).toHaveLength(3);
    const summary = screen.getByTestId("summary").textContent;
    expect(summary).toContain("3 работ");
    expect(summary).toContain("1 с флагами");
    expect((await screen.findByTitle("Орлова Полина")).textContent).toBe("ОП");
    await userEvent.click(screen.getByLabelText("только с флагами"));
    const rows = screen.getAllByTestId("student-row");
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain("Орлова Полина");
    expect(
      screen.getByText("1. Сумма: Подозрение на использование ИИ: сильное"),
    ).toBeTruthy();
  });

  it("несданное — прочерк, сданное — ссылка на работу", async () => {
    renderAt("/teacher/practice/1/report");
    const row = (await screen.findAllByTestId("student-row"))[1];
    expect(within(row).getAllByRole("link")).toHaveLength(1);
    expect(row.textContent).toContain("—");
  });

  it("выставлено очно: 🔒, балл не редактируется и не отправляется", async () => {
    routes["PUT /api/teacher/grades/2/1"] = {
      body: { final_score: 9, final_comment: "очно", locked_in_person: true },
    };
    renderAt("/teacher/practice/1/report");
    const total = (await screen.findAllByTestId("total"))[1];
    expect(total.textContent).toContain("9");
    expect(total.textContent).toContain("🔒");
    await userEvent.click(total);
    expect((screen.getByRole("spinbutton") as HTMLInputElement).disabled).toBe(
      true,
    );
    await userEvent.type(screen.getByRole("textbox"), "очно");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/2/1")).toEqual({
      final_comment: "очно",
      locked_in_person: true,
    });
    expect(await screen.findByText("очно")).toBeTruthy();
  });

  it("правка итога шлёт PUT и ставит ✎", async () => {
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: 7, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/report");
    const total = (await screen.findAllByTestId("total"))[0];
    expect(total.textContent).toContain("8");
    await userEvent.click(total);
    const input = screen.getByRole("spinbutton");
    await userEvent.clear(input);
    await userEvent.type(input, "7");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/1/1")).toEqual({
      final_score: 7,
      final_comment: "ок",
      locked_in_person: false,
    });
    const edited = (await screen.findAllByTestId("total"))[0];
    expect(within(edited).getByTitle("Изменено вручную")).toBeTruthy();
  });

  it("публикация → «Отправлено: N, пропущено очных: K»", async () => {
    routes["POST /api/teacher/practices/1/groups/5/publish"] = {
      body: { sent: 1, skipped_locked: 1, skipped_overridden: 0, failed: 0 },
    };
    renderAt("/teacher/practice/1/report");
    await userEvent.click(
      await screen.findByRole("button", { name: "Выставить в журнал" }),
    );
    expect(
      await screen.findByText("Отправлено: 1, пропущено очных: 1"),
    ).toBeTruthy();
  });

  it("публикация 503 → текст detail", async () => {
    routes["POST /api/teacher/practices/1/groups/5/publish"] = {
      status: 503,
      body: { detail: "Moodle недоступен, повторите позже" },
    };
    renderAt("/teacher/practice/1/report");
    await userEvent.click(
      await screen.findByRole("button", { name: "Выставить в журнал" }),
    );
    expect(
      await screen.findByText("Moodle недоступен, повторите позже"),
    ).toBeTruthy();
  });

  it("«Запустить сейчас» ставит прогон и показывает статус", async () => {
    routes["POST /api/teacher/practices/1/groups/5/run"] = {
      status: 201,
      body: {
        id: 7,
        group_id: 5,
        scheduled_at: "2026-11-28T10:00:00Z",
        nightly: false,
        status: "queued",
        started_at: null,
        finished_at: null,
        error: null,
      },
    };
    renderAt("/teacher/practice/1/report");
    const button = await screen.findByRole("button", {
      name: "▶ Запустить сейчас",
    });
    await userEvent.click(button);
    expect(await screen.findByText("В очереди")).toBeTruthy();
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it("без сессии — «Откройте практику из курса в СДО»", async () => {
    routes["GET /api/teacher/practices/1"] = {
      status: 401,
      body: { detail: "Не авторизован" },
    };
    renderAt("/teacher/practice/1/report");
    expect(
      await screen.findByText("Откройте практику из курса в СДО"),
    ).toBeTruthy();
  });
});

describe("работа студента на живом API", () => {
  const heading = () => screen.findByRole("heading", { level: 2 });

  it("код, вердикты по тестам, время и память из ответа", async () => {
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    expect((await heading()).textContent).toBe(
      "Орлова Полина · Задача 2. Слияние",
    );
    expect(screen.getByText("import heapq")).toBeTruthy();
    expect(screen.getByText("1 / 2")).toBeTruthy();
    expect(screen.getByText("0,05 с из 1 с")).toBeTruthy();
    expect(screen.getByText("9 МБ из 256 МБ")).toBeTruthy();
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => r.textContent)).toEqual([
      "пример✓0,05 с9 МБ",
      "свой✗0,012 с3 МБ",
    ]);
  });

  it("сохранение балла задачи шлёт PUT итога практики", async () => {
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: 7, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/student/1/task/2");
    await heading();
    const input = screen.getByRole("spinbutton");
    await userEvent.clear(input);
    await userEvent.type(input, "2");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    // итог 8, задача 3 → 2: итог практики 7
    expect(sent("PUT", "/api/teacher/grades/1/1")).toEqual({
      final_score: 7,
      final_comment: "ок",
      locked_in_person: false,
    });
    expect(await screen.findByText("Сохранено")).toBeTruthy();
  });

  it("«Следующий студент» — следующий по отчёту", async () => {
    routes["GET /api/teacher/submissions/100"] = {
      body: { ...submission, id: 100, task_id: 10 },
    };
    routes["GET /api/teacher/submissions/102"] = {
      body: { ...submission, id: 102, task_id: 10 },
    };
    renderAt("/teacher/practice/1/student/1/task/1");
    await heading();
    await userEvent.click(screen.getByText("Следующий студент ►"));
    expect((await heading()).textContent).toBe("Петров Иван · Задача 1. Сумма");
  });

  it("адрес work/:sid открывает работу по отправке", async () => {
    renderAt("/teacher/practice/1/work/101");
    expect((await heading()).textContent).toBe(
      "Орлова Полина · Задача 2. Слияние",
    );
  });
});
