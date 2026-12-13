import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { ApiTask } from "./api/tasks";

// сервер не отвечает: что видно и остаётся ли введённое
const UNAVAILABLE = "Сервер не отвечает, попробуйте ещё раз";

const task: ApiTask = {
  id: 7,
  position: 1,
  title: "Сумма",
  statement_md: "Сложите два числа",
  examples: [],
  time_limit_ms: 1000,
  memory_mb: 256,
  max_score: 5,
  languages: ["python"],
  scoring: "proportional",
  starred: false,
  reference_lang: "python",
  reference_source: "print(3)",
  rules: {
    forbidden: [],
    passed_topics: null,
    required_method: null,
    forbidden_libs: [],
  },
};
const practice = {
  id: 1,
  title: "Практика 1",
  course: "Алгоритмы",
  tasks: [task],
  rule_catalog: {},
};
const run = (status: string) => [
  {
    id: 1,
    group_id: 4,
    scheduled_at: "2026-12-01T00:00:00Z",
    nightly: false,
    status,
    started_at: null,
    finished_at: null,
    error: null,
  },
];

const P = "GET /api/teacher/practices/1";
let routes: Record<string, () => Response>;
let asked: string[];
const json =
  (body: unknown, status = 200) =>
  () =>
    new Response(JSON.stringify(body), { status });
const proxyDown = () => new Response("<html>502</html>", { status: 502 });
const offline = () => {
  throw new TypeError("Failed to fetch");
};

beforeEach(() => {
  vi.useFakeTimers();
  asked = [];
  routes = {
    [P]: json(practice),
    "GET /api/teacher/tasks/7/tests": json([]),
    "GET /api/teacher/practices/1/generation": json(null),
    "GET /api/teacher/practices/1/groups": json([
      { group_id: 4, name: "БСБО-01-24" },
    ]),
    "GET /api/teacher/practices/1/runs": json(run("running")),
    "GET /api/teacher/practices/1/groups/4/report": json({
      summary: { works: 0, flagged: 0 },
      rows: [],
    }),
    "GET /api/languages": json({ python312: "Python 3.12.3" }),
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    asked.push(key);
    return (routes[key] ?? json({ detail: "нет маршрута" }, 404))();
  });
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const pass = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const click = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await pass();
};

async function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  await pass();
}

describe("страница не загрузилась", () => {
  it.each([
    "/practice/1",
    "/practice/1/task/1",
    "/teacher/practice/1/report",
    "/teacher/practice/1/groups",
    "/teacher/practice/1/tasks",
    "/teacher/practice/1/student/3/task/1",
    "/teacher/practice/1/work/9",
  ])("%s: текст и «Повторить», а не пустая страница", async (path) => {
    for (const broken of [proxyDown, offline]) {
      vi.mocked(fetch).mockImplementation(async () => broken());
      await open(path);
      expect(screen.getByText(UNAVAILABLE)).toBeTruthy();
      expect(screen.getByRole("button", { name: "Повторить" })).toBeTruthy();
      document.body.innerHTML = "";
    }
  });

  it("«Повторить» открывает страницу, когда сервер вернулся", async () => {
    routes[P] = proxyDown;
    await open("/teacher/practice/1/tasks");
    await click("Повторить");
    expect(screen.getByText(UNAVAILABLE)).toBeTruthy();
    routes[P] = json(practice);
    await click("Повторить");
    expect(screen.getByLabelText("Название")).toBeTruthy();
  });
});

