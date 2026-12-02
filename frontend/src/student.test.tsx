import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import {
  ACCEPT,
  langOfFile,
  type History,
  type PracticeOut,
  type TaskOut,
} from "./api/student";

// ответы в форме backend/app/api/student.py
const practice = (over: Partial<PracticeOut> = {}): PracticeOut => ({
  id: 7,
  title: "🧩 Практика. Массивы",
  course: "Алгоритмы и структуры данных",
  deadline: "2026-12-03T20:59:00Z",
  tasks: [
    {
      id: 41,
      position: 1,
      title: "Сумма",
      max_score: 10,
      starred: false,
      solved: true,
      submitted: true,
      score: null,
    },
    {
      id: 42,
      position: 2,
      title: "Максимум",
      max_score: 10,
      starred: true,
      solved: false,
      submitted: true,
      score: null,
    },
    {
      id: 43,
      position: 3,
      title: "Пары",
      max_score: 20,
      starred: false,
      solved: false,
      submitted: false,
      score: null,
    },
  ],
  progress: { solved: 1, total: 3 },
  published: null,
  ...over,
});

const task: TaskOut = {
  id: 42,
  practice_id: 7,
  position: 2,
  title: "Максимум",
  statement_md: "Найдите максимум массива",
  examples: [{ input: "3\n1 5 2", output: "5" }],
  time_limit_ms: 1000,
  memory_mb: 256,
  max_score: 10,
  starred: true,
  languages: ["cpp17", "cpp20", "python"],
  variants: [
    { key: "cpp17", name: "C++ 17 (GCC 9.2.0)", base: "cpp" },
    { key: "cpp20", name: "C++ 20 (GCC 9.2.0)", base: "cpp" },
    { key: "python", name: "Python (3.8.1)", base: "python" },
  ],
};

const waiting = {
  id: 100,
  created_at: "2026-11-26T18:40:00Z",
  lang: "cpp17",
  lang_name: "C++ 17 (GCC 9.2.0)",
  filename: "",
  late: false,
  status_text: "Ожидает проверки",
  verdicts: null,
};

let routes: Record<string, () => Response>;
const json =
  (body: unknown, status = 200) =>
  () =>
    new Response(JSON.stringify(body), { status });

function serve(extra: Record<string, () => Response> = {}) {
  routes = {
    "GET /api/me": json({ name: "Орлова Полина", role: "student" }),
    "GET /api/practices/7": json(practice()),
    "GET /api/tasks/42": json(task),
    "GET /api/tasks/42/submissions": json({
      score: null,
      submissions: [waiting],
    } satisfies History),
    ...extra,
  };
}

const fetchMock = vi.fn(
  async (url: string | URL | Request, init?: RequestInit) => {
    const route = routes[`${init?.method ?? "GET"} ${url}`];
    return route ? route() : new Response("{}", { status: 404 });
  },
);

const historyRows = () =>
  within(screen.getByText("Когда").closest("table")!).getAllByRole("row");

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  fetchMock.mockClear();
  vi.spyOn(globalThis, "fetch").mockImplementation(fetchMock as typeof fetch);
  serve();
});

