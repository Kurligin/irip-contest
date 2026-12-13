import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { outsideMoodle } from "./outside";

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status });

const own = {
  id: 5,
  title: "Практика 1",
  course: "Алгоритмы",
  deadline: null,
  tasks: [],
  progress: { solved: 0, total: 0 },
  published: null,
};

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

let student: () => Response;
beforeEach(() => {
  student = () => json(own);
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) =>
    String(input).startsWith("/api/teacher/")
      ? json({ detail: "teachers of this course only" }, 403)
      : student(),
  );
});
afterEach(() => vi.restoreAllMocks());

describe("студент на адресе преподавателя", () => {
  it.each(["report", "groups", "tasks", "student/3/task/1", "work/9"])(
    "/%s → его страница практики",
    async (page) => {
      renderAt(`/teacher/practice/5/${page}`);
      expect(await screen.findByText("Прогресс")).toBeTruthy();
      expect(screen.getByTestId("where").textContent).toBe("/practice/5");
      expect(screen.queryByText("Откройте практику из курса в СДО")).toBeNull();
    },
  );

  it("чужая практика — текст, а не круг переходов", async () => {
    student = () => json({ detail: "Нет доступа к этой практике" }, 403);
    renderAt("/teacher/practice/5/report");
    expect(
      await screen.findByText("Откройте практику из курса в СДО"),
    ).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/practice/5");
  });
});

describe("страница не во фрейме Moodle", () => {
  it("уходит на адрес, который решает, кто вошёл", () => {
    expect(outsideMoodle("/teacher/practice/5/report")).toBe("/lti/open/5");
    expect(outsideMoodle("/practice/12/task/2")).toBe("/lti/open/12");
    expect(outsideMoodle("/practice/x//evil.test")).toBe("/lti/open/0");
  });

  it("во фрейме никуда не уходит", () => {
    vi.spyOn(window, "top", "get").mockReturnValue({} as Window);
    expect(outsideMoodle("/teacher/practice/5/report")).toBeNull();
  });

  // main.tsx выполняется целиком: переход вместо отрисовки, без запросов к API
  it.each([
    [false, "/lti/open/5", 0],
    [true, undefined, 1],
  ])("DEV=%s: переход %s", async (dev, to, shown) => {
    vi.resetModules();
    vi.stubEnv("DEV", dev);
    document.body.innerHTML = '<div id="root"></div>';
    const replace = vi.fn();
    vi.stubGlobal("location", {
      pathname: "/teacher/practice/5/report",
      replace,
    });
    const renderRoot = vi.fn();
    vi.doMock("react-dom/client", () => ({
      createRoot: () => ({ render: renderRoot }),
    }));
    await import("./main");
    expect(replace.mock.calls[0]?.[0]).toBe(to);
    expect(renderRoot).toHaveBeenCalledTimes(shown);
    expect(fetch).not.toHaveBeenCalled();
    vi.doUnmock("react-dom/client");
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    document.body.innerHTML = "";
  });
});
