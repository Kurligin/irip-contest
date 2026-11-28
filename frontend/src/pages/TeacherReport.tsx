import { Fragment, useEffect, useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import {
  currentTotal,
  errorText,
  getReport,
  hasFlags,
  lastRun,
  parseScore,
  publish,
  saveGrade,
  type PublishApi,
  type ReportStudent,
  type RunApi,
} from "../api/report";
import { useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";
import { workPath } from "./TeacherWork";

const RUN: Record<RunApi["status"], [string, string]> = {
  queued: ["chip warn", "В очереди"],
  running: ["chip warn", "Идёт проверка"],
  done: ["chip ok", "Проверено"],
  failed: ["chip bad", "Прогон не удался"],
};

type EditProps = {
  student: ReportStudent;
  id: string;
  max: number;
  colSpan: number;
  onSaved: (edit: Partial<ReportStudent>) => void;
  onCancel: () => void;
};

function EditRow({ student, id, max, colSpan, onSaved, onCancel }: EditProps) {
  const [total, setTotal] = useState(String(currentTotal(student)));
  const [comment, setComment] = useState(student.comment);
  const [locked, setLocked] = useState(student.locked);
  const [error, setError] = useState("");
  const save = () => {
    // пустое поле — итог снова считается по задачам
    const score = parseScore(total, max);
    if (typeof score === "string") return setError(score);
    // выставленное очно не перезаписываем баллом отсюда
    const body = { final_comment: comment, locked_in_person: locked };
    saveGrade(student.id, id, locked ? body : { ...body, final_score: score })
      .then((g) =>
        onSaved({
          total: g.final_score ?? undefined,
          comment: g.final_comment ?? "",
          locked: g.locked_in_person,
        }),
      )
      .catch((e) => setError(errorText(e)));
  };
  return (
    <tr className="edit-row">
      <td colSpan={colSpan}>
        <div className="edit-box">
          <label>
            Итог{" "}
            <input
              type="text"
              inputMode="decimal"
              aria-label="Итог"
              value={total}
              disabled={locked}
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
            <button className="btn" onClick={save}>
              Сохранить
            </button>
            <button className="btn secondary" onClick={onCancel}>
              Отмена
            </button>
            {error && <span className="bad-text">{error}</span>}
          </div>
        </div>
      </td>
    </tr>
  );
}

export function TeacherReport() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [query, setQuery] = useSearchParams();
  const groupId = Number(query.get("group")) || undefined;
  const [reload, setReload] = useState(0);
  const data = useLoad(
    () => getReport(id, groupId).catch(errorText),
    [id, groupId, reload],
  );
  const [edits, setEdits] = useState<Record<number, Partial<ReportStudent>>>(
    {},
  );
  const [onlyFlags, setOnlyFlags] = useState(query.get("flagged") === "1");
  const [editing, setEditing] = useState<number | null>(null);
  const [run, setRun] = useState<RunApi | null>(null);
  const [sent, setSent] = useState<PublishApi | null>(null);
  const [error, setError] = useState("");
  const [publishing, setPublishing] = useState(false);
  const gid = typeof data === "object" ? data?.group?.group_id : undefined;

  useEffect(() => {
    setRun(null);
    if (gid) lastRun(id, gid).then(setRun, () => undefined);
  }, [id, gid]);

  const busy = run?.status === "queued" || run?.status === "running";
  useEffect(() => {
    if (!busy || !gid) return;
    // shortcut: опрос раз в 5 с, пока прогон идёт; потом — свежий отчёт
    const timer = setTimeout(
      () =>
        lastRun(id, gid).then(
          (r) => {
            setRun(r);
            if (r?.status === "done") setReload((n) => n + 1);
          },
          () => undefined,
        ),
      5000,
    );
    return () => clearTimeout(timer);
  }, [id, gid, run, busy]);

  if (data === null) return null;
  if (typeof data === "string") return <p className="muted">{data}</p>;

  const { practice, tasks, summary } = data;
  const students = data.students.map((s) => ({ ...s, ...edits[s.id] }));
  const max = tasks.reduce((a, t) => a + t.maxScore, 0);
  const workUrl = (s: ReportStudent, n: number) =>
    workPath(id, s.id, n, onlyFlags, gid);
  const shown = onlyFlags ? students.filter(hasFlags) : students;
  const cols = tasks.length + 3;
  const act = (call: Promise<void>) => {
    setError("");
    call.catch((e) => setError(errorText(e)));
  };

  return (
    <TeacherLayout practice={practice} id={id}>
      <div className="row" style={{ marginBottom: 10 }}>
        <select
          style={{ width: 170 }}
          aria-label="Группа"
          value={gid ?? ""}
          onChange={(e) => {
            query.set("group", e.target.value);
            setQuery(query);
            setSent(null);
          }}
        >
          {data.groups.map((g) => (
            <option value={g.group_id} key={g.group_id}>
              {g.name}
            </option>
          ))}
        </select>
        <span style={{ fontSize: 17 }} data-testid="summary">
          <b>{students.length} студентов</b> · {summary.works} работ ·{" "}
          <b style={{ color: "var(--danger)" }}>{summary.flagged} с флагами</b>
        </span>
        <span className="spacer"></span>
        {run && (
          <span className={RUN[run.status][0]}>{RUN[run.status][1]}</span>
        )}
        {error && <span className="bad-text">{error}</span>}
        {sent && (
          <span className="chip ok">
            Отправлено: {sent.sent}, пропущено очных: {sent.skipped_locked}
            {sent.failed > 0 && `, не отправлено: ${sent.failed}`}
          </span>
        )}
        <button
          className="btn lg"
          disabled={!gid || publishing || busy}
          onClick={() => {
            setPublishing(true);
            act(
              publish(id, gid!)
                .then(setSent)
                .finally(() => setPublishing(false)),
            );
          }}
        >
          Выставить в журнал
        </button>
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
                      s.submissions[i] === null ? (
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
                          <Link to={workUrl(s, i + 1)}>{score ?? "…"}</Link>
                          {s.manual[i] && (
                            <span className="edited" title="Изменено вручную">
                              {" "}
                              ✎
                            </span>
                          )}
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
                      <b>{currentTotal(s)}</b>{" "}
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
                      id={id}
                      max={max}
                      colSpan={cols}
                      onCancel={() => setEditing(null)}
                      onSaved={(edit) => {
                        setEdits({ ...edits, [s.id]: edit });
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
