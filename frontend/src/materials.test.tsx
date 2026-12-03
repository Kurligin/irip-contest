import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Job, MaterialNode } from "./api/materials";
import type { ApiPractice, ApiTask } from "./api/tasks";
import { GenerationStatus } from "./pages/Drafts";

// ответы — в форме backend/app/api/materials.py и teacher.py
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
  draft: false,
  draft_note: "",
};
const draft: ApiTask = {
  ...task,
  id: 8,
  position: 2,
  title: "Дейкстра",
  draft: true,
  draft_note: "решения расходятся на тестах 4",
};
const practice: ApiPractice = {
  id: 1,
  title: "Практика 1",
  course: "Алгоритмы",
  tasks: [task],
  rule_catalog: {},
};

const node = (over: Partial<MaterialNode>): MaterialNode => ({
  id: "x",
  kind: "module",
  type: "resource",
  name: "x",
  path: "",
  has_text: true,
  checked: false,
  children: [],
  ...over,
});

const tree: MaterialNode[] = [
  node({
    id: "s1",
    kind: "section",
    name: "Графы: представление и обходы",
    checked: true,
    children: [
      node({ id: "m1", name: "Текст лекции", checked: true }),
      node({
        id: "m2",
        name: "Практические занятия",
        type: "folder",
        checked: true,
        children: [
          node({ id: "f1", kind: "file", name: "pr1.pdf", checked: true }),
          node({ id: "f2", kind: "file", name: "pr2.docx", checked: true }),
        ],
      }),
      node({
        id: "m3",
        name: "Тест самоподготовки",
        type: "quiz",
        has_text: false,
      }),
    ],
  }),
  node({
    id: "s2",
    kind: "section",
    name: "Вебинары",
    has_text: false,
    children: [
      node({ id: "m4", name: "Запись", type: "url", has_text: false }),
    ],
  }),
];

const job = (over: Partial<Job>): Job => ({
  id: 5,
  practice_id: 1,
  status: "running",
  stage: "Читаю материалы…",
  task_ids: [],
  skipped: [],
  error: "",
  created_at: "2026-12-02T10:00:00Z",
  finished_at: null,
  ...over,
});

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
    "GET /api/teacher/tasks/7/tests": () => json([]),
    "GET /api/teacher/tasks/8/tests": () => json([]),
    "GET /api/teacher/practices/1/generation": () => json(null),
    "GET /api/teacher/practices/1/materials/tree": () =>
      json({ nodes: tree, reason: null }),
    "GET /api/teacher/practices/1/materials/own": () => json([]),
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const method = init?.method ?? "GET";
    const url = String(input);
    const raw = init?.body;
    const body =
      raw instanceof FormData ? raw : raw ? JSON.parse(String(raw)) : undefined;
    calls.push({ method, url, body });
    const route = routes[`${method} ${url}`];
    return route ? route() : json({ detail: "нет маршрута" }, 404);
  });
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

afterEach(() => {
  vi.useRealTimers();
});

const sent = (method: string, url: string) =>
  calls.filter((c) => c.method === method && c.url === url);

function renderTasks() {
  render(
    <MemoryRouter initialEntries={["/teacher/practice/1/tasks"]}>
      <App />
    </MemoryRouter>,
  );
}

async function openDialog() {
  renderTasks();
  await userEvent.click(await screen.findByTitle("Добавить задачу"));
  await userEvent.click(
    screen.getByRole("menuitem", { name: "Задача по материалам курса" }),
  );
  return screen.findByRole("dialog");
}

async function expandFolder() {
  const row = (await screen.findByText("Практические занятия")).closest(
    ".mt-row",
  ) as HTMLElement;
  await userEvent.click(
    within(row).getByRole("button", { name: "Развернуть" }),
  );
}

const box = (name: string) =>
  screen.getByRole<HTMLInputElement>("checkbox", { name });

describe("«+» в полосе задач", () => {
  it("меню из двух пунктов, «Новая задача» — как раньше", async () => {
    routes["POST /api/teacher/practices/1/tasks"] = () => json(task, 201);
    renderTasks();
    await userEvent.click(await screen.findByTitle("Добавить задачу"));
    const items = screen.getAllByRole("menuitem").map((i) => i.textContent);
    expect(items).toEqual(["Новая задача", "Задача по материалам курса"]);
    await userEvent.click(
      screen.getByRole("menuitem", { name: "Новая задача" }),
    );
    await waitFor(() =>
      expect(sent("POST", "/api/teacher/practices/1/tasks")).toHaveLength(1),
    );
    expect(screen.queryByRole("menu")).toBeNull();
  });
});

