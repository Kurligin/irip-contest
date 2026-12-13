import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { errorText } from "../api/http";
import {
  generateReference,
  generateTests,
  getTest,
  getTests,
  keepOwnAnswer,
  LANG_LABEL,
  saveReference,
  saveTests,
  takeReferenceAnswer,
  type ApiTask,
  type ApiTest,
  type TestBody,
  type TestKind,
} from "../api/tasks";

const GROUP: Record<TestKind, string> = {
  example: "Примеры",
  custom: "Свои",
  easy: "Простые",
  medium: "Средние",
  edge: "Краевые",
  killer: "Большие",
};

/** тест на странице: новый — без id; edited — ввод и ответ уходят на сервер */
type Item = Omit<ApiTest, "id" | "position"> & {
  id?: number;
  key: number;
  edited?: boolean;
  editing?: boolean;
};

let nextKey = 0;
const item = (t: ApiTest): Item => ({ ...t, key: nextKey++ });

const preview = (input: string) => {
  const [first, ...rest] = input.split("\n");
  const head = first.length > 20 ? first.slice(0, 20) : first;
  return rest.some((l) => l) || head !== first ? `${head} …` : head;
};

const kb = (size: number) => `${Math.ceil(size / 1024)} КБ`;

/** тело PUT .../tests: у неизменённых сохранённых — только id, текст остаётся прежним */
const testBody = (t: Item): TestBody => {
  const base = {
    label: t.label,
    kind: t.kind,
    valid: t.valid,
    invalid_reason: t.invalid_reason,
  };
  return t.id !== undefined && !t.edited
    ? { id: t.id, ...base }
    : { ...base, input: t.input, expected: t.expected };
};

type Note = { busy?: "tests" | "reference" | "save"; error?: string };

