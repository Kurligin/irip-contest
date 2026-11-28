import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { students } from "./demo/students";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({ name: "Орлова Полина", role: "teacher" }),
        ),
    ),
  );
});

describe("отчёт преподавателя", () => {
  it("фильтр «только с флагами» оставляет 6 из 25", async () => {
    renderAt("/teacher/practice/1");
    expect(await screen.findAllByTestId("student-row")).toHaveLength(25);
    await userEvent.click(screen.getByLabelText("только с флагами"));
    expect(screen.getAllByTestId("student-row")).toHaveLength(6);
  });

  it("правка итога меняет число и ставит ✎", async () => {
    renderAt("/teacher/practice/1/report");
    const total = (await screen.findAllByTestId("total"))[0];
    expect(total.textContent).toContain("50");
    await userEvent.click(total);
    const input = screen.getByRole("spinbutton");
    await userEvent.clear(input);
    await userEvent.type(input, "33");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    const edited = screen.getAllByTestId("total")[0];
    expect(within(edited).getByText("33")).toBeTruthy();
    expect(within(edited).getByTitle("Изменено вручную").textContent).toBe("✎");
  });

  it("инициалы в шапке — из /api/me", async () => {
    renderAt("/teacher/practice/1/report");
    expect((await screen.findByTitle("Орлова Полина")).textContent).toBe("ОП");
  });
});

describe("студент", () => {
  it("отправка решения добавляет строку «Ожидает проверки»", async () => {
    renderAt("/practice/1/task/5");
    await screen.findByText("Задача 5. Пары с заданной суммой");
    expect(screen.queryAllByText("Ожидает проверки")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Отправить" }));
    expect(await screen.findAllByText("Ожидает проверки")).toHaveLength(1);
    expect(screen.getByText("Решение отправлено")).toBeTruthy();
  });

  it("без сессии в шапке «Гость»", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("", { status: 401 })),
    );
    renderAt("/practice/1");
    expect(await screen.findByTitle("Гость")).toBeTruthy();
    expect(screen.getByText("Сумма элементов")).toBeTruthy();
  });
});

describe("работа студента", () => {
  const heading = () => screen.findByRole("heading", { level: 2 });
  const flaggedOnly = students.filter((s) => s.flags.some((f) => f.length));

  it("полоса задач: 5 задач, текущая выделена, несданная неактивна", async () => {
    renderAt("/teacher/practice/1/student/11/task/4");
    await heading();
    const tabs = screen.getAllByTestId("task-tab");
    expect(tabs).toHaveLength(5);
    const current = tabs.find((t) => t.getAttribute("aria-current"));
    expect(current?.textContent).toContain("4. Слияние");
    expect(current?.querySelectorAll(".dot.bad")).toHaveLength(2);
    expect(tabs[4].textContent).toContain("—");
    expect(tabs[4].tagName).not.toBe("A");
    await userEvent.click(tabs[1]);
    expect((await heading()).textContent).toBe(
      "Комаров Денис · Задача 2. Максимум и его позиция",
    );
  });

  it("«Следующий студент» — следующий по отчёту", async () => {
    renderAt("/teacher/practice/1/student/11/task/4");
    await heading();
    const i = students.findIndex((s) => s.id === 11);
    await userEvent.click(screen.getByText("Следующий студент ►"));
    expect((await heading()).textContent).toContain(students[i + 1].name);
  });

  it("с фильтром флагов — следующий с флагами", async () => {
    renderAt("/teacher/practice/1/student/11/task/4?flagged=1");
    await heading();
    const i = flaggedOnly.findIndex((s) => s.id === 11);
    await userEvent.click(screen.getByText("Следующий студент ►"));
    expect((await heading()).textContent).toContain(flaggedOnly[i + 1].name);
  });

  it("старый адрес work/:sid открывает работу студента", async () => {
    renderAt("/teacher/practice/1/work/11");
    expect((await heading()).textContent).toContain("Комаров Денис");
  });
});

describe("ячейка отчёта", () => {
  it("открывает работу этого студента по этой задаче", async () => {
    renderAt("/teacher/practice/1/report");
    const row = (await screen.findAllByTestId("student-row"))[2];
    const name = row.querySelector("td")!.textContent;
    await userEvent.click(within(row).getAllByRole("link")[1]);
    expect((await screen.findByRole("heading", { level: 2 })).textContent).toBe(
      `${name} · Задача 2. Максимум и его позиция`,
    );
  });
});

describe("причины флагов текстом", () => {
  const komarov =
    "4. Слияние: Подозрение на использование ИИ: сильное (стиль, совпадение с нейросетью)";

  it("в режиме «только с флагами» — под строкой студента", async () => {
    renderAt("/teacher/practice/1/report");
    await screen.findAllByTestId("student-row");
    expect(screen.queryByText(komarov)).toBeNull();
    await userEvent.click(screen.getByLabelText("только с флагами"));
    expect(screen.getByText(komarov)).toBeTruthy();
    expect(screen.getAllByTestId("student-row")).toHaveLength(6);
  });
});
