import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { ApiPractice, ApiTask, ApiTest, GroupSettings } from "./api/tasks";

// ответы — в форме backend/app/api/teacher.py
const task: ApiTask = {
  id: 7,
  position: 1,
  title: "Сумма",
  statement_md: "Сложите два числа",
  examples: [{ input: "1 2\n", output: "3\n" }],
  time_limit_ms: 1000,
  memory_mb: 256,
  max_score: 5,
  languages: ["cpp", "python"],
  scoring: "proportional",
  starred: false,
  reference_lang: "python",
  reference_source: "print(3)",
  reference_name: "Python 3.12.3",
  rules: {
    forbidden: ["call:sorted"],
    passed_topics: null,
    required_method: null,
    forbidden_libs: ["heapq"],
  },
};

const practice: ApiPractice = {
  id: 1,
  title: "Практика 1",
  course: "Алгоритмы",
  tasks: [task],
  rule_catalog: {
    recursion: "рекурсия",
    builtin_sort: "встроенная сортировка",
  },
};

const test = (over: Partial<ApiTest>): ApiTest => ({
  id: 1,
  position: 1,
  label: "пример",
  kind: "example",
  input: "1 2\n",
  expected: "3",
  valid: true,
  invalid_reason: "",
  reference_output: null,
  ref_checked: true,
  truncated: false,
  input_size: 4,
  expected_size: 1,
  ...over,
});

const tests: ApiTest[] = [
  test({}),
  test({
    id: 2,
    position: 2,
    label: "ноль",
    kind: "edge",
    input: "0 0\n",
    expected: "",
    valid: false,
    invalid_reason: "эталон: TLE",
  }),
  test({
    id: 3,
    position: 3,
    label: "убойный",
    kind: "killer",
    input: "1".repeat(2000),
    truncated: true,
    input_size: 1_000_000,
  }),
];

const groups: GroupSettings[] = [
  {
    group_id: 4,
    name: "БСБО-01-24",
    deadline: "2026-12-01T20:59:00Z",
    strictness: "normal",
    run_hour: 3,
    students: 0,
    submitted: 0,
  },
];

type Call = { method: string; url: string; body: unknown };
let calls: Call[];
let routes: Record<string, () => Response | Promise<Response>>;

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status });

beforeEach(() => {
  calls = [];
  routes = {
    "GET /api/me": () => json({ name: "Препод", role: "teacher" }),
    "GET /api/teacher/practices/1": () => json(practice),
    "GET /api/teacher/tasks/7/tests": () => json(tests),
    "GET /api/teacher/practices/1/groups": () => json(groups),
    "GET /api/teacher/practices/1/runs": () => json([]),
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const method = init?.method ?? "GET";
    const url = String(input);
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, url, body });
    const route = routes[`${method} ${url}`];
    return route ? route() : json({ detail: "нет маршрута" }, 404);
  });
});

const sent = (method: string, url: string) =>
  calls.filter((c) => c.method === method && c.url === url);

function Where() {
  return <span data-testid="where">{useLocation().pathname}</span>;
}

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Where />
    </MemoryRouter>,
  );
}

const isActive = (name: string) =>
  screen.getByRole("link", { name }).classList.contains("active");

