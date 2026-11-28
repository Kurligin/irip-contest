import { render, screen } from "@testing-library/react";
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
