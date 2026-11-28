import { render, screen } from "@testing-library/react";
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
  it("без сессии — «Откройте практику из курса в СДО»", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("", { status: 401 })),
    );
    renderAt("/practice/1");
    expect(
      await screen.findByText("Откройте практику из курса в СДО"),
    ).toBeTruthy();
  });
});

describe("во фрейме Moodle", () => {
  it("заголовок практики не дублируется: его показывает Moodle", async () => {
    vi.spyOn(window, "top", "get").mockReturnValue({} as Window);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("", { status: 401 })),
    );
    renderAt("/practice/1");
    await screen.findByText("Откройте практику из курса в СДО");
    expect(document.querySelector("main.content.embedded")).toBeTruthy();
    vi.restoreAllMocks();
  });
});
