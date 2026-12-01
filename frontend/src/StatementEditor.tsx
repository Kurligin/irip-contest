import { useRef, useState } from "react";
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

/** Поле условия (Markdown + формулы) с панелью вставки и предпросмотром.
 * Значение уходит в форму полем `name`, textarea остаётся в форме и в предпросмотре. */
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

  function wrap(before: string, after: string, sample: string) {
    const el = area.current;
    if (!el) return;
    const { selectionStart: s, selectionEnd: e } = el;
    const picked = text.slice(s, e) || sample;
    setText(text.slice(0, s) + before + picked + after + text.slice(e));
    const from = s + before.length;
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(from, from + picked.length);
    });
  }

  return (
    <div className="field statement">
      <div className="field-head">
        <span>Условие</span>
        <span className="spacer"></span>
        {!preview &&
          TOOLS.map(([label, title, before, after, sample]) => (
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
        onChange={(e) => setText(e.target.value)}
      />
      {preview && (
        <div className="md-preview">
          <Markdown text={text} />
        </div>
      )}
    </div>
  );
}
