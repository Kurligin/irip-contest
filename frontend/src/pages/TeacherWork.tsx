import { useState, type ReactNode } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { errorText } from "../api/http";
import {
  getRunFull,
  getWork,
  locateSubmission,
  parseScore,
  saveGrade,
  type ReportStudent,
} from "../api/report";
import type { Ref, Work } from "../demo/types";
import { LoadFailed } from "../LoadFailed";
import { LoadFailure, useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";

const LineRef = ({ to }: { to: Ref }) => (
  <a href={`#L${to.line}`}>{to.label}</a>
);

/** адрес работы студента по задаче; flagged — открыто из отчёта с фильтром «только с флагами» */
export function workPath(
  id: string,
  uid: number,
  n: number,
  flagged: boolean,
  group?: number,
) {
  const query = new URLSearchParams();
  if (flagged) query.set("flagged", "1");
  if (group) query.set("group", String(group));
  const tail = query.size ? `?${query}` : "";
  return `/teacher/practice/${id}/student/${uid}/task/${n}${tail}`;
}

/** адрес work/:sid — по id отправки */
export function WorkRedirect() {
  const { id = "", sid = "" } = useParams();
  const at = useLoad(() => locateSubmission(id, sid), [id, sid]);
  if (at === null) return null;
  if (at instanceof LoadFailure) return <LoadFailed failure={at} />;
  return <Navigate to={workPath(id, at.uid, at.n, false)} replace />;
}

type GradeProps = {
  id: string;
  student: ReportStudent;
  taskId: number;
  taskScore: number;
  maxScore: number;
  testScore: number;
  children?: ReactNode;
};

/** ручной балл задачи хранит сервер и сам пересчитывает итог; комментарий — на всю практику */
function GradeForm({
  id,
  student,
  taskId,
  taskScore,
  maxScore,
  testScore,
  children,
}: GradeProps) {
  const [score, setScore] = useState(String(taskScore));
  const [comment, setComment] = useState(student.comment);
  const [locked, setLocked] = useState(student.locked);
  const [status, setStatus] = useState("");
  const save = () => {
    // пустое поле — снять ручной балл, вернуть балл по тестам
    const value = parseScore(score, maxScore);
    if (typeof value === "string") return setStatus(value);
    // выставленное очно не перезаписываем баллом отсюда
    const body = { final_comment: comment, locked_in_person: locked };
    setStatus("");
    saveGrade(
      student.id,
      id,
      locked ? body : { ...body, task_scores: { [taskId]: value } },
    )
      .then(() => setStatus("Сохранено"))
      .catch((e) => setStatus(errorText(e)));
  };
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <input
          type="text"
          inputMode="decimal"
          aria-label="Балл задачи"
          value={score}
          disabled={locked}
          onChange={(e) => setScore(e.target.value)}
          style={{ width: 90 }}
        />
        <span className="muted">
          из {maxScore} · по тестам: {testScore}
        </span>
      </div>
      <label className="field">
        <span>Комментарий к практике</span>
        <textarea
          rows={3}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={locked}
          onChange={(e) => setLocked(e.target.checked)}
        />
        🔒 Выставлено очно
      </label>
      <div className="row" style={{ marginTop: 14 }}>
        <button className="btn lg" onClick={save}>
          Сохранить
        </button>
        {status && <span className="small">{status}</span>}
        {children}
      </div>
    </>
  );
}

type WorkTest = Work["tests"][number];

/** Строка «Все тесты»: вердикт, по клику — ввод, ответ и вывод работы. Экран
 * преподавателя: скрытые тесты видны только ему. */