describe("сбой, когда страница уже открыта", () => {
  it("перечитывание не удалось — введённое на месте, запрос повторяется сам", async () => {
    await open("/teacher/practice/1/tasks");
    const title = screen.getByLabelText<HTMLInputElement>("Название");
    fireEvent.change(title, { target: { value: "Новое имя" } });
    routes["POST /api/teacher/practices/1/tasks"] = json(task, 201);
    routes[P] = proxyDown;
    fireEvent.click(screen.getByTitle("Добавить задачу"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Новая задача" }));
    await pass();
    expect(screen.queryByText(UNAVAILABLE)).toBeNull();
    expect(title.isConnected && title.value).toBe("Новое имя");

    const second = { ...task, id: 8, position: 2, title: "Вторая" };
    routes[P] = json({ ...practice, tasks: [task, second] });
    await pass(5000);
    expect(screen.getByRole("link", { name: "2" })).toBeTruthy();
  });

  it("тесты не загрузились — добавить и сохранить нельзя, прежние не сотрутся", async () => {
    routes["GET /api/teacher/tasks/7/tests"] = proxyDown;
    await open("/teacher/practice/1/tasks/tests");
    expect(screen.getByText(UNAVAILABLE)).toBeTruthy();
    const add = screen.getByRole<HTMLButtonElement>("button", {
      name: "+ Свой тест",
    });
    expect(add.disabled).toBe(true);
  });

  it("генерация не удалась — текст сервера, тесты и кнопка на месте", async () => {
    const detail = "Нейросеть недоступна, повторите позже";
    routes["POST /api/teacher/tasks/7/tests/generate"] = json({ detail }, 503);
    await open("/teacher/practice/1/tasks/tests");
    await click("⟳ Сгенерировать тесты");
    expect(screen.getByText(detail)).toBeTruthy();
    const again = screen.getByRole<HTMLButtonElement>("button", {
      name: "⟳ Сгенерировать тесты",
    });
    expect(again.disabled).toBe(false);
  });

  it("группы из СДО не пришли — несохранённый дедлайн остаётся", async () => {
    const detail = "Не удалось получить группы из СДО, повторите позже";
    routes["POST /api/teacher/practices/1/groups/sync"] = json({ detail }, 503);
    await open("/teacher/practice/1/groups");
    const deadline =
      screen.getByLabelText<HTMLInputElement>("Дедлайн БСБО-01-24");
    fireEvent.change(deadline, { target: { value: "2026-12-20T23:59" } });
    await click("Обновить из СДО");
    expect(screen.getByText(detail)).toBeTruthy();
    expect(deadline.value).toBe("2026-12-20T23:59");
  });

  it("отчёт: один опрос прогона не прошёл — следующий всё равно будет", async () => {
    await open("/teacher/practice/1/report");
    const runs = () => asked.filter((k) => k.endsWith("/runs")).length;
    const before = runs();
    routes["GET /api/teacher/practices/1/runs"] = offline;
    await pass(5000);
    expect(runs()).toBe(before + 1);
    routes["GET /api/teacher/practices/1/runs"] = json(run("done"));
    const reports = asked.filter((k) => k.endsWith("/report")).length;
    await pass(5000);
    expect(runs()).toBe(before + 2);
    expect(asked.filter((k) => k.endsWith("/report")).length).toBe(reports + 1);
  });

  it("окно материалов: наводка остаётся, свои файлы не пропадают молча", async () => {
    const T = "/api/teacher/practices/1";
    routes[`GET ${T}/materials/tree`] = json({
      nodes: [],
      reason: "СДО не отдало материалы курса, нужен доступ к веб-сервису",
    });
    routes[`GET ${T}/materials/own`] = proxyDown;
    const detail = "Нейросеть не настроена";
    routes[`POST ${T}/generate`] = json({ detail }, 503);
    await open("/teacher/practice/1/tasks");
    fireEvent.click(screen.getByTitle("Добавить задачу"));
    fireEvent.click(
      screen.getByRole("menuitem", { name: "Задача по материалам курса" }),
    );
    await pass();
    expect(screen.getByText(/СДО не отдало материалы/)).toBeTruthy();
    expect(screen.getByText(UNAVAILABLE)).toBeTruthy();
    const dialog = screen.getByRole("dialog");
    const hint = dialog.querySelector("textarea")!;
    fireEvent.change(hint, { target: { value: "сумма чисел" } });
    fireEvent.submit(dialog.closest("form") ?? dialog.querySelector("form")!);
    await pass();
    expect(screen.getByText(detail)).toBeTruthy();
    expect(hint.value).toBe("сумма чисел");
  });
});
