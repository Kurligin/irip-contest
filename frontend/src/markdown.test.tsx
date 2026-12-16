import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";
import { StatementEditor, inMath } from "./StatementEditor";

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

  it("формула из набора: выделенное встаёт внутрь, вне формулы добавляются $", () => {
    render(<StatementEditor name="statement" initial="Дано n" />);
    const area = screen.getByLabelText("Условие") as HTMLTextAreaElement;
    area.setSelectionRange(5, 6);
    fireEvent.click(screen.getByText("Формула"));
    fireEvent.click(screen.getByTitle("Корень"));
    expect(screen.queryByTitle("Степень")).toBeNull(); // набор закрылся
    expect(area.value).toBe("Дано $\\sqrt{n}$");
    area.setSelectionRange(12, 13); // внутри формулы — без новых $
    fireEvent.click(screen.getByText("Формула"));
    fireEvent.click(screen.getByTitle("Степень"));
    expect(area.value).toBe("Дано $\\sqrt{n^{n}}$");
  });

  it("Ctrl+Z отменяет вставку и набор, Ctrl+Shift+Z возвращает", () => {
    render(<StatementEditor name="statement" initial="Дано n" />);
    const area = screen.getByLabelText("Условие") as HTMLTextAreaElement;
    fireEvent.change(area, { target: { value: "" } });
    expect(area.value).toBe("");
    fireEvent.keyDown(area, { key: "z", ctrlKey: true });
    expect(area.value).toBe("Дано n");
    fireEvent.keyDown(area, { key: "z", metaKey: true, shiftKey: true });
    expect(area.value).toBe("");
    fireEvent.keyDown(area, { key: "я", ctrlKey: true }); // русская раскладка
    area.setSelectionRange(0, 0);
    fireEvent.click(screen.getByTitle("Жирный"));
    expect(area.value).toBe("**текст**Дано n");
    fireEvent.keyDown(area, { key: "z", ctrlKey: true });
    expect(area.value).toBe("Дано n");
  });

  it("формула рядом с готовой не склеивается, `$` из выделения не режет её", () => {
    render(<StatementEditor name="statement" initial="$n$" />);
    const area = screen.getByLabelText("Условие") as HTMLTextAreaElement;
    area.setSelectionRange(3, 3);
    fireEvent.click(screen.getByText("Формула"));
    fireEvent.click(screen.getByTitle("Корень"));
    expect(area.value).toBe("$n$ $\\sqrt{x}$");
    area.setSelectionRange(0, 3);
    fireEvent.click(screen.getByText("Формула"));
    fireEvent.click(screen.getByTitle("Корень"));
    expect(area.value).toBe("$\\sqrt{n}$ $\\sqrt{x}$");
  });

  it("несохранённое условие — браузер переспросит при закрытии вкладки", () => {
    const close = () => {
      const e = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    const { rerender } = render(<StatementEditor name="s" initial="Дано n" />);
    expect(close()).toBe(false);
    const area = screen.getByLabelText("Условие");
    fireEvent.change(area, { target: { value: "Дано m" } });
    expect(close()).toBe(true);
    rerender(<StatementEditor name="s" initial="Дано m" />); // сохранили
    expect(close()).toBe(false);
  });
});

describe("inMath", () => {
  it("учитывает блоки $$ и экранированный \\$", () => {
    expect(inMath("a $x")).toBe(true);
    expect(inMath("a $x$ b")).toBe(false);
    expect(inMath("$$\n x")).toBe(true);
    expect(inMath("$$ a $$ и $b$ ")).toBe(false);
    expect(inMath("цена \\$5 и $y")).toBe(true);
  });
});
