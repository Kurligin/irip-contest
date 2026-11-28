import { useState, type FormEvent, type KeyboardEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  addTask,
  deleteTask,
  errorText,
  generateReference,
  getTeacherPractice,
  LANG_LABEL,
  layoutPractice,
  orError,
  saveReference,
  saveTask,
  type ApiTask,
  type TaskBody,
} from "../api/tasks";
import { useLoad } from "../useLoad";
import { LoadError, TaskStrip, TeacherLayout } from "./TeacherLayout";

type Catalog = Record<string, string>;

/** id конструкции из правил → текст чипа */
export function ruleText(id: string, catalog: Catalog): string {
  if (id in catalog) return catalog[id];
  if (id.startsWith("call:")) return `${id.slice(5)}()`;
  if (id.startsWith("import:")) return `import ${id.slice(7)}`;
  return id;
}

/** текст из поля → id: подпись каталога, «import x» / «#include <x>» — библиотека, иначе вызов */
export function ruleId(text: string, catalog: Catalog): string {
  const known = Object.keys(catalog).find(
    (id) => id === text || catalog[id] === text,
  );
  if (known) return known;
  const lib = /^(?:import\s+|#include\s*<)([\w.:/]+)>?$/.exec(text);
  if (lib) return `import:${lib[1]}`;
  return `call:${text.replace(/\(\)$/, "")}`;
}

/** Чипы запрещённых конструкций: ✕ убирает, Enter в поле добавляет; значения — скрытыми полями формы. */
export function RuleChips({
  initial,
  catalog,
}: {
  initial: string[];
  catalog: Catalog;
}) {
  const [rules, setRules] = useState(initial);
  const [draft, setDraft] = useState("");

  function add(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const value = draft.trim() && ruleId(draft.trim(), catalog);
    if (value && !rules.includes(value)) setRules([...rules, value]);
    setDraft("");
  }

  return (
    <>
      <div className="tags">
        {rules.map((r) => (
          <span className="tag bad" key={r}>
            <code style={{ color: "inherit" }}>{ruleText(r, catalog)}</code>
            <input type="hidden" name="forbidden" value={r} />
            <button
              type="button"
              title="Убрать"
              onClick={() => setRules(rules.filter((x) => x !== r))}
            >
              ✕
            </button>
          </span>
        ))}
        <input
          type="text"
          list="catalog"
          placeholder="+ функция, модуль или конструкция"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={add}
        />
      </div>
      <datalist id="catalog">
        {Object.values(catalog).map((c) => (
          <option value={c} key={c} />
        ))}
      </datalist>
    </>
  );
}

const SHOWN_LANGS = ["cpp", "python", "go"];

/** поля формы → тело PUT /api/teacher/tasks/{id} */
function taskBody(form: HTMLFormElement, task: ApiTask): TaskBody {
  const f = new FormData(form);
  const text = (key: string) => String(f.get(key) ?? "");
  const all = (key: string) => f.getAll(key).map(String);
  const outputs = all("ex_out");
  const forbidden = all("forbidden");
  const lib = (r: string) => r.startsWith("import:");
  return {
    title: text("title"),
    statement_md: text("statement"),
    examples: all("ex_in")
      .map((input, i) => ({ input, output: outputs[i] }))
      .filter((ex) => ex.input || ex.output),
    time_limit_ms: Math.round(Number(text("time")) * 1000),
    memory_mb: Number(text("memory")),
    max_score: Number(text("max_score")),
    // языки вне флажков (c, rust, java) не теряем
    languages: [
      ...task.languages.filter((l) => !SHOWN_LANGS.includes(l)),
      ...all("lang"),
    ],
    scoring: text("score") as TaskBody["scoring"],
    starred: f.has("starred"),
    rules: {
      ...task.rules,
      forbidden: forbidden.filter((r) => !lib(r)),
      forbidden_libs: forbidden.filter(lib).map((r) => r.slice(7)),
      required_method: text("method").trim() || null,
    },
  };
}

type Note = { busy?: boolean; ok?: string; error?: string };

export function TeacherTaskEdit() {
  const { id = "" } = useParams();
  const [version, setVersion] = useState(0);
  const data = useLoad(() => orError(getTeacherPractice(id)), [id, version]);
  const [n, setN] = useState(1);
  const [extraExamples, setExtraExamples] = useState(0);
  // черновик эталона: правка или сгенерированный, до «Сохранить задание»
  const [draft, setDraft] = useState<{ lang: string; source: string } | null>(
    null,
  );
  const [refNote, setRefNote] = useState<Note>({});
  const [note, setNote] = useState<Note>({});
  if (!data) return null;
  if ("error" in data) return <LoadError text={data.error} />;
  const catalog = data.rule_catalog;
  const count = data.tasks.length;
  const task = data.tasks[Math.min(n, data.tasks.length) - 1];

  function select(next: number) {
    setN(next);
    setExtraExamples(0);
    setDraft(null);
    setRefNote({});
    setNote({});
  }
  const reload = () => setVersion((v) => v + 1);

  async function add() {
    try {
      await addTask(id, { title: "Новая задача", max_score: 1 });
      select(count + 1);
      reload();
    } catch (e) {
      setNote({ error: errorText(e) });
    }
  }

  if (!task)
    return (
      <TeacherLayout practice={layoutPractice(data)} id={id}>
        <TaskStrip
          count={0}
          current={0}
          name=""
          onSelect={select}
          onAdd={add}
        />
        {note.error && <p className="bad-text">{note.error}</p>}
      </TeacherLayout>
    );

  const ref = draft ?? {
    lang: task.reference_lang ?? "python",
    source: task.reference_source ?? "",
  };
  const refChanged =
    ref.source.trim() !== "" &&
    (ref.source !== task.reference_source || ref.lang !== task.reference_lang);

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = taskBody(e.currentTarget, task);
    setNote({ busy: true });
    try {
      await saveTask(task.id, body);
      // эталон гоняет песочница — только если он изменился
      if (refChanged) await saveReference(task.id, ref.lang, ref.source);
      setNote({ ok: "Сохранено" });
      setDraft(null);
      setExtraExamples(0);
      reload();
    } catch (err) {
      setNote({ error: errorText(err) });
    }
  }

  async function generate() {
    setRefNote({ busy: true });
    try {
      const r = await generateReference(task.id, ref.lang);
      setDraft({ lang: r.lang, source: r.source });
      setRefNote({ ok: "Черновик проходит примеры, сохраните задание" });
    } catch (err) {
      setRefNote({ error: errorText(err) });
    }
  }

  async function remove() {
    if (!window.confirm(`Удалить задачу «${task.title}»?`)) return;
    try {
      await deleteTask(task.id);
      select(Math.max(1, n - 1));
      reload();
    } catch (err) {
      setNote({ error: errorText(err) });
    }
  }

  return (
    <TeacherLayout practice={layoutPractice(data)} id={id}>
      <TaskStrip
        count={data.tasks.length}
        current={n}
        name={task.title}
        onSelect={select}
        onAdd={add}
      />
      <form className="cols" key={`${task.id}-${version}`} onSubmit={save}>
        <section>
          <div className="card">
            <label className="field">
              <span>Название</span>
              <input type="text" name="title" defaultValue={task.title} />
            </label>
            <label className="field">
              <span>Условие</span>
              <textarea
                rows={5}
                name="statement"
                defaultValue={task.statement_md}
              />
            </label>
            <span style={{ fontWeight: 600 }}>Примеры</span>
            {[
              ...task.examples,
              ...Array.from({ length: extraExamples }, () => ({
                input: "",
                output: "",
              })),
            ].map((ex, i) => (
              <div
                className="io"
                style={i === 0 ? { marginTop: 4 } : undefined}
                key={i}
              >
                <textarea
                  className="code"
                  rows={2}
                  name="ex_in"
                  defaultValue={ex.input}
                />
                <textarea
                  className="code"
                  rows={2}
                  name="ex_out"
                  defaultValue={ex.output}
                />
              </div>
            ))}
            <button
              type="button"
              className="btn secondary"
              onClick={() => setExtraExamples(extraExamples + 1)}
            >
              + Добавить пример
            </button>
          </div>
          <div className="card">
            <div className="row" style={{ marginBottom: 8 }}>
              <h3 style={{ margin: 0 }}>Эталонное решение</h3>
              <span className="spacer"></span>
              <button
                type="button"
                className="btn secondary"
                disabled={refNote.busy}
                onClick={generate}
              >
                {refNote.busy ? "Генерируем…" : "Сгенерировать"}
              </button>
              <select
                style={{ width: 150 }}
                value={ref.lang}
                onChange={(e) => setDraft({ ...ref, lang: e.target.value })}
              >
                <option value="python">{LANG_LABEL.python}</option>
                <option value="cpp">{LANG_LABEL.cpp}</option>
              </select>
            </div>
            <textarea
              className="code"
              rows={9}
              value={ref.source}
              onChange={(e) => setDraft({ ...ref, source: e.target.value })}
            />
            {refNote.error && <p className="bad-text">{refNote.error}</p>}
            {refNote.ok && <p className="muted">{refNote.ok}</p>}
          </div>
        </section>
        <section>
          <div className="card">
            <h3>Параметры</h3>
            <div className="inline-fields">
              <label className="field">
                <span>Время, с</span>
                <input
                  type="number"
                  name="time"
                  step="any"
                  defaultValue={task.time_limit_ms / 1000}
                />
              </label>
              <label className="field">
                <span>Память, МБ</span>
                <input
                  type="number"
                  name="memory"
                  defaultValue={task.memory_mb}
                />
              </label>
              <label className="field">
                <span>Макс. балл</span>
                <input
                  type="number"
                  name="max_score"
                  step="any"
                  defaultValue={task.max_score}
                />
              </label>
            </div>
            <div className="field">
              <span style={{ fontWeight: 600 }}>Языки</span>
              <br />
              {SHOWN_LANGS.map((l) => (
                <label className="check" key={l}>
                  <input
                    type="checkbox"
                    name="lang"
                    value={l}
                    defaultChecked={task.languages.includes(l)}
                  />
                  {LANG_LABEL[l]}
                </label>
              ))}
            </div>
            <div className="field">
              <span style={{ fontWeight: 600 }}>Подсчёт балла</span>
              <br />
              <label className="check">
                <input
                  type="radio"
                  name="score"
                  value="proportional"
                  defaultChecked={task.scoring === "proportional"}
                />
                пропорционально тестам
              </label>
              <label className="check">
                <input
                  type="radio"
                  name="score"
                  value="all_or_nothing"
                  defaultChecked={task.scoring === "all_or_nothing"}
                />
                всё или ничего
              </label>
            </div>
            <label className="check">
              <input
                type="checkbox"
                name="starred"
                defaultChecked={task.starred}
              />
              Задача со звёздочкой ★
            </label>
          </div>
          <div className="card">
            <h3>Правила</h3>
            <div className="field-head" style={{ marginTop: 4 }}>
              Запрещено
            </div>
            <RuleChips
              initial={[
                ...task.rules.forbidden,
                ...task.rules.forbidden_libs.map((l) => `import:${l}`),
              ]}
              catalog={catalog}
            />
            <div className="field-head">Требуемый метод</div>
            <input
              type="text"
              name="method"
              defaultValue={task.rules.required_method ?? ""}
            />
            <div className="field-head">
              Уже пройдено <span className="muted">· общее для практики</span>
              <span className="spacer"></span>
              <a href="#">Изменить список</a>
            </div>
            <div className="row" style={{ gap: 6 }}>
              {(task.rules.passed_topics ?? []).map((t) => (
                <span className="tag" key={t}>
                  {catalog[t] ?? t}
                </span>
              ))}
            </div>
            <label className="check" style={{ marginTop: 12 }}>
              <input type="checkbox" />
              Своё для этой задачи
            </label>
          </div>
          <div className="row">
            <button className="btn lg" disabled={note.busy}>
              Сохранить задание
            </button>
            <Link to={`/teacher/practice/${id}/tests`}>Дальше: тесты →</Link>
            <span className="spacer"></span>
            <a
              href="#"
              className="bad-text"
              onClick={(e) => {
                e.preventDefault();
                remove();
              }}
            >
              Удалить задачу
            </a>
          </div>
          {note.error && <p className="bad-text">{note.error}</p>}
          {note.ok && <p className="ok-text">{note.ok}</p>}
        </section>
      </form>
    </TeacherLayout>
  );
}