describe("урок студента на API", () => {
  it("показывает «решено / всего» из ответа", async () => {
    renderAt("/practice/7");
    const total = await screen.findByText("/ 3");
    expect(total.parentElement?.textContent).toBe("1 / 3");
    expect(screen.getByText("33%")).toBeTruthy();
    expect(screen.getByText("✓ Решено")).toBeTruthy(); // балла до публикации нет
    expect(screen.getByText("Ожидает проверки")).toBeTruthy();
    expect(screen.getByText("Не начато")).toBeTruthy();
  });

  it("до публикации баллов и комментария нет", async () => {
    renderAt("/practice/7");
    const points = await screen.findByText("/ 40");
    expect(points.parentElement?.textContent).toBe("— / 40");
    expect(screen.queryByText(/ \/ 10$/)).toBeNull();
    expect(screen.queryByText("Комментарий преподавателя")).toBeNull();
  });

  it("после публикации — балл каждой задачи и итог с запятой", async () => {
    const [sum, max, pairs] = practice().tasks;
    serve({
      "GET /api/practices/7": json(
        practice({
          tasks: [
            { ...sum, score: 9.5 }, // «решено» — как отдаёт API, не по баллу
            { ...max, score: 4.5 },
            pairs,
          ],
          published: { score: 14, comment: "" },
        }),
      ),
    });
    renderAt("/practice/7");
    expect(await screen.findByText("✓ Решено · 9,5 / 10")).toBeTruthy();
    expect(screen.getByText("Проверено · 4,5 / 10")).toBeTruthy();
    expect(screen.getByText("Не начато")).toBeTruthy();
    expect(screen.getByText("/ 40").parentElement?.textContent).toBe("14 / 40");
    expect(screen.queryByText("Комментарий преподавателя")).toBeNull();
  });

  it("комментарий преподавателя после публикации", async () => {
    serve({
      "GET /api/practices/7": json(
        practice({
          published: {
            score: 17.5,
            comment: "Разберите пустой ввод",
            at: "2026-12-01T11:20:00Z",
          },
        }),
      ),
    });
    renderAt("/practice/7");
    expect(await screen.findByText("Комментарий преподавателя")).toBeTruthy();
    expect(screen.getByText("Разберите пустой ввод")).toBeTruthy();
    // комментарий с датой: в нём нет того, что сдано позже
    expect(screen.getByText(/^на 1 дек\., \d\d:\d\d$/)).toBeTruthy();
    expect(screen.getByText("/ 40").parentElement?.textContent).toBe(
      "17,5 / 40",
    );
  });

  it("задача со звёздочкой — «★ повышенной сложности» на её странице", async () => {
    renderAt("/practice/7/task/2");
    expect(await screen.findByText("★ повышенной сложности")).toBeTruthy();
  });

  it("без своей навигации по активностям курса: её рисует Moodle", async () => {
    renderAt("/practice/7");
    await screen.findByText("/ 3");
    expect(screen.queryByText(/Тест для самоподготовки/)).toBeNull();
    expect(screen.queryByText(/Дополнительные материалы/)).toBeNull();
    expect(screen.queryByText("Перейти к активности…")).toBeNull();
  });

  it("401 → «Откройте практику из курса в СДО»", async () => {
    serve({ "GET /api/practices/7": json({ detail: "Нужен вход" }, 401) });
    renderAt("/practice/7");
    expect(
      await screen.findByText("Откройте практику из курса в СДО"),
    ).toBeTruthy();
  });
});