function TestRow({ test: t, sid }: { test: WorkTest; sid?: number }) {
  const [open, setOpen] = useState(false);
  const [full, setFull] = useState<Pick<
    WorkTest,
    "input" | "expected" | "output"
  > | null>(null);
  const shown = full ?? t;
  const more =
    t.truncated && !full && sid !== undefined && t.testId !== undefined;
  return (
    <>
      <tr>
        <td>
          {t.input === undefined ? (
            t.name
          ) : (
            <button
              type="button"
              className="link"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              {t.name}
            </button>
          )}
        </td>
        <td>
          {t.ok ? (
            <span className="ok-text">✓</span>
          ) : (
            <span className="bad-text">{t.verdict || "✗"}</span>
          )}
        </td>
        <td className="num">{t.time}</td>
        <td className="num">{t.memory}</td>
      </tr>
      {open && (
        <tr className="test-detail">
          <td colSpan={4}>
            <div className="small muted">Ввод</div>
            <pre>{shown.input}</pre>
            <div className="small muted">Ответ</div>
            <pre>{shown.expected}</pre>
            {shown.output != null && (
              <>
                <div className="small muted">Вывод</div>
                <pre>{shown.output}</pre>
              </>
            )}
            {more && (
              <a
                href="#"
                className="small"
                onClick={(e) => {
                  e.preventDefault();
                  getRunFull(sid!, t.testId!).then(setFull, () => undefined);
                }}
              >
                Показать полностью
              </a>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

export function TeacherWork() {
  const { id = "", uid = "", n = "" } = useParams();
  const [query] = useSearchParams();
  const flagged = query.get("flagged") === "1";
  const groupId = Number(query.get("group")) || undefined;
  const only = Number(query.get("sid")) || undefined;
  const data = useLoad(
    () => getWork(id, Number(uid), Number(n), flagged, groupId, only),
    [id, uid, n, flagged, groupId, only],
  );
  if (data === null) return null;
  if (data instanceof LoadFailure) return <LoadFailed failure={data} />;
  if (data === undefined) return <p className="muted">Работа не найдена</p>;
  const { practice, tasks, work, student, task, prev, next, nextFlagged } =
    data;
  const to = (uid: number, n: number) =>
    workPath(id, uid, n, flagged, data.group);
  const back = new URLSearchParams({ group: String(data.group) });
  if (flagged) back.set("flagged", "1");
  const report = `/teacher/practice/${id}/report?${back}`;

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
                {t.n}. {t.short}{" "}
                <b>
                  {student.submissions[t.n - 1] === null ? "—" : (score ?? "…")}
                </b>
                {student.flags[t.n - 1].map((f, j) => (
                  <span className={`dot ${f.kind}`} title={f.title} key={j} />
                ))}
              </>
            );
            return student.submissions[t.n - 1] === null ? (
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
              <GradeForm
                id={id}
                student={student}
                taskId={data.taskId}
                taskScore={work.score}
                maxScore={task.maxScore}
                testScore={work.testScore}
              >
                {nextFlagged && (
                  <Link to={to(nextFlagged.uid, nextFlagged.n)}>
                    Следующая с флагом: {nextFlagged.label} →
                  </Link>
                )}
              </GradeForm>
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
              {/* песочница Jobe время и память не сообщает — пустые строки не показываем */}
              {work.maxTime !== "—" && (
                <div className="fact">
                  <span className="muted">Макс. время</span>
                  <span className="num">{work.maxTime}</span>
                </div>
              )}
              {work.maxMemory !== "—" && (
                <div className="fact">
                  <span className="muted">Макс. память</span>
                  <span className="num">{work.maxMemory}</span>
                </div>
              )}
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
                    {work.tests.map((t, i) => (
                      <TestRow test={t} sid={work.sid} key={`${i}-${t.name}`} />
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
              <h3>
                Похожесть
                {work.sentFirst && (
                  <span className="chip info">сдал первым</span>
                )}
              </h3>
              {!work.similar.length && (
                <span className="muted">Нет совпадений</span>
              )}
              {work.similar.map((s) => (
                <div className="fact" key={s.sid ?? s.name}>
                  <span>
                    {s.sid ? (
                      <Link
                        to={
                          // та самая отправка и сразу её группа: без перебора отчётов
                          s.uid && s.groupId
                            ? `${workPath(id, s.uid, task.n, false, s.groupId)}&sid=${s.sid}`
                            : `/teacher/practice/${id}/work/${s.sid}`
                        }
                      >
                        {s.name}
                      </Link>
                    ) : (
                      <a href="#">{s.name}</a>
                    )}
                    {s.group && <span className="muted"> · {s.group}</span>}
                    {s.sent && <span className="muted"> · {s.sent}</span>}
                    {s.first && <span className="chip info">сдал первым</span>}
                  </span>
                  <span className="num">{s.percent}%</span>
                </div>
              ))}
            </div>
            {work.style && (
              <div className="card">
                <h3>
                  Почерк{" "}
                  {work.style.state === "changed" && (
                    <span className="chip warn">отличается</span>
                  )}
                </h3>
                {work.style.state === "few" && (
                  <span className="muted">
                    Мало прошлых работ для сравнения
                  </span>
                )}
                {work.style.state === "usual" && (
                  <span className="muted">Как в прошлых работах</span>
                )}
                <ul className="plain">
                  {work.style.reasons.map((r) => (
                    <li key={r.title}>
                      {r.title}: обычно {r.usual}, здесь {r.now}
                    </li>
                  ))}
                </ul>
              </div>
            )}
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
