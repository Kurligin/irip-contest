import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getPractice, getTests } from "../data";
import { useLoad } from "../useLoad";
import { TaskStrip, TeacherLayout } from "./TeacherLayout";

export function TeacherTests() {
  const { id = "" } = useParams();
  const data = useLoad(
    async () => ({ ...(await getPractice(id)), ...(await getTests(id)) }),
    [id],
  );
  const [n, setN] = useState(4);
  if (!data) return null;
  const { tests, meta } = data;
  const task = data.tasks.find((t) => t.n === n)!;
  const ready = tests.filter((t) => t.problem === null).length;
  const groups = [...new Set(tests.map((t) => t.group))];

  return (
    <TeacherLayout practice={data.practice} id={id}>
      <TaskStrip
        count={data.tasks.length}
        current={n}
        name={task.title}
        onSelect={setN}
      />
      <div className="card step">
        <span className="n done">1</span>
        <div className="row">
          <div>
            <h3 style={{ margin: 0 }}>Эталонное решение</h3>
            <span className="muted">{meta.reference}</span>
          </div>
          <span className="spacer"></span>
          <Link className="btn secondary" to={`/teacher/practice/${id}/task`}>
            Открыть
          </Link>
          <button className="btn secondary">Сгенерировать</button>
        </div>
      </div>
      <div className="card step">
        <span className="n done">2</span>
        <div className="row">
          <div>
            <h3 style={{ margin: 0 }}>Тесты</h3>
            <span className="muted">{meta.generated}</span>
          </div>
          <span className="spacer"></span>
          <button className="btn lg">⟳ Сгенерировать тесты</button>
          <button className="btn secondary">+ Свой тест</button>
        </div>
      </div>
      <div className="card step">
        <span className="n">3</span>
        <div>
          <div className="row">
            <h3 style={{ margin: 0 }}>Проверьте тесты</h3>
            <span className="spacer"></span>
            <span className="ok-text">{ready} готовы</span>
            {ready < tests.length && (
              <span className="bad-text">
                {tests.length - ready} с проблемой
              </span>
            )}
          </div>
          {groups.map((g) => {
            const inGroup = tests.filter((t) => t.group === g);
            return (
              <div key={g}>
                <div className="group-head">
                  {g}{" "}
                  <span className="muted" style={{ fontWeight: 400 }}>
                    {inGroup.length}
                  </span>
                </div>
                {inGroup.map((t) => (
                  <details className="test" open={t.n === 1} key={t.n}>
                    <summary>
                      <span className="n muted">{t.n}</span>
                      <span>{t.name}</span>
                      <span className="mono muted">{t.preview}</span>
                      {t.problem ? (
                        <span className="bad-text">✕ {t.problem}</span>
                      ) : (
                        <span className="ok-text">
                          ✓ Ответ получен эталоном
                        </span>
                      )}
                      <a href="#" onClick={(e) => e.stopPropagation()}>
                        Изменить
                      </a>
                    </summary>
                    <div className="io">
                      <div>
                        Ввод<pre>{t.input}</pre>
                      </div>
                      <div>
                        Ожидаемый вывод
                        <pre>
                          {t.problem ? (
                            <span className="muted">—</span>
                          ) : (
                            t.output || <span className="muted">(пусто)</span>
                          )}
                        </pre>
                      </div>
                    </div>
                  </details>
                ))}
              </div>
            );
          })}
        </div>
      </div>
      <div className="row">
        <button className="btn lg">Сохранить тесты</button>
        <Link to={`/teacher/practice/${id}/groups`}>
          Дальше: группы и прогон →
        </Link>
      </div>
    </TeacherLayout>
  );
}