describe("вкладки практики", () => {
  it("/teacher/practice/:id открывает «Ответы на задание»", async () => {
    renderAt("/teacher/practice/1");
    await waitFor(() =>
      expect(screen.getByTestId("where").textContent).toBe(
        "/teacher/practice/1/report",
      ),
    );
  });

  it("порядок: «Ответы на задание», «Группы и прогон», «Задачи»", async () => {
    renderAt("/teacher/practice/1/tasks");
    await screen.findByLabelText("Название");
    const tabs = document.querySelectorAll("nav.tabs:not(.sub) a");
    expect([...tabs].map((a) => a.textContent)).toEqual([
      "Ответы на задание",
      "Группы и прогон",
      "Задачи",
    ]);
    expect(isActive("Задачи")).toBe(true);
    expect(isActive("Условие")).toBe(true);
  });

  it("старый /tests ведёт на «Задачи» → «Тесты»", async () => {
    renderAt("/teacher/practice/1/tests");
    await screen.findByText("✕ эталон: TLE");
    expect(screen.getByTestId("where").textContent).toBe(
      "/teacher/practice/1/tasks/tests",
    );
    expect(isActive("Задачи")).toBe(true);
    expect(isActive("Тесты")).toBe(true);
    expect(isActive("Условие")).toBe(false);
  });

  it("выбранная задача сохраняется при смене подвкладки", async () => {
    const other: ApiTask = { ...task, id: 8, position: 2, title: "Разность" };
    routes["GET /api/teacher/practices/1"] = () =>
      json({ ...practice, tasks: [task, other] });
    routes["GET /api/teacher/tasks/8/tests"] = () =>
      json([test({ id: 9, label: "свой второй" })]);
    renderAt("/teacher/practice/1/tasks");
    await screen.findByDisplayValue("Сумма");
    await userEvent.click(screen.getByTitle("Следующая"));
    expect(await screen.findByDisplayValue("Разность")).toBeTruthy();
    await userEvent.click(screen.getByRole("link", { name: "Тесты" }));
    expect(await screen.findByText("свой второй")).toBeTruthy();
  });

  it("старый /task ведёт на «Задачи» → «Условие»", async () => {
    renderAt("/teacher/practice/1/task");
    await screen.findByLabelText("Название");
    expect(screen.getByTestId("where").textContent).toBe(
      "/teacher/practice/1/tasks",
    );
  });
});

describe("задание", () => {
  it("сохранение шлёт PUT с лимитами и правилами", async () => {
    routes["PUT /api/teacher/tasks/7"] = () => json(task);
    renderAt("/teacher/practice/1/tasks");
    await userEvent.click(
      await screen.findByRole("link", { name: "Настройки" }),
    );
    const time = await screen.findByLabelText("Время, с");
    await userEvent.clear(time);
    await userEvent.type(time, "2");
    await userEvent.type(
      screen.getByPlaceholderText("+ функция, модуль или конструкция"),
      "рекурсия{Enter}",
    );
    await userEvent.click(screen.getByLabelText("встроенная сортировка"));
    await userEvent.click(screen.getByText("Сохранить задание"));
    await waitFor(() =>
      expect(sent("PUT", "/api/teacher/tasks/7")).toHaveLength(1),
    );
    const body = sent("PUT", "/api/teacher/tasks/7")[0].body as ApiTask;
    // «Условие» скрыто, но его поля тоже уходят в PUT
    expect(body.title).toBe("Сумма");
    expect(body.statement_md).toBe("Сложите два числа");
    expect(body.time_limit_ms).toBe(2000);
    expect(body.memory_mb).toBe(256);
    expect(body.rules.forbidden).toEqual(["call:sorted", "recursion"]);
    expect(body.rules.forbidden_libs).toEqual(["heapq"]);
    expect(body.rules.passed_topics).toEqual(["builtin_sort"]);
    // эталон не менялся — песочницу не гоняем
    expect(sent("PUT", "/api/teacher/tasks/7/reference")).toHaveLength(0);
    expect(await screen.findByText("Сохранено")).toBeTruthy();
  });

  it("языки — флажками вариантов с версиями, невидимые не теряются", async () => {
    routes["GET /api/teacher/practices/1"] = () =>
      json({ ...practice, tasks: [{ ...task, languages: ["cpp17", "go"] }] });
    routes["GET /api/languages"] = () =>
      json({ cpp17: "C++17, GCC 14.2", cpp20: "C++20, GCC 14.2" });
    routes["PUT /api/teacher/tasks/7"] = () => json(task);
    renderAt("/teacher/practice/1/task");
    const cpp20 =
      await screen.findByLabelText<HTMLInputElement>("C++20, GCC 14.2");
    expect(cpp20.checked).toBe(false);
    expect(
      screen.getByLabelText<HTMLInputElement>("C++17, GCC 14.2").checked,
    ).toBe(true);
    await userEvent.click(cpp20);
    await userEvent.click(screen.getByText("Сохранить задание"));
    await waitFor(() =>
      expect(sent("PUT", "/api/teacher/tasks/7")).toHaveLength(1),
    );
    // темы не отмечены — пройденное не проверяется
    expect(
      (sent("PUT", "/api/teacher/tasks/7")[0].body as ApiTask).rules
        .passed_topics,
    ).toBeNull();
    const body = sent("PUT", "/api/teacher/tasks/7")[0].body as ApiTask;
    expect(body.languages).toEqual(["cpp17", "cpp20", "go"]);
  });

  it("примеры — столбцы «Ввод» и «Вывод»", async () => {
    renderAt("/teacher/practice/1/tasks");
    expect(await screen.findByLabelText("Ввод примера 1")).toBeTruthy();
    expect(screen.getByLabelText("Вывод примера 1")).toBeTruthy();
    expect(screen.getByTestId("examples-head").textContent).toBe("ВводВывод");
  });

  it("эталон на «Тестах» — с версией, как языки в настройках", async () => {
    renderAt("/teacher/practice/1/tasks/tests");
    expect(
      await screen.findByText("Эталонное решение: Python 3.12.3"),
    ).toBeTruthy();
  });

  it("без сессии — «Откройте практику из курса в СДО»", async () => {
    routes["GET /api/teacher/practices/1"] = () => json({ detail: "x" }, 401);
    renderAt("/teacher/practice/1/tasks");
    expect(
      await screen.findByText("Откройте практику из курса в СДО"),
    ).toBeTruthy();
  });
});

