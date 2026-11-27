import { Fragment, useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { getReport } from "../data";
import type { Student } from "../demo/types";
import { useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";
import { workPath } from "./TeacherWork";

const flagged = (s: Student) => s.flags.some((f) => f.length > 0);
const sum = (s: Student) => s.scores.reduce<number>((a, b) => a + (b ?? 0), 0);

type EditProps = {
  student: Student;
  max: number;
  colSpan: number;
  onSave: (total: number, comment: string, locked: boolean) => void;
  onCancel: () => void;
};

function EditRow({ student, max, colSpan, onSave, onCancel }: EditProps) {
  const [total, setTotal] = useState(String(student.total ?? sum(student)));
  const [comment, setComment] = useState(student.comment);
  const [locked, setLocked] = useState(student.locked);
  return (
    <tr className="edit-row">
      <td colSpan={colSpan}>
        <div className="edit-box">
          <label>
            Итог{" "}
            <input
              type="number"
              min={0}
              max={max}
              value={total}
              onChange={(e) => setTotal(e.target.value)}
            />{" "}
            <span className="muted">/ {max}</span>
          </label>
          <label className="grow">
            Комментарий студенту
            <textarea
              rows={3}
              autoFocus
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          </label>
          <div className="edit-actions">
            <label className="check">
              <input
                type="checkbox"
                checked={locked}
                onChange={(e) => setLocked(e.target.checked)}
              />{" "}
              Выставлено очно
            </label>
            <button
              className="btn"
              onClick={() =>
                onSave(
                  Math.min(max, Math.max(0, Number(total) || 0)),
                  comment,
                  locked,
                )
              }
            >
              Сохранить
            </button>
            <button className="btn secondary" onClick={onCancel}>
              Отмена
            </button>
          </div>
        </div>
      </td>
    </tr>
  );
}

export function TeacherReport() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const data = useLoad(() => getReport(id), [id]);
  const [edits, setEdits] = useState<Record<number, Partial<Student>>>({});
  const [query] = useSearchParams();
  const [onlyFlags, setOnlyFlags] = useState(query.get("flagged") === "1");
  const [editing, setEditing] = useState<number | null>(null);
  if (!data) return null;

  const { practice, tasks } = data;
  const students = data.students.map((s) => ({ ...s, ...edits[s.id] }));
  const max = tasks.reduce((a, t) => a + t.maxScore, 0);
  const works = students.reduce(
    (a, s) => a + s.scores.filter((x) => x !== null).length,
    0,
  );
  const flags = students.filter(flagged).length;
  const locked = students.filter((s) => s.locked).length;
  const workUrl = (s: Student, n: number) => workPath(id, s.id, n, onlyFlags);
  const shown = onlyFlags ? students.filter(flagged) : students;
  const cols = tasks.length + 3;

  return (
    <TeacherLayout practice={practice} id={id}>
      <div className="row" style={{ marginBottom: 10 }}>
        <select style={{ width: 170 }} aria-label="Группа">
          <option>ИКБО-01-26</option>
          <option>ИКБО-02-26</option>
          <option>ИКБО-03-26</option>
        </select>
        <span style={{ fontSize: 17 }}>
          <b>{students.length} студентов</b> · {works} работ ·{" "}
          <b style={{ color: "var(--danger)" }}>{flags} с флагами</b>
        </span>
        <span className="spacer"></span>
        <span className="chip ok">
          Отправлено: {students.length - locked}, пропущено очных: {locked}
        </span>
        <button className="btn lg">Выставить в журнал</button>
      </div>
      <div className="row small muted" style={{ marginBottom: 10, gap: 18 }}>
        <label className="check" style={{ fontSize: 15, color: "var(--fg)" }}>
          <input
            type="checkbox"
            checked={onlyFlags}
            onChange={(e) => setOnlyFlags(e.target.checked)}
          />
          только с флагами
        </label>
        <span className="spacer"></span>
        <span>
          <span className="dot bad"></span> нарушено правило, сильное подозрение
          на использование ИИ
        </span>
        <span>
          <span className="dot warn"></span> похожесть, слабое подозрение
        </span>
        <span>
          <span className="dot late"></span> после дедлайна
        </span>
        <span>🔒 выставлено очно</span>
      </div>
      <div className="card" style={{ padding: "6px 12px" }}>
        <table className="table matrix" id="report">
          <tbody>
            <tr>
              <th>Студент</th>
              {tasks.map((t) => (
                <th className="c" key={t.n}>
                  {t.n}. {t.short}
                </th>
              ))}
              <th>Итог</th>
              <th>
                Комментарий{" "}
                <span className="muted" style={{ fontWeight: 400 }}>
                  — нажмите, чтобы изменить
                </span>
              </th>
            </tr>
            {shown.map((s) => {
              const open = () => setEditing(s.id);
              return (
                <Fragment key={s.id}>
                  <tr
                    className={s.locked ? "locked" : undefined}
                    data-testid="student-row"
                  >
                    <td className="nowrap">{s.name}</td>
                    {s.scores.map((score, i) =>
                      score === null ? (
                        <td className="cell muted" key={i}>
                          —
                        </td>
                      ) : (
                        <td
                          className="cell"
                          key={i}
                          title={
                            s.flags[i].map((f) => f.title).join("; ") ||
                            "Открыть работу"
                          }
                          onClick={() => navigate(workUrl(s, i + 1))}
                        >
                          <Link to={workUrl(s, i + 1)}>{score}</Link>
                          {s.flags[i].map((f, j) => (
                            <span
                              className={`dot ${f.kind}`}
                              title={f.title}
                              key={j}
                            ></span>
                          ))}
                        </td>
                      ),
                    )}
                    <td
                      className="num nowrap editable"
                      title="Изменить балл и комментарий"
                      onClick={open}
                      data-testid="total"
                    >
                      <b>{s.total ?? sum(s)}</b>{" "}
                      <span className="muted">/ {max}</span>
                      {s.locked && " 🔒"}
                      {s.total !== undefined && (
                        <>
                          {" "}
                          <span className="edited" title="Изменено вручную">
                            ✎
                          </span>
                        </>
                      )}
                    </td>
                    <td
                      className="ellipsis editable"
                      title={s.comment}
                      onClick={open}
                    >
                      {s.comment}
                    </td>
                  </tr>
                  {onlyFlags && (
                    // причины флагов текстом, а не только во всплывающей подсказке
                    <tr className="flags-row">
                      <td></td>
                      <td colSpan={cols - 1} className="small">
                        {s.flags.flatMap((fs, i) =>
                          fs.map((f, j) => (
                            <span className="flag-text" key={`${i}-${j}`}>
                              <span className={`dot ${f.kind}`}></span>
                              {`${tasks[i].n}. ${tasks[i].short}: ${f.title}`}
                            </span>
                          )),
                        )}
                      </td>
                    </tr>
                  )}
                  {editing === s.id && (
                    <EditRow
                      student={s}
                      max={max}
                      colSpan={cols}
                      onCancel={() => setEditing(null)}
                      onSave={(total, comment, isLocked) => {
                        setEdits({
                          ...edits,
                          [s.id]: { total, comment, locked: isLocked },
                        });
                        setEditing(null);
                      }}
                    />
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </TeacherLayout>
  );
}
