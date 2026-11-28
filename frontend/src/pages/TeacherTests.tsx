import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  errorText,
  generateReference,
  generateTests,
  getTeacherPractice,
  getTest,
  getTests,
  LANG_LABEL,
  layoutPractice,
  orError,
  saveReference,
  saveTests,
  type ApiTest,
  type TestBody,
  type TestKind,
} from "../api/tasks";
import { useLoad } from "../useLoad";
import { LoadError, TaskStrip, TeacherLayout } from "./TeacherLayout";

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

const plural = (n: number, [one, few, many]: string[]) => {
  const d = n % 10;
  const dd = n % 100;
  if (d === 1 && dd !== 11) return `${n} ${one}`;
  if (d >= 2 && d <= 4 && (dd < 12 || dd > 14)) return `${n} ${few}`;
  return `${n} ${many}`;
};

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

export function TeacherTests() {
  const { id = "" } = useParams();
  const [version, setVersion] = useState(0);
  const data = useLoad(() => orError(getTeacherPractice(id)), [id, version]);
  const [n, setN] = useState(1);
  const [tests, setTests] = useState<Item[] | null>(null);
  const [note, setNote] = useState<Note>({});
  const task =
    data && !("error" in data)
      ? data.tasks[Math.min(n, data.tasks.length) - 1]
      : undefined;
  // долгий ответ пишем, только если его задача всё ещё открыта
  const current = useRef<number | undefined>(undefined);
  current.current = task?.id;

  useEffect(() => {
    if (!task) return;
    let alive = true;
    setTests(null);
    getTests(task.id).then(
      (list) => alive && setTests(list.map(item)),
      (e) => alive && setNote({ error: errorText(e) }),
    );
    return () => {
      alive = false;
    };
  }, [task?.id]);

  if (!data) return null;
  if ("error" in data) return <LoadError text={data.error} />;
  if (!task)
    return (
      <TeacherLayout practice={layoutPractice(data)} id={id}>
        <p className="muted">В практике пока нет задач.</p>
      </TeacherLayout>
    );
  const taskId = task.id;
  const setMine = (list: Item[]) => {
    if (current.current === taskId) setTests(list);
  };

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
    act("tests", async () => setMine((await generateTests(taskId)).map(item)));

  // эталон без редактора: сгенерировать и сразу сохранить, ответы тестов пересчитает сервер
  const generateRef = () =>
    act("reference", async () => {
      const draft = await generateReference(
        taskId,
        task.reference_lang ?? "python",
      );
      await saveReference(taskId, draft.lang, draft.source);
      setMine((await getTests(taskId)).map(item));
      setVersion((v) => v + 1);
    });

  const save = () =>
    act("save", async () => {
      setMine((await saveTests(taskId, (tests ?? []).map(testBody))).map(item));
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
        truncated: false,
        editing,
      });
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
        truncated: false,
        input_size: 0,
        expected_size: 0,
        edited: true,
        editing: true,
      },
    ]);

  const list = tests ?? [];
  const ready = list.filter((t) => t.valid).length;
  const groups = [...new Set(list.map((t) => GROUP[t.kind]))];
  const lines = task.reference_source?.trim().split("\n").length ?? 0;

  return (
    <TeacherLayout practice={layoutPractice(data)} id={id}>
      <TaskStrip
        count={data.tasks.length}
        current={n}
        name={task.title}
        onSelect={(next) => {
          setN(next);
          setNote({});
        }}
      />
      <div className="card step">
        <span className={task.reference_source ? "n done" : "n"}>1</span>
        <div className="row">
          <div>
            <h3 style={{ margin: 0 }}>Эталонное решение</h3>
            <span className="muted">
              {task.reference_lang
                ? `${LANG_LABEL[task.reference_lang] ?? task.reference_lang} · ${plural(lines, ["строка", "строки", "строк"])}`
                : "Не задано"}
            </span>
          </div>
          <span className="spacer"></span>
          <Link className="btn secondary" to={`/teacher/practice/${id}/task`}>
            Открыть
          </Link>
          <button
            className="btn secondary"
            disabled={note.busy !== undefined}
            onClick={generateRef}
          >
            {note.busy === "reference" ? "Генерируем…" : "Сгенерировать"}
          </button>
        </div>
      </div>
      <div className="card step">
        <span className={list.length ? "n done" : "n"}>2</span>
        <div className="row">
          <div>
            <h3 style={{ margin: 0 }}>Тесты</h3>
            <span className="muted">
              {plural(list.length, ["тест", "теста", "тестов"])}
            </span>
          </div>
          <span className="spacer"></span>
          <button
            className="btn lg"
            disabled={note.busy !== undefined}
            onClick={generate}
          >
            {note.busy === "tests" ? "Генерируем…" : "⟳ Сгенерировать тесты"}
          </button>
          <button
            className="btn secondary"
            disabled={note.busy !== undefined}
            onClick={addCustom}
          >
            + Свой тест
          </button>
        </div>
        {note.error && <p className="bad-text">{note.error}</p>}
      </div>
      <div className="card step">
        <span className="n">3</span>
        <div>
          <div className="row">
            <h3 style={{ margin: 0 }}>Проверьте тесты</h3>
            <span className="spacer"></span>
            <span className="ok-text">{ready} готовы</span>
            {ready < list.length && (
              <span className="bad-text">
                {list.length - ready} с проблемой
              </span>
            )}
          </div>
          {groups.map((g) => {
            const inGroup = list.filter((t) => GROUP[t.kind] === g);
            return (
              <div key={g}>
                <div className="group-head">
                  {g}{" "}
                  <span className="muted" style={{ fontWeight: 400 }}>
                    {inGroup.length}
                  </span>
                </div>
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
                      {t.valid ? (
                        <span className="ok-text">
                          ✓ Ответ получен эталоном
                        </span>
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
                            {!t.valid ? (
                              <span className="muted">—</span>
                            ) : (
                              t.expected || (
                                <span className="muted">(пусто)</span>
                              )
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
      </div>
      <div className="row">
        <button
          className="btn lg"
          disabled={note.busy !== undefined || !tests}
          onClick={save}
        >
          Сохранить тесты
        </button>
        <Link to={`/teacher/practice/${id}/groups`}>
          Дальше: группы и прогон →
        </Link>
      </div>
    </TeacherLayout>
  );
}