describe("несохранённые правки", () => {
  const exIn = () =>
    [
      ...document.querySelectorAll<HTMLTextAreaElement>(
        'textarea[name="ex_in"]',
      ),
    ].map((t) => t.value);

  it("правки тестов переживают смену подвкладки", async () => {
    renderAt("/teacher/practice/1/tasks/tests");
    await screen.findByText("✕ эталон: TLE");
    await userEvent.click(screen.getByRole("button", { name: "+ Свой тест" }));
    const before = screen.getAllByText("Свой тест").length;
    await userEvent.click(screen.getByRole("link", { name: "Условие" }));
    await userEvent.click(screen.getByRole("link", { name: "Тесты" }));
    expect(screen.getAllByText("Свой тест")).toHaveLength(before);
  });

  it("эталон с «Тестов» не стирает правки условия и заменяет черновик", async () => {
    const fresh = { ...task, reference_source: "print(1 + 2)" };
    routes["POST /api/teacher/tasks/7/reference/generate?lang=python"] = () =>
      json({
        lang: "python",
        source: fresh.reference_source,
        example_outputs: [],
      });
    routes["PUT /api/teacher/tasks/7/reference"] = () => {
      routes["GET /api/teacher/practices/1"] = () =>
        json({ ...practice, tasks: [fresh] });
      return json(fresh);
    };
    renderAt("/teacher/practice/1/tasks");
    const title = await screen.findByDisplayValue("Сумма");
    await userEvent.clear(title);
    await userEvent.type(title, "Сумма двух");
    await userEvent.type(screen.getByDisplayValue("print(3)"), " # черновик");
    await userEvent.click(screen.getByRole("link", { name: "Тесты" }));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await userEvent.click(
      screen.getByRole("button", { name: "Сгенерировать" }),
    );
    await userEvent.click(screen.getByRole("link", { name: "Условие" }));
    expect(await screen.findByDisplayValue("print(1 + 2)")).toBeTruthy();
    expect(screen.getByDisplayValue("Сумма двух")).toBeTruthy();
  });

  it("эталон есть — «Сгенерировать» спрашивает, отказ ничего не трогает", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    renderAt("/teacher/practice/1/tasks/tests");
    await userEvent.click(
      await screen.findByRole("button", { name: "Сгенерировать" }),
    );
    expect(confirm).toHaveBeenCalledWith(
      "Заменить эталонное решение сгенерированным? Текущий эталон пропадёт.",
    );
    expect(
      sent("POST", "/api/teacher/tasks/7/reference/generate?lang=python"),
    ).toHaveLength(0);
    expect(sent("PUT", "/api/teacher/tasks/7/reference")).toHaveLength(0);
  });

  it("эталона нет — генерация без вопроса", async () => {
    const confirm = vi.spyOn(window, "confirm");
    routes["GET /api/teacher/practices/1"] = () =>
      json({
        ...practice,
        tasks: [{ ...task, reference_lang: null, reference_source: null }],
      });
    routes["POST /api/teacher/tasks/7/reference/generate?lang=python"] = () =>
      json({ lang: "python", source: "print(3)", example_outputs: [] });
    routes["PUT /api/teacher/tasks/7/reference"] = () => json(task);
    renderAt("/teacher/practice/1/tasks/tests");
    await userEvent.click(
      await screen.findByRole("button", { name: "Сгенерировать" }),
    );
    await waitFor(() =>
      expect(sent("PUT", "/api/teacher/tasks/7/reference")).toHaveLength(1),
    );
    expect(confirm).not.toHaveBeenCalled();
  });

  it("после своего сохранения форма берёт свежие данные", async () => {
    const saved = {
      ...task,
      examples: [...task.examples, { input: "5 5\n", output: "10\n" }],
    };
    routes["PUT /api/teacher/tasks/7"] = () => {
      routes["GET /api/teacher/practices/1"] = () =>
        json({ ...practice, tasks: [saved] });
      return json(saved);
    };
    renderAt("/teacher/practice/1/tasks");
    await screen.findByDisplayValue("Сумма");
    await userEvent.click(
      screen.getByRole("button", { name: "+ Добавить пример" }),
    );
    fireEvent.change(document.querySelectorAll('textarea[name="ex_in"]')[1], {
      target: { value: "5 5\n" },
    });
    await userEvent.click(
      screen.getByRole("button", { name: "Сохранить задание" }),
    );
    await screen.findByText("Сохранено");
    // добавленный пример пришёл с сервера и не задвоился пустым полем
    await waitFor(() => expect(exIn()).toEqual(["1 2\n", "5 5\n"]));
  });
});

