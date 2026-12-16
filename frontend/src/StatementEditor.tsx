import { useRef, useState } from "react";
import katex from "katex";
import { Markdown } from "./Markdown";

const TABLE = "\n| Ввод | Вывод |\n| --- | --- |\n| 1 | 2 |\n";

// [подпись, title, до, после, образец на месте пустого выделения]
const TOOLS: [string, string, string, string, string][] = [
  ["Ж", "Жирный", "**", "**", "текст"],
  ["</>", "Код", "`", "`", "код"],
  ["x²", "Формула в строке", "$", "$", "x^2"],
  ["∑", "Формула блоком", "\n$$\n", "\n$$\n", "\\sum_{i=1}^{n} a_i"],
  ["⊞", "Таблица", TABLE, "", ""],
];

// [как выглядит, title, до, после, образец]: выделенный текст встаёт на место образца
const FORMULAS: [string, string, string, string, string][] = [
  ["\\frac{a}{b}", "Дробь", "\\frac{", "}{b}", "a"],
  ["x^{n}", "Степень", "", "^{n}", "x"],
  ["a_{i}", "Индекс", "", "_{i}", "a"],
  ["\\sqrt{x}", "Корень", "\\sqrt{", "}", "x"],
  ["\\sum_{i=1}^{n}", "Сумма", "\\sum_{i=1}^{n} ", "", "a_i"],
  ["\\prod_{i=1}^{n}", "Произведение", "\\prod_{i=1}^{n} ", "", "a_i"],
  ["\\le", "Меньше или равно", "", " \\le ", ""],
  ["\\ge", "Больше или равно", "", " \\ge ", ""],
  ["\\ne", "Не равно", "", " \\ne ", ""],
  ["\\cdot", "Умножение", "", " \\cdot ", ""],
  ["\\log_2 n", "Логарифм", "\\log_2 ", "", "n"],
  ["O(n \\log n)", "Асимптотика", "O(", ")", "n \\log n"],
  ["\\lfloor x \\rfloor", "Целая часть", "\\lfloor ", " \\rfloor", "x"],
  ["|x|", "Модуль", "|", "|", "x"],
  ["10^{9}", "Предел значения", "10^{", "}", "9"],
  ["1 \\le n \\le 10^5", "Ограничение", "1 \\le ", " \\le 10^5", "n"],
];

const render = (tex: string) => ({
  __html: katex.renderToString(tex, { throwOnError: false }),
});

/** Курсор внутри формулы: открыт блок `$$` или нечётное число одиночных `$` до него. */
export function inMath(before: string) {
  const clean = before.replace(/\\\$/g, "");
  const blocks = clean.split("$$");
  return (
    blocks.length % 2 === 0 ||
    (blocks.at(-1)!.match(/\$/g) ?? []).length % 2 === 1
  );
}

/** Поле условия (Markdown + формулы) с панелью вставки и предпросмотром.
 * Значение уходит в форму полем `name`, textarea остаётся в форме и в предпросмотре.
 * Отмена своя: вставка кнопками ломает встроенную историю браузера. */
export function StatementEditor({
  name,
  initial,
}: {
  name: string;
  initial: string;
}) {
  const [text, setText] = useState(initial);
  const [preview, setPreview] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const [palette, setPalette] = useState(false);
  const past = useRef<string[]>([]);
  const future = useRef<string[]>([]);
  const typedAt = useRef(0);

  // новое значение; набор подряд (пауза меньше секунды) — один шаг отмены
  function change(next: string, typing = false) {
    const now = Date.now();
    if (!typing || now - typedAt.current > 1000) past.current.push(text);
    typedAt.current = typing ? now : 0;
    future.current = [];
    setText(next);
  }

  function travel(from: string[], to: string[]) {
    const prev = from.pop();
    if (prev === undefined) return;
    to.push(text);
    typedAt.current = 0;
    setText(prev);
  }

  function wrap(before: string, after: string, sample: string, math = false) {
    const el = area.current;
    if (!el) return;
    const { selectionStart: s, selectionEnd: e } = el;
    const picked = text.slice(s, e) || sample;
    const dollar = math && !inMath(text.slice(0, s)) ? "$" : "";
    const head = dollar + before;
    change(text.slice(0, s) + head + picked + after + dollar + text.slice(e));
    const from = s + head.length;
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(from, from + picked.length);
    });
  }

  function keys(e: React.KeyboardEvent) {
    if (!(e.ctrlKey || e.metaKey)) return;
    const k = e.key.toLowerCase();
    if (k === "z" || k === "я") {
      e.preventDefault();
      if (e.shiftKey) travel(future.current, past.current);
      else travel(past.current, future.current);
    } else if (k === "y" || k === "н") {
      e.preventDefault();
      travel(future.current, past.current);
    }
  }

  return (
    <div className="field statement">
      <div className="field-head">
        <span>Условие</span>
        <span className="spacer"></span>
        {!preview && (
          <>
            {TOOLS.map(([label, title, before, after, sample]) => (
              <button
                type="button"
                className="tool"
                title={title}
                aria-label={title}
                key={title}
                onClick={() => wrap(before, after, sample)}
              >
                {label}
              </button>
            ))}
            <details className="formulas" open={palette}>
              <summary
                className="tool"
                onClick={(e) => {
                  e.preventDefault();
                  setPalette(!palette);
                }}
              >
                Формула
              </summary>
              {palette && (
                <div className="formula-grid">
                  {FORMULAS.map(([tex, title, before, after, sample]) => (
                    <button
                      type="button"
                      title={title}
                      aria-label={title}
                      key={title}
                      onClick={() => {
                        setPalette(false);
                        wrap(before, after, sample, true);
                      }}
                      dangerouslySetInnerHTML={render(tex)}
                    />
                  ))}
                </div>
              )}
            </details>
          </>
        )}
        <span className="seg">
          <button
            type="button"
            className={preview ? "" : "on"}
            onClick={() => setPreview(false)}
          >
            Текст
          </button>
          <button
            type="button"
            className={preview ? "on" : ""}
            onClick={() => setPreview(true)}
          >
            Предпросмотр
          </button>
        </span>
      </div>
      <textarea
        ref={area}
        rows={8}
        name={name}
        aria-label="Условие"
        hidden={preview}
        value={text}
        onChange={(e) => change(e.target.value, true)}
        onKeyDown={keys}
      />
      {preview && (
        <div className="md-preview">
          <Markdown text={text} />
        </div>
      )}
    </div>
  );
}
