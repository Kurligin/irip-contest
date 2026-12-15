import { render, screen, waitFor, within } from "@testing-library/react";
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
import { flagsOf, gradeStatus, type ReportStudent } from "./api/report";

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
const published = {
  sent: 0,
  unchanged: 0,
  skipped_locked: 0,
  skipped_overridden: 0,
  failed: 0,
  unchecked: 0,
};
const practice = {
  id: 1,
  title: "Практика. Массивы",
  course: "Информатика (демо)",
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
  manual_score: number | null = null,
) => ({
  task_id,
  submission_id,
  passed: 1,
  total: 2,
  failed_labels: [] as string[],
  score,
  manual_score,
  late: false,
  ai_level,
  findings: [],
  similar_to: [],
  only_examples: false,
  submitted_at: submission_id ? "2026-11-20T15:10:00Z" : null,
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
    row(3, "Яковлев Олег", [result(10, null, null), result(11, null, null)], {
      comment: "Не засчитано ничего: 1 (не сдана), 2 (не сдана).",
    }),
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
  lang_name: "Python (3.8.1)",
  source: "import heapq\nprint(1)",
  filename: "main.py",
  created_at: "2026-11-20T15:10:00Z",
  late: false,
  status: "done",
  tests: [
    verdict(1, "пример", "OK", 50, 9216),
    verdict(2, "свой", "WA", 12, 3000),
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
  it("таблица: строки — студенты, колонки — задачи, без счётчиков над ней", async () => {
    renderAt("/teacher/practice/1/report");
    const rows = await screen.findAllByTestId("student-row");
    expect(rows).toHaveLength(3);
    const head = screen.getAllByRole("columnheader").map((h) => h.textContent);
    // «Итог» — сразу после имени; отзыв — по клику, не колонкой
    expect(head).toEqual([
      "Студент",
      "Итог",
      "1. Сумма",
      "2. Слияние",
      "Статус",
      "Изменено",
    ]);
    const cells = within(rows[0]).getAllByRole("cell");
    expect(cells[0].textContent).toBe("ОПОрлова Полина");
    expect(cells[1].textContent).toBe("8 / 10");
    expect(cells[2].textContent).toBe("5 / 5");
    expect(cells[2].className).toContain("ok");
    expect(cells[3].textContent).toBe("3 / 5");
    expect(cells[3].className).toContain("bad");
    expect(
      within(cells[2]).getByRole("img", {
        name: "Подозрение на использование ИИ: сильное",
      }),
    ).toBeTruthy();
    expect(cells[4].textContent).toBe("Отправлено для оценивания");
    // коротко: «20.11, 18:10»
    expect(cells[5].textContent).toMatch(/^\d\d\.\d\d, \d\d:\d\d$/);
    expect(rows[1].textContent).toContain("Оценено");
    expect(rows[2].textContent).toContain("Нет ответа");
    expect(screen.queryByTestId("summary")).toBeNull();
    expect(screen.queryByText(/с флагами/)).toBeNull();
  });

  it("строка «Среднее»: по сдавшим", async () => {
    renderAt("/teacher/practice/1/report");
    const mean = await screen.findByTestId("mean-row");
    expect(
      within(mean)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    ).toEqual(["Среднее по сдавшим", "8.5", "4.5", "3", ""]);
  });

  it("без отправок: итог «—», черновика отзыва нет", async () => {
    renderAt("/teacher/practice/1/report");
    const rows = await screen.findAllByTestId("student-row");
    const total = within(rows[2]).getByTestId("total");
    expect(total.textContent).toBe("—");
    await userEvent.click(total);
    expect((screen.getByLabelText("Отзыв") as HTMLTextAreaElement).value).toBe(
      "",
    );
  });

  it("отзыв — по клику на итог, не колонкой", async () => {
    renderAt("/teacher/practice/1/report");
    const rows = await screen.findAllByTestId("student-row");
    expect(within(rows[0]).queryByText("ок")).toBeNull();
    await userEvent.click(within(rows[0]).getByTestId("total"));
    expect((screen.getByLabelText("Отзыв") as HTMLTextAreaElement).value).toBe(
      "ок",
    );
  });

  it("прогон завершён — плашки «Проверено» нет", async () => {
    routes["GET /api/teacher/practices/1/runs"] = {
      body: [
        {
          id: 1,
          group_id: 5,
          status: "done",
          scheduled_at: "2026-11-20T15:10:00Z",
          started_at: "2026-11-20T15:10:00Z",
          finished_at: "2026-11-20T15:11:00Z",
          nightly: false,
          error: null,
        },
      ],
    };
    renderAt("/teacher/practice/1/report");
    await screen.findAllByTestId("student-row");
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).endsWith("/runs")),
      ).toBe(true),
    );
    expect(screen.queryByText("Проверено")).toBeNull();
  });

  it("во фрейме Moodle сообщает высоту страницы, чтобы не было второй прокрутки", async () => {
    const post = vi.fn();
    const parent = Object.getOwnPropertyDescriptor(window, "parent");
    Object.defineProperty(window, "parent", {
      value: { postMessage: post },
      configurable: true,
    });
    try {
      renderAt("/teacher/practice/1/report");
      await screen.findAllByTestId("student-row");
      await waitFor(() =>
        expect(post).toHaveBeenCalledWith(
          { type: "irip:height", height: expect.any(Number) },
          "*",
        ),
      );
    } finally {
      if (parent) Object.defineProperty(window, "parent", parent);
    }
  });

  it("фильтр «С отметками проверки» — причины текстом", async () => {
    renderAt("/teacher/practice/1/report");
    await screen.findAllByTestId("student-row");
    await userEvent.selectOptions(
      screen.getByLabelText("Статус"),
      "С отметками проверки",
    );
    const rows = screen.getAllByTestId("student-row");
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain("Орлова Полина");
    expect(
      screen.getByText("1. Сумма: Подозрение на использование ИИ: сильное"),
    ).toBeTruthy();
  });

  it("фильтр по статусу и поиск по студенту", async () => {
    renderAt("/teacher/practice/1/report");
    await screen.findAllByTestId("student-row");
    await userEvent.selectOptions(screen.getByLabelText("Статус"), "Оценено");
    expect(
      screen.getAllByTestId("student-row").map((r) => r.textContent),
    ).toEqual([expect.stringContaining("Петров Иван")]);
    await userEvent.selectOptions(
      screen.getByLabelText("Статус"),
      "Все статусы",
    );
    await userEvent.type(screen.getByLabelText("Поиск студента"), "яков");
    expect(
      screen.getAllByTestId("student-row").map((r) => r.textContent),
    ).toEqual([expect.stringContaining("Яковлев Олег")]);
  });

  it("фильтр по группе грузит отчёт другой группы", async () => {
    routes["GET /api/teacher/practices/1/groups"] = {
      body: [...groups, { ...groups[0], group_id: 6, name: "ИКБО-02-26" }],
    };
    routes["GET /api/teacher/practices/1/groups/6/report"] = {
      body: {
        summary: { works: 0, flagged: 0 },
        rows: [
          row(9, "Зайцева Мария", [
            result(10, null, null),
            result(11, null, null),
          ]),
        ],
      },
    };
    renderAt("/teacher/practice/1/report");
    expect(await screen.findAllByTestId("student-row")).toHaveLength(3);
    await userEvent.selectOptions(
      screen.getByLabelText("Группа"),
      "ИКБО-02-26",
    );
    expect(await screen.findByText("Зайцева Мария")).toBeTruthy();
    const rows = screen.getAllByTestId("student-row");
    expect(rows).toHaveLength(1);
    expect(screen.queryByText("Орлова Полина")).toBeNull();
  });

  it("клик по ячейке и по студенту открывает работу", async () => {
    renderAt("/teacher/practice/1/report");
    const row = (await screen.findAllByTestId("student-row"))[0];
    // студент, итог, задача 1, задача 2
    await userEvent.click(within(row).getAllByRole("cell")[3]);
    expect((await screen.findByRole("heading", { level: 2 })).textContent).toBe(
      "Орлова Полина · Задача 2. Слияние",
    );
  });

  it("несданное — прочерк, сданное — ссылка на работу", async () => {
    renderAt("/teacher/practice/1/report");
    const row = (await screen.findAllByTestId("student-row"))[1];
    const [who, ...cells] = within(row).getAllByRole("link");
    expect(who.textContent).toContain("Петров Иван");
    expect(who.getAttribute("href")).toBe(
      "/teacher/practice/1/student/2/task/1?group=5",
    );
    expect(cells).toHaveLength(1);
    expect(row.textContent).toContain("—");
  });

  it("выставлено очно: замок, балл не редактируется и не отправляется", async () => {
    routes["PUT /api/teacher/grades/2/1"] = {
      body: { final_score: 9, final_comment: "очно", locked_in_person: true },
    };
    renderAt("/teacher/practice/1/report");
    const total = (await screen.findAllByTestId("total"))[1];
    expect(total.textContent).toContain("9");
    expect(within(total).getByLabelText("Выставлено очно")).toBeTruthy();
    await userEvent.click(total);
    expect((screen.getByLabelText("Итог") as HTMLInputElement).disabled).toBe(
      true,
    );
    await userEvent.type(screen.getByLabelText("Отзыв"), "очно");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/2/1")).toEqual({
      final_comment: "очно",
      locked_in_person: true,
    });
    // отзыв — в подсказке итога и в раскрытой строке, не колонкой
    await waitFor(() =>
      expect(screen.getAllByTestId("total")[1].getAttribute("title")).toBe(
        "очно",
      ),
    );
  });

  it("правка итога шлёт PUT и ставит ✎", async () => {
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: 7, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/report");
    const total = (await screen.findAllByTestId("total"))[0];
    expect(total.textContent).toContain("8");
    await userEvent.click(total);
    const input = screen.getByLabelText("Итог");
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

  it.each([
    [
      { sent: 8, skipped_overridden: 1, skipped_locked: 1 },
      "Отправлено: 8 · поставлены вручную в СДО: 1 · очно: 1",
    ],
    [{ sent: 1, failed: 2 }, "Отправлено: 1 · не отправлено: 2"],
    [
      { unchanged: 8, skipped_overridden: 1 },
      "Без изменений: 8 · поставлены вручную в СДО: 1",
    ],
    [
      { sent: 2, unchecked: 2 },
      "Отправлено: 2 · ручные оценки в СДО проверить не удалось",
    ],
    [{}, "Нет оценок для отправки"],
  ])("итог публикации %o → «%s»", async (counts, text) => {
    routes["POST /api/teacher/practices/1/groups/5/publish"] = {
      body: { ...published, ...counts },
    };
    renderAt("/teacher/practice/1/report");
    await userEvent.click(
      await screen.findByRole("button", { name: "Выставить в журнал" }),
    );
    expect(await screen.findByText(text)).toBeTruthy();
  });

  it("после публикации отчёт перечитывается: статусы по свежим данным", async () => {
    routes["POST /api/teacher/practices/1/groups/5/publish"] = {
      body: { ...published, sent: 1 },
    };
    renderAt("/teacher/practice/1/report");
    const before = await screen.findAllByTestId("student-row");
    expect(before[0].textContent).toContain("Отправлено для оценивания");
    routes["GET /api/teacher/practices/1/groups/5/report"] = {
      body: {
        ...report,
        rows: report.rows.map((r) =>
          r.user.id === 1 ? { ...r, published_at: "2026-11-21T10:00:00Z" } : r,
        ),
      },
    };
    await userEvent.click(
      screen.getByRole("button", { name: "Выставить в журнал" }),
    );
    await waitFor(() =>
      expect(screen.getAllByTestId("student-row")[0].textContent).toContain(
        "Оценено",
      ),
    );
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

  it("идущий прогон группы виден в отчёте, кнопки запуска в отчёте нет", async () => {
    routes["GET /api/teacher/practices/1/runs"] = {
      status: 200,
      body: [
        {
          id: 7,
          group_id: 5,
          scheduled_at: "2026-11-28T10:00:00Z",
          nightly: false,
          status: "queued",
          started_at: null,
          finished_at: null,
          error: null,
        },
      ],
    };
    renderAt("/teacher/practice/1/report");
    expect(await screen.findByText("В очереди")).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "▶ Запустить сейчас" }),
    ).toBeNull();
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
    expect(screen.getByText(/Python \(3\.8\.1\)/)).toBeTruthy();
    expect(screen.getByText("1 / 2")).toBeTruthy();
    expect(screen.getByText("0,05 с из 1 с")).toBeTruthy();
    expect(screen.getByText("9 МБ из 256 МБ")).toBeTruthy();
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => r.textContent)).toEqual([
      "пример✓0,05 с9 МБ",
      "свойWA0,012 с3 МБ",
    ]);
  });

  it("«Все тесты»: вердикт вместо ✗, по клику — ввод, ответ и вывод", async () => {
    routes["GET /api/teacher/submissions/101"] = {
      body: {
        ...submission,
        tests: [
          verdict(1, "пример", "OK", 50, 9216),
          {
            ...verdict(2, "свой", "WA", 12, 3000),
            input: "2 2\n",
            expected: "4",
            output: "5\n",
            truncated: false,
          },
        ],
      },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    await heading();
    expect(screen.getByText("WA")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "свой" }));
    expect(screen.getByText("Вывод")).toBeTruthy();
    expect(screen.getByText("5", { selector: "pre" })).toBeTruthy();
    expect(screen.getByText("4", { selector: "pre" })).toBeTruthy();
  });

  it("длинный тест — «Показать полностью» берёт полный текст", async () => {
    const long = "1".repeat(3000);
    routes["GET /api/teacher/submissions/101"] = {
      body: {
        ...submission,
        tests: [
          {
            ...verdict(2, "большой", "TLE", 2000, 3000),
            input: long.slice(0, 2000),
            expected: "",
            output: null,
            truncated: true,
          },
        ],
      },
    };
    routes["GET /api/teacher/submissions/101/runs/3"] = {
      body: { input: long, expected: "", output: null },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    await heading();
    await userEvent.click(screen.getByRole("button", { name: "большой" }));
    await userEvent.click(screen.getByText("Показать полностью"));
    expect(await screen.findByText(long, { selector: "pre" })).toBeTruthy();
  });

  it("похожие работы: имя, группа, процент и ссылка на ту работу", async () => {
    routes["GET /api/teacher/submissions/101"] = {
      body: {
        ...submission,
        similar_to: [
          {
            submission_id: 102,
            user_id: 2,
            name: "Петров Иван",
            group: "БСБО-02-24",
            group_id: 6,
            percent: 93,
          },
        ],
      },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    const link = await screen.findByRole("link", { name: "Петров Иван" });
    // та самая работа, с которой посчитан процент, и сразу её группа
    expect(link.getAttribute("href")).toBe(
      "/teacher/practice/1/student/2/task/2?group=6&sid=102",
    );
    expect(screen.getByText(/БСБО-02-24/)).toBeTruthy();
    expect(screen.getByText("93%")).toBeTruthy();
    expect(screen.queryByText("Нет совпадений")).toBeNull();
  });

  it("похожие работы: видно, кто сдал первым", async () => {
    const peer = (
      id: number,
      name: string,
      sent_at: string,
      earlier: boolean,
    ) => ({
      submission_id: id,
      user_id: id,
      name,
      group: "",
      percent: 90,
      sent_at,
      earlier,
    });
    const similar_to = [
      peer(102, "Петров Иван", "2026-12-12T10:00:00Z", true),
      peer(103, "Ершов Максим", "2026-12-11T10:00:00Z", true),
      peer(104, "Гришин Артём", "2026-12-13T10:00:00Z", false),
    ];
    routes["GET /api/teacher/submissions/101"] = {
      body: { ...submission, similar_to },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    const chip = await screen.findByText("сдал первым");
    expect(chip.parentElement!.textContent).toContain("Ершов Максим");
  });

  it("почерк: что было обычно и что здесь", async () => {
    routes["GET /api/teacher/submissions/101"] = {
      body: {
        ...submission,
        style: {
          state: "changed",
          works: 5,
          reasons: [
            {
              title: "Имена",
              usual: "короткие (i, n)",
              now: "длинные (total)",
            },
          ],
        },
      },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    expect(
      await screen.findByText(
        "Имена: обычно короткие (i, n), здесь длинные (total)",
      ),
    ).toBeTruthy();
    expect(screen.getByText("отличается")).toBeTruthy();
  });

  it("частые ошибки группы: по нажатию остаются студенты с этой ошибкой", async () => {
    const failed = (
      sid: number,
      passed: number,
      ...failed_labels: string[]
    ) => ({
      ...result(10, sid, 1),
      passed,
      failed_labels,
    });
    const none = result(11, null, null);
    routes["GET /api/teacher/practices/1/groups/5/report"] = {
      body: {
        ...report,
        rows: [
          row(1, "Орлова Полина", [failed(100, 1, "Пустой массив"), none]),
          row(2, "Петров Иван", [failed(102, 1, "Пустой массив"), none]),
          row(3, "Яковлев Олег", [failed(103, 1, "Повторы"), none]),
          // не компилируется: не прошло всё, о тесте это ничего не говорит
          row(4, "Ершов Максим", [failed(104, 0, "Пустой массив"), none]),
        ],
      },
    };
    renderAt("/teacher/practice/1/report?group=5");
    const button = await screen.findByRole("button", {
      name: "1. Пустой массив: 2 из 4",
    });
    expect(screen.queryByRole("button", { name: /Повторы/ })).toBeNull();
    await userEvent.click(button);
    expect(screen.getAllByTestId("student-row")).toHaveLength(2);
    await userEvent.click(button);
    expect(screen.getAllByTestId("student-row")).toHaveLength(4);
  });

  it("похожая работа без группы (старый анализ) — по id отправки", async () => {
    routes["GET /api/teacher/submissions/101"] = {
      body: {
        ...submission,
        similar_to: [
          {
            submission_id: 102,
            user_id: 2,
            name: "Петров Иван",
            group: "",
            percent: 90,
          },
        ],
      },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    const link = await screen.findByRole("link", { name: "Петров Иван" });
    expect(link.getAttribute("href")).toBe("/teacher/practice/1/work/102");
  });

  it("sid в адресе — открывается именно эта отправка", async () => {
    routes["GET /api/teacher/submissions/103"] = {
      body: { ...submission, id: 103, source: "print(103)" },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5&sid=103");
    expect(await screen.findByText("print(103)")).toBeTruthy();
    expect(screen.queryByText("import heapq")).toBeNull();
  });

  it("комментарий на экране работы — к практике, не к задаче", async () => {
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    await heading();
    expect(screen.getByText("Комментарий к практике")).toBeTruthy();
  });

  it("песочница без времени и памяти — строк нет, а не 0", async () => {
    routes["GET /api/teacher/submissions/101"] = {
      body: {
        ...submission,
        tests: [
          {
            ...verdict(1, "пример", "OK", 0, 0),
            time_ms: null,
            memory_kb: null,
          },
        ],
      },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    await heading();
    expect(screen.queryByText("Макс. время")).toBeNull();
    expect(screen.queryByText("Макс. память")).toBeNull();
  });

  it("сохранение балла задачи шлёт ручной балл задачи, итог считает сервер", async () => {
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: 7.5, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/student/1/task/2");
    await heading();
    const input = screen.getByLabelText("Балл задачи");
    await userEvent.clear(input);
    await userEvent.type(input, "2,5");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/1/1")).toEqual({
      task_scores: { "11": 2.5 },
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

describe("ревью R14", () => {
  const heading = () => screen.findByRole("heading", { level: 2 });
  const withManual = () => {
    const [first, ...rest] = report.rows;
    const tasks = [first.tasks[0], result(11, 101, 3, null, 4)];
    routes["GET /api/teacher/practices/1/groups/5/report"] = {
      body: { ...report, rows: [{ ...first, tasks }, ...rest] },
    };
  };

  it("без своей копии шапки СДО: её рисует Moodle", async () => {
    renderAt("/teacher/practice/1/report");
    await screen.findAllByTestId("student-row");
    expect(screen.queryByText("Дистанционное обучение РТУ МИРЭА")).toBeNull();
    expect(screen.queryByText(/Алгоритмы и структуры данных/)).toBeNull();
  });

  it("с экрана работы — путь назад в отчёт", async () => {
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    await heading();
    expect(
      screen.getAllByRole("link", { name: "Ответы на задание" }).length,
    ).toBeGreaterThan(0);
  });

  it("ручной балл задачи — в ячейке отчёта с ✎ и в поле работы", async () => {
    withManual();
    renderAt("/teacher/practice/1/report");
    const row = (await screen.findAllByTestId("student-row"))[0];
    const cell = within(row).getAllByRole("link")[2].closest("td")!;
    expect(cell.textContent).toContain("4");
    expect(within(cell).getByTitle("Изменено вручную")).toBeTruthy();
    await userEvent.click(within(row).getAllByRole("link")[2]);
    expect(
      ((await screen.findByLabelText("Балл задачи")) as HTMLInputElement).value,
    ).toBe("4");
    expect(screen.getByText("из 5 · по тестам: 3")).toBeTruthy();
  });

  it("работа: балл выше максимума — ошибка без запроса, пустое поле снимает ручной балл", async () => {
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: null, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/student/1/task/2");
    await heading();
    const input = screen.getByLabelText("Балл задачи");
    await userEvent.clear(input);
    await userEvent.type(input, "6");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(screen.getByText("Балл должен быть от 0 до 5")).toBeTruthy();
    expect(sent("PUT", "/api/teacher/grades/1/1")).toBeUndefined();
    await userEvent.clear(input);
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/1/1").task_scores).toEqual({
      "11": null,
    });
  });

  it("отчёт: итог выше максимума — ошибка, пустой итог уходит как null", async () => {
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: null, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/report");
    await userEvent.click((await screen.findAllByTestId("total"))[0]);
    const input = screen.getByLabelText("Итог");
    await userEvent.clear(input);
    await userEvent.type(input, "11");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(screen.getByText("Балл должен быть от 0 до 10")).toBeTruthy();
    expect(sent("PUT", "/api/teacher/grades/1/1")).toBeUndefined();
    await userEvent.clear(input);
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/1/1").final_score).toBeNull();
  });

  it("итог округляется до сотых при показе и отправке", async () => {
    const [first, ...rest] = report.rows;
    routes["GET /api/teacher/practices/1/groups/5/report"] = {
      body: {
        ...report,
        rows: [{ ...first, final_score: 10.149999999999999 }, ...rest],
      },
    };
    routes["PUT /api/teacher/grades/1/1"] = {
      body: { final_score: 7.13, final_comment: "ок", locked_in_person: false },
    };
    renderAt("/teacher/practice/1/report");
    const total = (await screen.findAllByTestId("total"))[0];
    expect(total.textContent).toContain("10.15");
    expect(total.textContent).not.toContain("10.149");
    await userEvent.click(total);
    const input = screen.getByLabelText("Итог");
    await userEvent.clear(input);
    await userEvent.type(input, "7,125");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent("PUT", "/api/teacher/grades/1/1").final_score).toBe(7.13);
  });

  it("«Выставить в журнал» заблокирована на время запроса", async () => {
    let answer!: (r: Response) => void;
    const pending = new Promise<Response>((resolve) => (answer = resolve));
    const real = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input, init) =>
      String(input).endsWith("/publish") ? pending : real(input, init),
    );
    renderAt("/teacher/practice/1/report");
    const button = await screen.findByRole("button", {
      name: "Выставить в журнал",
    });
    await userEvent.click(button);
    expect((button as HTMLButtonElement).disabled).toBe(true);
    answer(
      json({
        body: { ...published, sent: 1 },
      }),
    );
    expect(await screen.findByText("Отправлено: 1")).toBeTruthy();
    expect((button as HTMLButtonElement).disabled).toBe(false);
  });

  it("тест без подписи называется по своему номеру", async () => {
    routes["GET /api/teacher/submissions/101"] = {
      body: { ...submission, tests: [verdict(1, "", "OK", 50, 9216)] },
    };
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    await heading();
    expect(screen.getByText("Тест 1")).toBeTruthy();
  });
});

describe("статус и отметки строки", () => {
  const student = (extra: Partial<ReportStudent>): ReportStudent => ({
    id: 1,
    name: "Орлова Полина",
    scores: [5],
    runScores: [5],
    manual: [false],
    submissions: [100],
    failed: [[]],
    flags: [[]],
    locked: false,
    comment: "",
    prelim: null,
    published: null,
    changed: "2026-11-20T15:10:00Z",
    ...extra,
  });

  it("выставлено в журнал после последней сдачи — «Оценено»", () => {
    expect(gradeStatus(student({ published: "2026-11-21T10:00:00Z" }))).toBe(
      "graded",
    );
  });

  it("сдал после выставления — снова «Отправлено для оценивания»", () => {
    expect(gradeStatus(student({ published: "2026-11-19T10:00:00Z" }))).toBe(
      "submitted",
    );
  });

  it("«Проходит только примеры» — отметка, как на бэкенде", async () => {
    routes["GET /api/teacher/practices/1/groups/5/report"] = {
      body: {
        ...report,
        rows: [
          row(3, "Яковлев Олег", [
            { ...result(10, 103, 1), only_examples: true },
            result(11, null, null),
          ]),
        ],
      },
    };
    renderAt("/teacher/practice/1/report");
    const [r] = await screen.findAllByTestId("student-row");
    expect(
      within(r).getByRole("img", { name: "Проходит только примеры" }),
    ).toBeTruthy();
  });
});

describe("черновик задачи", () => {
  // черновик между задачами: строки отчёта — только по опубликованным (live_tasks)
  beforeEach(() => {
    routes["GET /api/teacher/practices/1"] = {
      body: {
        ...practice,
        tasks: [
          task(10, 0, "Сумма"),
          { ...task(12, 1, "Черновик"), draft: true },
          task(11, 2, "Слияние"),
        ],
      },
    };
  });

  it("не колонка отчёта: баллы и итог в своих задачах", async () => {
    renderAt("/teacher/practice/1/report");
    const rows = await screen.findAllByTestId("student-row");
    const head = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(head).toEqual([
      "Студент",
      "Итог",
      "1. Сумма",
      "2. Слияние",
      "Статус",
      "Изменено",
    ]);
    const cells = within(rows[0]).getAllByRole("cell");
    expect(cells[1].textContent).toBe("8 / 10");
    expect(cells[3].textContent).toBe("3 / 5");
  });

  it("работа по номеру и по отправке — та же задача, что в отчёте", async () => {
    const heading = () => screen.findByRole("heading", { level: 2 });
    renderAt("/teacher/practice/1/student/1/task/2?group=5");
    expect((await heading()).textContent).toBe(
      "Орлова Полина · Задача 2. Слияние",
    );
  });

  it("адрес work/:sid при черновике перед задачей", async () => {
    renderAt("/teacher/practice/1/work/101");
    expect((await screen.findByRole("heading", { level: 2 })).textContent).toBe(
      "Орлова Полина · Задача 2. Слияние",
    );
  });
});

describe("flagsOf", () => {
  const base: Parameters<typeof flagsOf>[0] = {
    task_id: 1,
    submission_id: 1,
    passed: 8,
    total: 8,
    score: 10,
    manual_score: null,
    late: false,
    ai_level: null,
    findings: [],
    similar_to: [],
    only_examples: false,
  };
  const style = (text: string) => ({ kind: "formatting", text });

  it("склеивает замечания к оформлению в одну отметку", () => {
    const flags = flagsOf({
      ...base,
      findings: [
        style("a"),
        style("b"),
        style("c"),
        { kind: "forbidden", text: "рекурсия" },
      ],
    });
    expect(flags).toEqual([
      { kind: "bad", title: "рекурсия" },
      { kind: "warn", title: "Замечания к оформлению: 3" },
    ]);
  });

  it("первого из похожих отмечает отдельно, остальным называет его", () => {
    const peer = (name: string, sent_at: string, earlier: boolean) => ({
      name,
      sent_at,
      earlier,
    });
    const late = peer("Петров Иван", "2026-12-12T10:00:00Z", false);
    const early = peer("Ершов Максим", "2026-12-11T10:00:00Z", true);
    expect(flagsOf({ ...base, similar_to: [late] })).toEqual([
      { kind: "first", title: "Есть похожие работы, эта сдана первой" },
    ]);
    expect(flagsOf({ ...base, similar_to: [late, early] })).toEqual([
      {
        kind: "warn",
        title: "Похожа на другие работы, первым сдал Ершов М.",
      },
    ]);
    // анализ старше 13.12: кто первый, неизвестно
    expect(flagsOf({ ...base, similar_to: [{ name: "Петров Иван" }] })).toEqual(
      [{ kind: "warn", title: "Похожа на другие работы" }],
    );
  });

  it("одно замечание показывает как есть", () => {
    expect(flagsOf({ ...base, findings: [style("длинная строка")] })).toEqual([
      { kind: "warn", title: "длинная строка" },
    ]);
  });
});