describe("тесты", () => {
  it("генерация: кнопка заблокирована, 409 — текстом detail", async () => {
    let answer!: (r: Response) => void;
    routes["POST /api/teacher/tasks/7/tests/generate"] = () =>
      new Promise((resolve) => (answer = resolve));
    renderAt("/teacher/practice/1/tasks/tests");
    await userEvent.click(await screen.findByText("⟳ Сгенерировать тесты"));
    const busy = screen.getByRole("button", { name: "Генерируем…" });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    answer(
      json({ detail: "Идёт проверка, попробуйте после её окончания" }, 409),
    );
    expect(
      await screen.findByText("Идёт проверка, попробуйте после её окончания"),
    ).toBeTruthy();
    const again = screen.getByRole("button", { name: "⟳ Сгенерировать тесты" });
    expect((again as HTMLButtonElement).disabled).toBe(false);
  });

  it("503 при генерации — текстом detail", async () => {
    routes["POST /api/teacher/tasks/7/tests/generate"] = () =>
      json({ detail: "Нейросеть не вернула тесты, попробуйте ещё раз" }, 503);
    renderAt("/teacher/practice/1/tasks/tests");
    await userEvent.click(await screen.findByText("⟳ Сгенерировать тесты"));
    expect(
      await screen.findByText("Нейросеть не вернула тесты, попробуйте ещё раз"),
    ).toBeTruthy();
  });

  it("невалидный — с причиной; обрезанный помечен и открывается целиком", async () => {
    const full = "1".repeat(5000);
    routes["GET /api/teacher/tests/3"] = () =>
      json({ ...tests[2], input: full });
    renderAt("/teacher/practice/1/tasks/tests");
    expect(await screen.findByText("✕ эталон: TLE")).toBeTruthy();
    await userEvent.click(screen.getByText(/Показать полностью/));
    await waitFor(() =>
      expect(screen.getByText(full, { selector: "pre" })).toBeTruthy(),
    );
  });

  it("сохранение не шлёт обрезанный ввод", async () => {
    routes["PUT /api/teacher/tasks/7/tests"] = () => json(tests);
    renderAt("/teacher/practice/1/tasks/tests");
    await screen.findByText("✕ эталон: TLE");
    await userEvent.click(screen.getByText("Сохранить тесты"));
    await waitFor(() =>
      expect(sent("PUT", "/api/teacher/tasks/7/tests")).toHaveLength(1),
    );
    const body = sent("PUT", "/api/teacher/tasks/7/tests")[0].body as {
      id: number;
      input?: string;
    }[];
    expect(body.map((t) => t.id)).toEqual([1, 2, 3]);
    expect(body.every((t) => t.input === undefined)).toBe(true);
  });
});

