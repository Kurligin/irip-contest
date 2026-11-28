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
  it("без сессии в шапке «Гость»", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("", { status: 401 })),
    );
    renderAt("/practice/1");
    expect(await screen.findByTitle("Гость")).toBeTruthy();
    expect(screen.getByText("Откройте практику из курса в СДО")).toBeTruthy();
  });
});