describe("окно во фрейме Moodle", () => {
  it("просит Moodle показать его под шапкой и берёт оставшуюся высоту окна браузера", async () => {
    // настоящее окно-родитель: Moodle отвечает ему через postMessage
    const host = document.createElement("iframe");
    document.body.append(host);
    const moodle = host.contentWindow!;
    const post = vi.spyOn(moodle, "postMessage").mockImplementation(() => {});
    const parent = Object.getOwnPropertyDescriptor(window, "parent");
    Object.defineProperty(window, "parent", {
      value: moodle,
      configurable: true,
    });
    try {
      const dialog = await openDialog();
      expect(post).toHaveBeenCalledWith(
        { type: "irip:show", top: expect.any(Number) },
        "*",
      );
      act(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { type: "irip:viewport", height: 512 },
            source: moodle,
          }),
        );
      });
      expect(dialog.style.getPropertyValue("--irip-viewport")).toBe("512px");
      // чужое окно высоту не задаёт
      act(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { type: "irip:viewport", height: 100 },
            source: window,
          }),
        );
      });
      expect(dialog.style.getPropertyValue("--irip-viewport")).toBe("512px");
    } finally {
      if (parent) Object.defineProperty(window, "parent", parent);
      host.remove();
    }
  });

  it("без Moodle ничего не шлёт", async () => {
    const post = vi.spyOn(window, "postMessage");
    await openDialog();
    expect(post).not.toHaveBeenCalled();
  });
});

describe("дерево материалов", () => {
  it("по умолчанию отмечено с сервера, без текста — серым без галочки", async () => {
    await openDialog();
    // отмеченный раздел раскрыт, папки внутри свёрнуты
    expect(await screen.findByText("Текст лекции")).toBeTruthy();
    expect(screen.queryByText("pr1.pdf")).toBeNull();
    await expandFolder();
    expect(box("Графы: представление и обходы").checked).toBe(true);
    expect(box("Текст лекции").checked).toBe(true);
    expect(box("pr1.pdf").checked).toBe(true);
    // нет текста: ни галочки, ни у раздела, где текстов нет
    expect(
      screen.queryByRole("checkbox", { name: "Тест самоподготовки" }),
    ).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "Вебинары" })).toBeNull();
    expect(
      screen.getByText("Тест самоподготовки").closest(".mt-row")?.className,
    ).toContain("off");
    // неотмеченный раздел свёрнут
    expect(screen.queryByText("Запись")).toBeNull();
  });

  it("галочка папки/раздела — каскадом, частичное состояние", async () => {
    await openDialog();
    await expandFolder();
    await userEvent.click(box("pr1.pdf"));
    const folder = box("Практические занятия");
    const section = box("Графы: представление и обходы");
    expect(folder.checked).toBe(false);
    expect(folder.indeterminate).toBe(true);
    expect(section.indeterminate).toBe(true);
    // частичная папка по клику отмечается целиком
    await userEvent.click(folder);
    expect(box("pr1.pdf").checked).toBe(true);
    expect(section.checked).toBe(true);
    expect(section.indeterminate).toBe(false);
    // раздел снимает всё внутри
    await userEvent.click(section);
    for (const name of ["Текст лекции", "pr1.pdf", "pr2.docx"])
      expect(box(name).checked).toBe(false);
  });

  it("пустое дерево — причина одной строкой", async () => {
    routes["GET /api/teacher/practices/1/materials/tree"] = () =>
      json({ nodes: [], reason: "СДО не подключено: нет токена веб-сервисов" });
    await openDialog();
    expect(
      await screen.findByText("СДО не подключено: нет токена веб-сервисов"),
    ).toBeTruthy();
  });
});

