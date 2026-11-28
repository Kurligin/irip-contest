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
import type { History, PracticeOut, TaskOut } from "./api/student";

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
  languages: ["cpp", "python"],
};

const waiting = {
  id: 100,
  created_at: "2026-11-26T18:40:00Z",
  lang: "cpp",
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
  it("показывает «решено / всего» и шапку из ответа", async () => {
    renderAt("/practice/7");
    const total = await screen.findByText("/ 3");
    expect(total.parentElement?.textContent).toBe("1 / 3");
    expect(screen.getByText("33%")).toBeTruthy();
    expect(screen.getByText("Алгоритмы и структуры данных")).toBeTruthy();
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
          published: { score: 17.5, comment: "Разберите пустой ввод" },
        }),
      ),
    });
    renderAt("/practice/7");
    expect(await screen.findByText("Комментарий преподавателя")).toBeTruthy();
    expect(screen.getByText("Разберите пустой ввод")).toBeTruthy();
    expect(screen.getByText("/ 40").parentElement?.textContent).toBe(
      "17,5 / 40",
    );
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
    expect(screen.getByText("Найдите максимум массива").style.whiteSpace).toBe(
      "pre-wrap",
    );
    expect(fetchMock).toHaveBeenCalledWith("/api/tasks/42", expect.anything());
  });

  it("после отправки — «Загружено, будет проверено» и новая строка", async () => {
    serve({
      "POST /api/tasks/42/submissions": json(
        {
          id: 101,
          created_at: "2026-11-27T10:00:00Z",
          status_text: "Ожидает проверки",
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
      lang: "cpp",
      source: "int main();",
    });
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
        },
        201,
      ),
    });
    renderAt("/practice/7/task/2");
    await screen.findByText("Задача 2. Максимум");
    const select = screen.getByLabelText<HTMLSelectElement>("Язык");
    expect(select.value).toBe("cpp");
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
    expect(screen.getAllByText("Python")).toHaveLength(2); // опция и новая строка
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
