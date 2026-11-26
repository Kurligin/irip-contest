import { Link, useParams } from "react-router-dom";
import { getWork } from "../data";
import type { Ref } from "../demo/types";
import { useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";

const LineRef = ({ to }: { to: Ref }) => (
  <a href={`#L${to.line}`}>{to.label}</a>
);

export function TeacherWork() {
  const { id = "", sid = "" } = useParams();
  const data = useLoad(() => getWork(id, sid), [id, sid]);
  if (!data) return null;
  const { practice, work, student, task } = data;
  const report = `/teacher/practice/${id}/report`;

  return (
    <TeacherLayout
      practice={practice}
      id={id}
      active="report"
      tail={[{ label: "Работа" }]}
    >
      <Link className="back" to={report}>
        ← К отчёту по группе {practice.group}
      </Link>
      <h2>
        {student.name} · Задача {task.n}. {task.title}
      </h2>
      <div className="cols" style={{ gridTemplateColumns: "1.3fr 1fr" }}>
        <section>
          <div className="editor">
            <div className="editor-head">
              <span>{work.header}</span>
              <span>{work.language}</span>
            </div>
            <div className="code-view">
              {work.code.map((line, i) => (
                <div
                  className={`ln ${line.hl ? `hl-${line.hl}` : ""}`}
                  id={`L${i + 1}`}
                  data-n={i + 1}
                  key={i}
                >
                  <span>{line.text || " "}</span>
                  {line.note && <span className="note">{line.note}</span>}
                </div>
              ))}
            </div>
          </div>
          <div className="card">
            <h3>Оценка</h3>
            <div className="row" style={{ marginBottom: 12 }}>
              <input
                type="number"
                defaultValue={work.score}
                style={{ width: 90 }}
              />
              <span className="muted">
                из {task.maxScore} · по тестам: {work.testScore}
              </span>
            </div>
            <label className="field">
              <span>Комментарий студенту</span>
              <textarea rows={3} defaultValue={work.comment} />
            </label>
            <label className="check">
              <input type="checkbox" defaultChecked={student.locked} />
              🔒 Выставлено очно
            </label>
            <div className="row" style={{ marginTop: 14 }}>
              <button className="btn lg">Сохранить</button>
              <Link to={report}>Следующая с флагом: {work.nextFlagged} →</Link>
            </div>
          </div>
        </section>
        <section>
          <div className="card">
            <h3>
              Тесты{" "}
              <span className="chip ok">
                {work.tests.length} / {work.tests.length}
              </span>
            </h3>
            <div className="fact">
              <span className="muted">Макс. время</span>
              <span className="num">{work.maxTime}</span>
            </div>
            <div className="fact">
              <span className="muted">Макс. память</span>
              <span className="num">{work.maxMemory}</span>
            </div>
            <details style={{ marginTop: 6 }}>
              <summary
                className="small"
                style={{ cursor: "pointer", color: "var(--primary)" }}
              >
                Все тесты
              </summary>
              <table className="table small" style={{ marginTop: 6 }}>
                <tbody>
                  <tr>
                    <th>Тест</th>
                    <th></th>
                    <th>Время</th>
                    <th>Память</th>
                  </tr>
                  {work.tests.map((t) => (
                    <tr key={t.name}>
                      <td>{t.name}</td>
                      <td>
                        <span className="ok-text">✓</span>
                      </td>
                      <td className="num">{t.time}</td>
                      <td className="num">{t.memory}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </div>
          <div className="card">
            <h3>
              Правила <span className="chip bad">нарушено</span>
            </h3>
            <ul className="plain">
              {work.rules.map((r, i) => (
                <li key={i}>
                  {r.before}
                  <code>{r.code}</code>
                  {r.after} · <LineRef to={r.ref} />
                </li>
              ))}
            </ul>
          </div>
          <div className="card">
            <h3>Похожесть</h3>
            {work.similar.map((s) => (
              <div className="fact" key={s.name}>
                <a href="#">{s.name}</a>
                <span className="num">{s.percent}%</span>
              </div>
            ))}
          </div>
          <div className="card">
            <h3>
              Подозрение на использование ИИ{" "}
              <span className="chip bad">{work.ai.level}</span>
            </h3>
            <ul className="plain">
              {work.ai.reasons.map((r, i) => (
                <li key={i}>
                  {r.text}
                  {r.ref && (
                    <>
                      {" "}
                      · <LineRef to={r.ref} />
                    </>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </TeacherLayout>
  );
}