describe("свой тест и эталон", () => {
  const wrong = test({
    id: 4,
    position: 4,
    label: "мой",
    kind: "custom",
    input: "2 3\n",
    expected: "6",
    valid: false,
    invalid_reason: "ответ не совпадает с эталоном",
    reference_output: "5\n",
  });

  beforeEach(() => {
    routes["GET /api/teacher/tasks/7/tests"] = () => json([...tests, wrong]);
  });

  it("оба ответа рядом; «Взять ответ эталона» ставит его ответ", async () => {
    routes["POST /api/teacher/tests/4/take-reference"] = () =>
      json({
        ...wrong,
        expected: "5\n",
        valid: true,
        invalid_reason: "",
        reference_output: null,
      });
    renderAt("/teacher/practice/1/tasks/tests");
    expect(
      await screen.findByText("✕ ответ не совпадает с эталоном"),
    ).toBeTruthy();
    expect(screen.getByText("Ваш ответ")).toBeTruthy();
    expect(screen.getByText("5", { selector: "pre" })).toBeTruthy();
    expect(screen.getByText("6", { selector: "pre" })).toBeTruthy();
    await userEvent.click(screen.getByText("Взять ответ эталона"));
    await waitFor(() =>
      expect(screen.queryByText("✕ ответ не совпадает с эталоном")).toBeNull(),
    );
    expect(sent("POST", "/api/teacher/tests/4/take-reference")).toHaveLength(1);
    expect(screen.queryByText("Оставить свой")).toBeNull();
  });

  it("«Оставить свой» снимает флаг, ответ остаётся", async () => {
    routes["POST /api/teacher/tests/4/keep"] = () =>
      json({
        ...wrong,
        valid: true,
        invalid_reason: "",
        reference_output: null,
      });
    renderAt("/teacher/practice/1/tasks/tests");
    await userEvent.click(await screen.findByText("Оставить свой"));
    await waitFor(() =>
      expect(screen.queryByText("✕ ответ не совпадает с эталоном")).toBeNull(),
    );
    expect(sent("POST", "/api/teacher/tests/4/keep")).toHaveLength(1);
    expect(screen.getByText("6", { selector: "pre" })).toBeTruthy();
  });

  it("правка теста прячет кнопки: выбор — после сохранения", async () => {
    renderAt("/teacher/practice/1/tasks/tests");
    await screen.findByText("Оставить свой");
    await userEvent.click(screen.getAllByText("Изменить")[3]);
    fireEvent.change(screen.getByLabelText("Ожидаемый вывод"), {
      target: { value: "5" },
    });
    expect(screen.queryByText("Оставить свой")).toBeNull();
    expect(screen.queryByText("Взять ответ эталона")).toBeNull();
  });

  it("свой тест, эталон не уложился — ответ преподавателя виден, не «—»", async () => {
    routes["GET /api/teacher/tasks/7/tests"] = () =>
      json([
        ...tests,
        {
          ...wrong,
          expected: "18",
          invalid_reason: "эталон: TLE",
          reference_output: null,
        },
      ]);
    renderAt("/teacher/practice/1/tasks/tests");
    await screen.findAllByText("✕ эталон: TLE", { selector: "span" });
    expect(screen.getByText("18", { selector: "pre" })).toBeTruthy();
  });

  it("длинные ответы рядом — «Показать полностью» подтягивает и ответ эталона", async () => {
    const long = "5".repeat(3000);
    routes["GET /api/teacher/tasks/7/tests"] = () =>
      json([
        ...tests,
        {
          ...wrong,
          reference_output: long.slice(0, 2000),
          truncated: true,
        },
      ]);
    routes["GET /api/teacher/tests/4"] = () =>
      json({ ...wrong, reference_output: long });
    renderAt("/teacher/practice/1/tasks/tests");
    await screen.findByText("Оставить свой");
    await userEvent.click(screen.getAllByText(/Показать полностью/).at(-1)!);
    await waitFor(() =>
      expect(screen.getByText(long, { selector: "pre" })).toBeTruthy(),
    );
  });

  it("эталон не проверил ответ — так и сказано", async () => {
    routes["GET /api/teacher/tasks/7/tests"] = () =>
      json([
        ...tests,
        {
          ...wrong,
          valid: true,
          invalid_reason: "",
          reference_output: null,
          ref_checked: false,
        },
      ]);
    renderAt("/teacher/practice/1/tasks/tests");
    expect(await screen.findByText("не проверено эталоном")).toBeTruthy();
  });
});