/** Подвкладка «Тесты» выбранной задачи; ключ — id задачи, при переключении монтируется заново. */
export function TaskTests({
  id,
  task,
  reload,
}: {
  id: string;
  task: ApiTask;
  reload: () => void;
}) {
  const [tests, setTests] = useState<Item[] | null>(null);
  const [note, setNote] = useState<Note>({});
  const taskId = task.id;
  const reference = task.reference_source;

  // вкладка не снимается при переходах: после смены эталона ответы тестов
  // пересчитаны сервером — перечитываем
  useEffect(() => {
    let alive = true;
    getTests(taskId).then(
      (list) => alive && setTests(list.map(item)),
      (e) => alive && setNote({ error: errorText(e) }),
    );
    return () => {
      alive = false;
    };
  }, [taskId, reference]);

  async function act(
    busy: NonNullable<Note["busy"]>,
    run: () => Promise<void>,
  ) {
    setNote({ busy });
    try {
      await run();
      setNote({});
    } catch (e) {
      setNote({ error: errorText(e) });
    }
  }

  const generate = () =>
    act("tests", async () => setTests((await generateTests(taskId)).map(item)));

  // эталон без редактора: сгенерировать и сразу сохранить, ответы тестов пересчитает сервер;
  // свой эталон преподавателя не заменяем без спроса
  const generateRef = () => {
    if (
      reference &&
      !window.confirm(
        "Заменить эталонное решение сгенерированным? Текущий эталон пропадёт.",
      )
    )
      return;
    return act("reference", async () => {
      const draft = await generateReference(
        taskId,
        task.reference_lang ?? "python",
      );
      await saveReference(taskId, draft.lang, draft.source);
      setTests((await getTests(taskId)).map(item));
      reload();
    });
  };

  const save = () =>
    act("save", async () => {
      setTests(
        (await saveTests(taskId, (tests ?? []).map(testBody))).map(item),
      );
    });

  const update = (key: number, change: Partial<Item>) =>
    setTests((list) =>
      (list ?? []).map((t) => (t.key === key ? { ...t, ...change } : t)),
    );

  const openFull = (t: Item, editing = false) =>
    act("save", async () => {
      const full = await getTest(t.id!);
      update(t.key, {
        input: full.input,
        expected: full.expected,
        reference_output: full.reference_output,
        truncated: false,
        editing,
      });
    });

  // эталон не согласен с ответом: преподаватель выбирает, сервер снимает флаг
  const choose = (t: Item, pick: (id: number) => Promise<ApiTest>) =>
    act("save", async () => {
      const fresh = await pick(t.id!);
      update(t.key, { ...fresh, edited: false, editing: false });
    });

  const addCustom = () =>
    setTests((list) => [
      ...(list ?? []),
      {
        key: nextKey++,
        label: "Свой тест",
        kind: "custom",
        input: "",
        expected: "",
        valid: true,
        invalid_reason: "",
        reference_output: null,
        ref_checked: true,
        truncated: false,
        input_size: 0,
        expected_size: 0,
        edited: true,
        editing: true,
      },
    ]);

  const list = tests ?? [];
  const groups = [...new Set(list.map((t) => GROUP[t.kind]))];

  return (
    <>
      <div className="row toolbar">
        <span>
          Эталонное решение:{" "}
          {task.reference_lang
            ? (task.reference_name ??
              LANG_LABEL[task.reference_lang] ??
              task.reference_lang)
            : "не задано"}
        </span>
        <Link to={`/teacher/practice/${id}/tasks`}>Открыть</Link>
        <button
          className="btn secondary"
          disabled={note.busy !== undefined}
          onClick={generateRef}
        >
          {note.busy === "reference" ? "Генерируем…" : "Сгенерировать"}
        </button>
        <span className="spacer"></span>
        <button
          className="btn"
          disabled={note.busy !== undefined}
          onClick={generate}
        >
          {note.busy === "tests" ? "Генерируем…" : "⟳ Сгенерировать тесты"}
        </button>
        <button
          className="btn secondary"
          // список не загрузился: «Сохранить» заменило бы все тесты одним новым
          disabled={note.busy !== undefined || !tests}
          onClick={addCustom}
        >
          + Свой тест
        </button>
      </div>
      {note.error && <p className="bad-text">{note.error}</p>}
      <div className="test-list">
        <div className="test-head">
          <span>№</span>
          <span>Тест</span>
          <span>Ввод</span>
          <span>Ответ эталона</span>
          <span></span>
        </div>
        {groups.map((g) => {
          const inGroup = list.filter((t) => GROUP[t.kind] === g);
          return (
            <div key={g}>
              <div className="group-head">{g}</div>
              {inGroup.map((t) => (
                <details
                  className="test"
                  open={t.editing || list.indexOf(t) === 0}
                  key={t.key}
                >
                  <summary>
                    <span className="n muted">{list.indexOf(t) + 1}</span>
                    <span>{t.label || g}</span>
                    <span className="mono muted">{preview(t.input)}</span>
                    {t.valid && !t.ref_checked ? (
                      <span className="muted">не проверено эталоном</span>
                    ) : t.valid ? (
                      <span className="ok-text">✓ получен</span>
                    ) : (
                      <span className="bad-text">
                        ✕ {t.invalid_reason || "эталон не прошёл"}
                      </span>
                    )}
                    <a
                      href="#"
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        if (t.truncated) openFull(t, true);
                        else update(t.key, { editing: true });
                      }}
                    >
                      Изменить
                    </a>
                  </summary>
                  {t.editing ? (
                    <div className="io">
                      <textarea
                        className="code"
                        rows={3}
                        aria-label="Ввод"
                        value={t.input}
                        onChange={(e) =>
                          update(t.key, {
                            input: e.target.value,
                            edited: true,
                          })
                        }
                      />
                      <textarea
                        className="code"
                        rows={3}
                        aria-label="Ожидаемый вывод"
                        value={t.expected}
                        onChange={(e) =>
                          update(t.key, {
                            expected: e.target.value,
                            edited: true,
                            valid: true,
                            invalid_reason: "",
                          })
                        }
                      />
                    </div>
                  ) : t.reference_output !== null && !t.edited ? (
                    <>
                      <div className="io three">
                        <div>
                          Ввод
                          <pre>{t.input}</pre>
                        </div>
                        <div>
                          Ваш ответ
                          <pre>
                            {t.expected || (
                              <span className="muted">(пусто)</span>
                            )}
                          </pre>
                        </div>
                        <div>
                          Ответ эталона
                          <pre>
                            {t.reference_output || (
                              <span className="muted">(пусто)</span>
                            )}
                          </pre>
                        </div>
                      </div>
                      <div className="row choice">
                        {t.truncated && (
                          <a
                            href="#"
                            className="small"
                            onClick={(e) => {
                              e.preventDefault();
                              openFull(t);
                            }}
                          >
                            Показать полностью
                          </a>
                        )}
                        <button
                          className="btn secondary"
                          disabled={note.busy !== undefined}
                          onClick={() => choose(t, takeReferenceAnswer)}
                        >
                          Взять ответ эталона
                        </button>
                        <button
                          className="btn secondary"
                          disabled={note.busy !== undefined}
                          onClick={() => choose(t, keepOwnAnswer)}
                        >
                          Оставить свой
                        </button>
                      </div>
                    </>
                  ) : (
                    <div className="io">
                      <div>
                        Ввод
                        <pre>{t.input}</pre>
                        {t.truncated && (
                          <a
                            href="#"
                            className="small"
                            onClick={(e) => {
                              e.preventDefault();
                              openFull(t);
                            }}
                          >
                            Показать полностью (
                            {kb(t.input_size + t.expected_size)})
                          </a>
                        )}
                      </div>
                      <div>
                        Ожидаемый вывод
                        <pre>
                          {/* у своего теста ответ — преподавателя, его не прячем */}
                          {!t.valid && t.kind !== "custom" ? (
                            <span className="muted">—</span>
                          ) : (
                            t.expected || <span className="muted">(пусто)</span>
                          )}
                        </pre>
                      </div>
                    </div>
                  )}
                </details>
              ))}
            </div>
          );
        })}
      </div>
      <div className="row">
        <button
          className="btn lg"
          disabled={note.busy !== undefined || !tests}
          onClick={save}
        >
          Сохранить тесты
        </button>
      </div>
    </>
  );
}
