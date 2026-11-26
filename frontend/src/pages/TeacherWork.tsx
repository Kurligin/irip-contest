import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { getWork } from "../data";
import type { Ref } from "../demo/types";
import { useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";

const LineRef = ({ to }: { to: Ref }) => (
  <a href={`#L${to.line}`}>{to.label}</a>
);

/** адрес работы студента по задаче; flagged — открыто из отчёта с фильтром «только с флагами» */
export const workPath = (
  id: string,
  uid: number,
  n: number,
  flagged: boolean,
) =>
  `/teacher/practice/${id}/student/${uid}/task/${n}${flagged ? "?flagged=1" : ""}`;

/** старый адрес work/:sid */
export function WorkRedirect() {
  const { id = "", sid = "" } = useParams();
  return <Navigate to={workPath(id, Number(sid), 1, false)} replace />;
}

export function TeacherWork() {
  const { id = "", uid = "", n = "" } = useParams();
  const flagged = useSearchParams()[0].get("flagged") === "1";
  const data = useLoad(
    () => getWork(id, Number(uid), Number(n), flagged),
    [id, uid, n, flagged],
  );
  if (!data) return null;
  const { practice, tasks, work, student, task, prev, next, nextFlagged } =
    data;
  const report = `/teacher/practice/${id}/report${flagged ? "?flagged=1" : ""}`;
  const to = (uid: number, n: number) => workPath(id, uid, n, flagged);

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
      <div className="row work-nav">
        <nav className="tabs">
          {tasks.map((t) => {
            const score = student.scores[t.n - 1];
            const label = (
              <>
                {t.n}. {t.short} <b>{score ?? "—"}</b>
                {student.flags[t.n - 1].map((f, j) => (
                  <span className={`dot ${f.kind}`} title={f.title} key={j} />
                ))}
              </>
            );
            return score === null ? (
              <span className="off" data-testid="task-tab" key={t.n}>
                {label}
              </span>
            ) : (
              <Link
                to={to(student.id, t.n)}
                className={t.n === task.n ? "active" : undefined}
                aria-current={t.n === task.n ? "page" : undefined}
                data-testid="task-tab"
                key={t.n}
              >
                {label}
              </Link>
            );
          })}
        </nav>
        <span className="spacer" />
        {prev && <Link to={to(prev.id, task.n)}>◄ Предыдущий студент</Link>}
        {next && <Link to={to(next.id, task.n)}>Следующий студент ►</Link>}
      </div>
      <h2>
        {student.name} · Задача {task.n}. {task.title}
      </h2>
      {work ? (
        <div
          className="cols"
          style={{ gridTemplateColumns: "1.3fr 1fr" }}
          key={`${student.id}-${task.n}`}
        >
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
                {nextFlagged && (
                  <Link to={to(nextFlagged.uid, nextFlagged.n)}>
                    Следующая с флагом: {nextFlagged.label} →
                  </Link>
                )}
              </div>
            </div>
          </section>
          <section>
            <div className="card">
              <h3>
                Тесты{" "}
                <span
                  className={`chip ${work.tests.every((t) => t.ok) ? "ok" : "bad"}`}
                >
                  {work.tests.filter((t) => t.ok).length} / {work.tests.length}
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
                          {t.ok ? (
                            <span className="ok-text">✓</span>
                          ) : (
                            <span className="bad-text">✗</span>
                          )}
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
                Правила{" "}
                {work.rules.length ? (
                  <span className="chip bad">нарушено</span>
                ) : (
                  <span className="chip ok">соблюдены</span>
                )}
              </h3>
              <ul className="plain">
                {work.rules.map((r, i) => (
                  <li key={i}>
                    {r.before}
                    <code>{r.code}</code>
                    {r.after}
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
            <div className="card">
              <h3>Похожесть</h3>
              {!work.similar.length && (
                <span className="muted">Нет совпадений</span>
              )}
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
                <span
                  className={`chip ${work.ai.level === "сильное" ? "bad" : work.ai.level ? "warn" : "ok"}`}
                >
                  {work.ai.level ?? "нет"}
                </span>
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
      ) : (
        <p className="muted">Не сдано</p>
      )}
    </TeacherLayout>
  );
}