describe("группы", () => {
  it("сохранение дедлайна и синк из СДО", async () => {
    routes["PUT /api/teacher/practices/1/groups"] = () => json(groups);
    routes["POST /api/teacher/practices/1/groups/sync"] = () =>
      json({ groups: 1 });
    renderAt("/teacher/practice/1/groups");
    const deadline = await screen.findByDisplayValue(/^2026-12-0\dT\d\d:59$/);
    fireEvent.change(deadline, { target: { value: "2026-12-10T23:59" } });
    await userEvent.click(screen.getByText("Сохранить"));
    await waitFor(() =>
      expect(sent("PUT", "/api/teacher/practices/1/groups")).toHaveLength(1),
    );
    const [row] = sent("PUT", "/api/teacher/practices/1/groups")[0]
      .body as GroupSettings[];
    expect(row.group_id).toBe(4);
    expect(row.deadline).toBe(new Date("2026-12-10T23:59").toISOString());
    expect(row.run_hour).toBe(3);
    await userEvent.click(screen.getByText("Обновить из СДО"));
    await waitFor(() =>
      expect(sent("POST", "/api/teacher/practices/1/groups/sync")).toHaveLength(
        1,
      ),
    );
  });
});

describe("ревью R14", () => {
  it("ответ генерации не попадает в другую задачу; «+ Свой тест» ждёт генерацию", async () => {
    const other: ApiTask = { ...task, id: 8, position: 2, title: "Разность" };
    routes["GET /api/teacher/practices/1"] = () =>
      json({ ...practice, tasks: [task, other] });
    routes["GET /api/teacher/tasks/8/tests"] = () =>
      json([test({ id: 9, label: "свой второй" })]);
    let answer!: (r: Response) => void;
    routes["POST /api/teacher/tasks/7/tests/generate"] = () =>
      new Promise((resolve) => (answer = resolve));
    renderAt("/teacher/practice/1/tasks/tests");
    await userEvent.click(await screen.findByText("⟳ Сгенерировать тесты"));
    const custom = screen.getByRole("button", { name: "+ Свой тест" });
    expect((custom as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(screen.getByTitle("Следующая"));
    expect(await screen.findByText("свой второй")).toBeTruthy();
    answer(json([test({ id: 20, label: "сгенерирован для первой" })]));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("button", {
            name: "+ Свой тест",
          }) as HTMLButtonElement
        ).disabled,
      ).toBe(false),
    );
    expect(screen.queryByText("сгенерирован для первой")).toBeNull();
    expect(screen.getByText("свой второй")).toBeTruthy();
  });

  it("«Открыть отчёт» ведёт на отчёт той же группы", async () => {
    routes["GET /api/teacher/practices/1/runs"] = () =>
      json([
        {
          id: 3,
          group_id: 4,
          scheduled_at: "2026-11-28T10:00:00Z",
          nightly: false,
          status: "done",
          started_at: null,
          finished_at: null,
          error: null,
        },
      ]);
    renderAt("/teacher/practice/1/groups");
    const link = await screen.findByText("Открыть отчёт →");
    expect(link.getAttribute("href")).toBe(
      "/teacher/practice/1/report?group=4",
    );
  });
});