describe("задача студента на API", () => {
  it("находит задачу по номеру в практике", async () => {
    renderAt("/practice/7/task/2");
    expect(await screen.findByText("Задача 2. Максимум")).toBeTruthy();
    expect(screen.getByText("1 секунда")).toBeTruthy();
    // условие — Markdown: абзац внутри блока .md
    expect(
      screen.getByText("Найдите максимум массива").closest(".md"),
    ).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledWith("/api/tasks/42", expect.anything());
  });

  it("после отправки — «Загружено, будет проверено» и новая строка", async () => {
    serve({
      "POST /api/tasks/42/submissions": json(
        {
          id: 101,
          created_at: "2026-11-27T10:00:00Z",
          status_text: "Ожидает проверки",
          lang: "cpp17",
          lang_name: "C++ 17 (GCC 9.2.0)",
        },
        201,
      ),
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    await waitFor(() => expect(historyRows()).toHaveLength(2)); // заголовок + отправка
    await userEvent.type(screen.getByLabelText("Код решения"), "int main();");
    await userEvent.click(screen.getByRole("button", { name: "Отправить" }));
    expect(await screen.findByText("Загружено, будет проверено")).toBeTruthy();
    expect(historyRows()).toHaveLength(3);
    const [, init] = fetchMock.mock.calls.find(
      ([, i]) => i?.method === "POST",
    )!;
    expect(JSON.parse(init!.body as string)).toEqual({
      lang: "cpp17",
      source: "int main();",
    });
  });

  it("файлом принимаются все языки сервера, язык — по расширению", () => {
    for (const ext of [".cpp", ".py", ".ipynb", ".c", ".go", ".rs", ".java"])
      expect(ACCEPT.split(",")).toContain(ext);
    expect(langOfFile("Main.JAVA")).toBe("java");
    expect(langOfFile("lib.rs")).toBe("rust");
    expect(langOfFile("a.c")).toBe("c");
    expect(langOfFile("notes.txt")).toBeNull();
    expect(langOfFile("c")).toBeNull();
  });

  it("язык отправки — имя с версией с сервера, даже если задача его уже не берёт", async () => {
    serve({
      "GET /api/tasks/42/submissions": json({
        score: null,
        submissions: [{ ...waiting, lang: "go", lang_name: "Go (1.13.5)" }],
      } satisfies History),
    });
    renderAt("/practice/7/task/2");
    await waitFor(() =>
      expect(historyRows()[1].textContent).toContain("Go (1.13.5)"),
    );
  });

  it("ошибка отправки — текст detail рядом с кнопкой", async () => {
    serve({
      "POST /api/tasks/42/submissions": json({ detail: "Решение пустое" }, 422),
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    await userEvent.click(screen.getByRole("button", { name: "Отправить" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Решение пустое",
    );
  });

  it("выбор .ipynb выставляет Python и уходит файлом", async () => {
    serve({
      "POST /api/tasks/42/submissions": json(
        {
          id: 101,
          created_at: "2026-11-27T10:00:00Z",
          status_text: "Ожидает проверки",
          lang: "python",
          lang_name: "Python (3.8.1)",
        },
        201,
      ),
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    const select = screen.getByLabelText<HTMLSelectElement>("Язык");
    expect(select.value).toBe("cpp17");
    const notebook = new File(["{}"], "solution.ipynb");
    fireEvent.change(screen.getByLabelText("Файл решения"), {
      target: { files: [notebook] },
    });
    expect(select.value).toBe("python");
    await userEvent.click(screen.getByRole("button", { name: "Отправить" }));
    await screen.findByText("Загружено, будет проверено");
    const [, init] = fetchMock.mock.calls.find(
      ([, i]) => i?.method === "POST",
    )!;
    expect((init!.body as FormData).get("file")).toBe(notebook);
    expect((init!.body as FormData).get("lang")).toBe("python");
    // опция и новая строка
    expect(screen.getAllByText("Python (3.8.1)")).toHaveLength(2);
  });

  it("вариант с версией: C++ 20 уходит C++ 20, файл .cpp его не сбрасывает", async () => {
    serve({
      "POST /api/tasks/42/submissions": json(
        {
          id: 101,
          created_at: "2026-11-27T10:00:00Z",
          status_text: "Ожидает проверки",
          lang: "cpp20",
          lang_name: "C++ 20 (GCC 9.2.0)",
        },
        201,
      ),
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    const select = screen.getByLabelText<HTMLSelectElement>("Язык");
    expect([...select.options].map((o) => o.text)).toEqual([
      "C++ 17 (GCC 9.2.0)",
      "C++ 20 (GCC 9.2.0)",
      "Python (3.8.1)",
    ]);
    await userEvent.selectOptions(select, "cpp20");
    fireEvent.change(screen.getByLabelText("Файл решения"), {
      target: { files: [new File(["int main(){}"], "a.cpp")] },
    });
    expect(select.value).toBe("cpp20");
    await userEvent.click(screen.getByRole("button", { name: "Отправить" }));
    await screen.findByText("Загружено, будет проверено");
    const [, init] = fetchMock.mock.calls.find(
      ([, i]) => i?.method === "POST",
    )!;
    expect((init!.body as FormData).get("lang")).toBe("cpp20");
    expect(historyRows()[1].textContent).toContain("C++ 20 (GCC 9.2.0)");
  });

  it("до публикации вердикты и баллы не рендерятся", async () => {
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    // история грузится отдельным запросом: ждём её, потом проверяем отсутствие
    expect(
      (await screen.findAllByText("Ожидает проверки")).length,
    ).toBeGreaterThan(0);
    expect(screen.queryByText(/Пройдено тестов/)).toBeNull();
    expect(
      screen.queryByText("/ 10", { exact: false, selector: "b" }),
    ).toBeNull();
  });

  it("после публикации — балл и тесты из снимка", async () => {
    serve({
      "GET /api/tasks/42/submissions": json({
        score: 6.5,
        submissions: [
          {
            ...waiting,
            id: 99,
            status_text: "Проверено",
            verdicts: ["OK", "WA"],
          },
        ],
      } satisfies History),
    });
    renderAt("/practice/7/task/2");
    expect(await screen.findByText("6,5 / 10")).toBeTruthy();
    expect(screen.getByText("Пройдено тестов: 1 из 2")).toBeTruthy();
  });

  it("403 → «Откройте практику из курса в СДО»", async () => {
    serve({ "GET /api/practices/7": json({ detail: "Нет доступа" }, 403) });
    renderAt("/practice/7/task/2");
    expect(
      await screen.findByText("Откройте практику из курса в СДО"),
    ).toBeTruthy();
  });
});

describe("отправка решения (R14)", () => {
  it("«Отправить» заблокирована, пока идёт запрос", async () => {
    let answer!: (r: Response) => void;
    const pending = new Promise<Response>((resolve) => (answer = resolve));
    serve({
      "POST /api/tasks/42/submissions": (() =>
        pending) as unknown as () => Response,
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    await userEvent.type(screen.getByLabelText("Код решения"), "int main();");
    const button = screen.getByRole("button", { name: "Отправить" });
    await userEvent.click(button);
    expect((button as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(button);
    answer(
      new Response(
        JSON.stringify({
          id: 101,
          created_at: "2026-11-27T10:00:00Z",
          status_text: "Ожидает проверки",
          lang: "cpp17",
          lang_name: "C++ 17 (GCC 9.2.0)",
        }),
        { status: 201 },
      ),
    );
    expect(await screen.findByText("Загружено, будет проверено")).toBeTruthy();
    expect((button as HTMLButtonElement).disabled).toBe(false);
    const posts = fetchMock.mock.calls.filter(([, i]) => i?.method === "POST");
    expect(posts).toHaveLength(1);
  });
});

describe("примеры сразу после сдачи", () => {
  const item = (id: number, examples: { state: string; text: string }) => ({
    ...waiting,
    id,
    examples,
  });

  it("у каждой отправки — как прошли примеры", async () => {
    serve({
      "GET /api/tasks/42/submissions": json({
        score: null,
        submissions: [
          item(3, {
            state: "passed",
            text: "Примеры пройдены, полная проверка — ночью",
          }),
          item(2, { state: "failed", text: "Не проходит пример 2" }),
          item(1, { state: "ce", text: "Не компилируется" }),
        ],
      } satisfies History),
    });
    renderAt("/practice/7/task/2");
    const rows = await waitFor(() => {
      const r = historyRows();
      expect(r).toHaveLength(4);
      return r;
    });
    expect(rows[1].textContent).toContain(
      "Примеры пройдены, полная проверка — ночью",
    );
    expect(rows[2].textContent).toContain("Не проходит пример 2");
    expect(rows[3].textContent).toContain("Не компилируется");
  });

  it("после отправки ждёт итог примеров без перезагрузки", async () => {
    serve({
      "POST /api/tasks/42/submissions": json(
        {
          id: 101,
          created_at: "2026-11-27T10:00:00Z",
          status_text: "Ожидает проверки",
          lang: "cpp17",
          lang_name: "C++ 17 (GCC 9.2.0)",
          examples: { state: "queued", text: "Проверяем примеры…" },
        },
        201,
      ),
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    // пока проверка идёт, история перечитывается; вот её итог
    routes["GET /api/tasks/42/submissions"] = json({
      score: null,
      submissions: [
        item(101, { state: "failed", text: "Не проходит пример 1" }),
      ],
    });
    await userEvent.type(screen.getByLabelText("Код решения"), "int main();");
    await userEvent.click(screen.getByRole("button", { name: "Отправить" }));
    expect(
      (await screen.findAllByText("Проверяем примеры…")).length,
    ).toBeGreaterThan(0);
    expect(
      (
        await screen.findAllByText(
          "Не проходит пример 1",
          {},
          { timeout: 5000 },
        )
      ).length,
    ).toBeGreaterThan(0);
  });
});
