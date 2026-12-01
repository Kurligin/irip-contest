import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";
import { StatementEditor } from "./StatementEditor";

describe("Markdown", () => {
  it("рендерит заголовок, жирный и таблицу", () => {
    render(
      <Markdown
        text={
          "### Формат ввода\n\n**n** чисел\n\n| a | b |\n| - | - |\n| 1 | 2 |"
        }
      />,
    );
    expect(screen.getByRole("heading", { name: "Формат ввода" })).toBeTruthy();
    expect(screen.getByText("n").tagName).toBe("STRONG");
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("превращает формулы в разметку KaTeX", () => {
    const { container } = render(
      <Markdown
        text={"Ограничение $0 \\le n \\le 10^5$\n\n$$\n\\sum a_i\n$$"}
      />,
    );
    expect(container.querySelectorAll(".katex").length).toBe(2);
    expect(container.querySelector(".katex-display")).not.toBeNull();
    expect(container.textContent).not.toContain("$");
  });

  it("не вставляет сырой HTML в DOM", () => {
    const { container } = render(
      <Markdown
        text={
          '<script>window.hacked = 1</script>\n\n<img src=x onerror="alert(1)">'
        }
      />,
    );
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect((window as { hacked?: number }).hacked).toBeUndefined();
  });

  it("не пропускает javascript: в ссылках", () => {
    const { container } = render(<Markdown text="[x](javascript:alert(1))" />);
    expect(
      container.querySelector("a")?.getAttribute("href") ?? "",
    ).not.toMatch(/javascript/);
  });
});

describe("StatementEditor", () => {
  it("вставляет формулу и показывает предпросмотр, значение остаётся в форме", () => {
    const { container } = render(
      <form>
        <StatementEditor name="statement" initial="Дано n" />
      </form>,
    );
    const area = screen.getByLabelText("Условие") as HTMLTextAreaElement;
    area.setSelectionRange(5, 6);
    fireEvent.click(screen.getByTitle("Формула в строке"));
    expect(area.value).toBe("Дано $n$");

    fireEvent.click(screen.getByText("Предпросмотр"));
    expect(container.querySelector(".md-preview .katex")).not.toBeNull();
    const form = container.querySelector("form")!;
    expect(new FormData(form).get("statement")).toBe("Дано $n$");
  });
});
