import { useState, type KeyboardEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { getTaskEdit } from "../data";
import { useLoad } from "../useLoad";
import { TaskStrip, TeacherLayout } from "./TeacherLayout";

/** Чипы запрещённых конструкций: ✕ убирает, Enter в поле добавляет. */
export function RuleChips({
  initial,
  catalog,
}: {
  initial: string[];
  catalog: string[];
}) {
  const [rules, setRules] = useState(initial);
  const [draft, setDraft] = useState("");

  function add(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const value = draft.trim();
    if (value && !rules.includes(value)) setRules([...rules, value]);
    setDraft("");
  }

  return (
    <>
      <div className="tags">
        {rules.map((r) => (
          <span className="tag bad" key={r}>
            <code style={{ color: "inherit" }}>{r}</code>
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
        {catalog.map((c) => (
          <option value={c} key={c} />
        ))}
      </datalist>
    </>
  );
}

export function TeacherTaskEdit() {
  const { id = "" } = useParams();
  const data = useLoad(() => getTaskEdit(id), [id]);
  const [n, setN] = useState(4);
  if (!data) return null;
  const task = data.tasks.find((t) => t.n === n)!;

  return (
    <TeacherLayout practice={data.practice} id={id}>
      <TaskStrip
        count={data.tasks.length}
        current={n}
        name={task.title}
        onSelect={setN}
        canAdd
      />
      <div className="cols" key={n}>
        <section>
          <div className="card">
            <label className="field">
              <span>Название</span>
              <input type="text" defaultValue={task.title} />
            </label>
            <label className="field">
              <span>Условие</span>
              <textarea
                rows={5}
                defaultValue={`${task.statement}\n\n${task.inputFormat}`}
              />
            </label>
            <span style={{ fontWeight: 600 }}>Примеры</span>
            {task.examples.map((ex, i) => (
              <div
                className="io"
                style={i === 0 ? { marginTop: 4 } : undefined}
                key={i}
              >
                <textarea className="code" rows={2} defaultValue={ex.input} />
                <textarea className="code" rows={2} defaultValue={ex.output} />
              </div>
            ))}
            <button className="btn secondary">+ Добавить пример</button>
          </div>
          <div className="card">
            <div className="row" style={{ marginBottom: 8 }}>
              <h3 style={{ margin: 0 }}>Эталонное решение</h3>
              <span className="spacer"></span>
              <select style={{ width: 150 }}>
                <option>Python 3</option>
                <option>C++ 17</option>
              </select>
            </div>
            <textarea
              className="code"
              rows={9}
              defaultValue={task.n === 4 ? data.referenceCode : ""}
            />
          </div>
        </section>
        <section>
          <div className="card">
            <h3>Параметры</h3>
            <div className="inline-fields">
              <label className="field">
                <span>Время, с</span>
                <input type="number" defaultValue={task.timeLimit} />
              </label>
              <label className="field">
                <span>Память, МБ</span>
                <input type="number" defaultValue={task.memoryLimit} />
              </label>
              <label className="field">
                <span>Макс. балл</span>
                <input type="number" defaultValue={task.maxScore} />
              </label>
            </div>
            <div className="field">
              <span style={{ fontWeight: 600 }}>Языки</span>
              <br />
              <label className="check">
                <input type="checkbox" defaultChecked />
                C++ 17
              </label>
              <label className="check">
                <input type="checkbox" defaultChecked />
                Python 3
              </label>
              <label className="check">
                <input type="checkbox" />
                Go
              </label>
            </div>
            <div className="field">
              <span style={{ fontWeight: 600 }}>Подсчёт балла</span>
              <br />
              <label className="check">
                <input type="radio" name="score" defaultChecked />
                пропорционально тестам
              </label>
              <label className="check">
                <input type="radio" name="score" />
                всё или ничего
              </label>
            </div>
            <label className="check">
              <input type="checkbox" defaultChecked={task.star} />
              Задача со звёздочкой ★
            </label>
          </div>
          <div className="card">
            <h3>Правила</h3>
            <div className="field-head" style={{ marginTop: 4 }}>
              Запрещено
            </div>
            <RuleChips initial={task.forbidden} catalog={data.ruleCatalog} />
            <div className="field-head">Требуемый метод</div>
            <input type="text" defaultValue={task.method} />
            <div className="field-head">
              Уже пройдено <span className="muted">· общее для практики</span>
              <span className="spacer"></span>
              <a href="#">Изменить список</a>
            </div>
            <div className="row" style={{ gap: 6 }}>
              {data.passedTopics.map((t) => (
                <span className="tag" key={t}>
                  {t}
                </span>
              ))}
            </div>
            <label className="check" style={{ marginTop: 12 }}>
              <input type="checkbox" />
              Своё для этой задачи
            </label>
          </div>
          <div className="row">
            <button className="btn lg">Сохранить задание</button>
            <Link to={`/teacher/practice/${id}/tests`}>Дальше: тесты →</Link>
          </div>
        </section>
      </div>
    </TeacherLayout>
  );
}
