import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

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