describe("свои материалы", () => {
  const file = () =>
    new File(["текст"], "конспект.md", { type: "text/markdown" });

  it("загрузка — новой веткой «Свои материалы», отмечено", async () => {
    routes["POST /api/teacher/practices/1/materials/own"] = () =>
      json({ id: 31, name: "конспект.md", chars: 5, created_at: "" }, 201);
    await openDialog();
    expect(screen.getByText(/отправляются в GigaChat/)).toBeTruthy();
    await userEvent.upload(screen.getByLabelText("Свой файл"), file());
    expect(await screen.findByText("Свои материалы")).toBeTruthy();
    expect(box("конспект.md").checked).toBe(true);
    const sentFile = sent("POST", "/api/teacher/practices/1/materials/own")[0]
      .body as FormData;
    expect((sentFile.get("file") as File).name).toBe("конспект.md");
  });

  it.each([
    [413, "Файл больше 20 МБ"],
    [422, "Нужен файл PDF, DOCX, PPTX, TXT или MD"],
  ])("ошибка %i — текстом", async (status, detail) => {
    routes["POST /api/teacher/practices/1/materials/own"] = () =>
      json({ detail }, status);
    await openDialog();
    await userEvent.upload(screen.getByLabelText("Свой файл"), file());
    expect(await screen.findByText(detail)).toBeTruthy();
    expect(screen.queryByText("Свои материалы")).toBeNull();
  });

  it("удаление — с подтверждением", async () => {
    routes["GET /api/teacher/practices/1/materials/own"] = () =>
      json([{ id: 31, name: "конспект.md", chars: 5, created_at: "" }]);
    routes["DELETE /api/teacher/materials/31"] = () =>
      new Response(null, { status: 204 });
    await openDialog();
    const del = await screen.findByRole("button", {
      name: "Удалить конспект.md",
    });
    vi.mocked(window.confirm).mockReturnValueOnce(false);
    await userEvent.click(del);
    expect(sent("DELETE", "/api/teacher/materials/31")).toHaveLength(0);
    await userEvent.click(del);
    await waitFor(() => expect(screen.queryByText("конспект.md")).toBeNull());
    expect(sent("DELETE", "/api/teacher/materials/31")).toHaveLength(1);
  });
});

describe("создание", () => {
  it("тело generate, окно закрывается, статус над полосой", async () => {
    routes["GET /api/teacher/practices/1/materials/own"] = () =>
      json([{ id: 31, name: "конспект.md", chars: 5, created_at: "" }]);
    routes["POST /api/teacher/practices/1/generate"] = () => json(job({}), 202);
    const dialog = await openDialog();
    await expandFolder();
    await userEvent.click(box("pr2.docx"));
    await userEvent.click(within(dialog).getByText("Создать"));
    expect(
      await screen.findByText("Опишите, что за задача нужна"),
    ).toBeTruthy();
    expect(sent("POST", "/api/teacher/practices/1/generate")).toHaveLength(0);

    await userEvent.type(
      screen.getByLabelText("Что за задача"),
      "Дейкстра с кучей",
    );
    await userEvent.selectOptions(screen.getByLabelText("Сложность"), "hard");
    await userEvent.selectOptions(screen.getByLabelText("Сколько задач"), "2");
    await userEvent.click(within(dialog).getByText("Создать"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const body = sent("POST", "/api/teacher/practices/1/generate")[0].body as {
      material_ids: string[];
    };
    expect({ ...body, material_ids: [...body.material_ids].sort() }).toEqual({
      material_ids: ["f1", "m1"],
      own_ids: [31],
      prompt: "Дейкстра с кучей",
      difficulty: "hard",
      count: 2,
    });
    expect(screen.getByText("Читаю материалы…")).toBeTruthy();
  });

  it("409/503 — текст в окне, окно остаётся", async () => {
    routes["POST /api/teacher/practices/1/generate"] = () =>
      json({ detail: "Задачи уже создаются, дождитесь окончания" }, 409);
    const dialog = await openDialog();
    await userEvent.type(screen.getByLabelText("Что за задача"), "Сортировка");
    await userEvent.click(within(dialog).getByText("Создать"));
    expect(
      await screen.findByText("Задачи уже создаются, дождитесь окончания"),
    ).toBeTruthy();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("«Отмена» закрывает без запросов", async () => {
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByText("Отмена"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(sent("POST", "/api/teacher/practices/1/generate")).toHaveLength(0);
  });
});

describe("статус генерации", () => {
  const flush = () => act(() => vi.advanceTimersByTimeAsync(0));
  const tick = () => act(() => vi.advanceTimersByTimeAsync(3000));

  it("опрос раз в 3 с до done, новые черновики — перезагрузка задач", async () => {
    vi.useFakeTimers();
    const onTasks = vi.fn();
    routes["GET /api/teacher/generation/5"] = () =>
      json(job({ stage: "Проверяю эталон задачи 1 из 1…" }));
    render(<GenerationStatus id="1" started={job({})} onTasks={onTasks} />);
    await flush();
    expect(screen.getByText("Читаю материалы…")).toBeTruthy();
    expect(sent("GET", "/api/teacher/generation/5")).toHaveLength(0);
    await tick();
    expect(screen.getByText("Проверяю эталон задачи 1 из 1…")).toBeTruthy();
    expect(onTasks).not.toHaveBeenCalled();
    routes["GET /api/teacher/generation/5"] = () =>
      json(
        job({
          status: "done",
          stage: "Готово",
          task_ids: [8],
          skipped: ["лекция.pdf: нет текста"],
        }),
      );
    await tick();
    expect(screen.getByText("Готово")).toBeTruthy();
    expect(screen.getByText("лекция.pdf: нет текста")).toBeTruthy();
    expect(onTasks).toHaveBeenCalledTimes(1);
    await tick();
    expect(sent("GET", "/api/teacher/generation/5")).toHaveLength(2);
  });

  it("после перезагрузки подхватывает идущую, failed — текст ошибки", async () => {
    vi.useFakeTimers();
    routes["GET /api/teacher/practices/1/generation"] = () =>
      json(job({ stage: "Пишу условие задачи 1 из 2…" }));
    routes["GET /api/teacher/generation/5"] = () =>
      json(
        job({
          status: "failed",
          error: "Нейросеть недоступна, попробуйте позже",
        }),
      );
    render(<GenerationStatus id="1" started={null} onTasks={() => {}} />);
    await flush();
    expect(screen.getByText("Пишу условие задачи 1 из 2…")).toBeTruthy();
    await tick();
    expect(
      screen.getByText("Нейросеть недоступна, попробуйте позже"),
    ).toBeTruthy();
  });

  it("законченная прошлая генерация не показывается", async () => {
    routes["GET /api/teacher/practices/1/generation"] = () =>
      json(job({ status: "done", stage: "Готово" }));
    render(<GenerationStatus id="1" started={null} onTasks={() => {}} />);
    await waitFor(() =>
      expect(sent("GET", "/api/teacher/practices/1/generation")).toHaveLength(
        1,
      ),
    );
    expect(screen.queryByText("Готово")).toBeNull();
  });
});

describe("черновик", () => {
  beforeEach(() => {
    routes["GET /api/teacher/practices/1"] = () =>
      json({ ...practice, tasks: [task, draft] });
  });

  async function openDraft() {
    renderTasks();
    const link = await screen.findByTitle("решения расходятся на тестах 4");
    expect(link.className).toContain("draft");
    expect(link.textContent).toBe("2черновик");
    await userEvent.click(link);
    return screen.findByRole("button", { name: "Опубликовать" });
  }

  it("серый номер в полосе, на опубликованной задаче кнопки нет", async () => {
    renderTasks();
    await screen.findByDisplayValue("Сумма");
    expect(screen.getByText("1").className).not.toContain("draft");
    expect(screen.queryByRole("button", { name: "Опубликовать" })).toBeNull();
  });

  it("«Опубликовать» — с подтверждением, затем перезагрузка", async () => {
    routes["POST /api/teacher/tasks/8/publish"] = () =>
      json({ ...draft, draft: false, draft_note: "" });
    const publish = await openDraft();
    expect(screen.getByText("решения расходятся на тестах 4")).toBeTruthy();
    vi.mocked(window.confirm).mockReturnValueOnce(false);
    await userEvent.click(publish);
    expect(sent("POST", "/api/teacher/tasks/8/publish")).toHaveLength(0);
    routes["GET /api/teacher/practices/1"] = () =>
      json({ ...practice, tasks: [task, { ...draft, draft: false }] });
    await userEvent.click(publish);
    expect(window.confirm).toHaveBeenLastCalledWith(
      "Опубликовать «Дейкстра»? Студенты увидят задачу",
    );
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Опубликовать" })).toBeNull(),
    );
    expect(sent("POST", "/api/teacher/tasks/8/publish")).toHaveLength(1);
  });

  it("409 — текст detail", async () => {
    routes["POST /api/teacher/tasks/8/publish"] = () =>
      json({ detail: "Эталон не проходит примеры" }, 409);
    const publish = await openDraft();
    await userEvent.click(publish);
    expect(await screen.findByText("Эталон не проходит примеры")).toBeTruthy();
  });
});
