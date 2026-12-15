import { Fragment, useEffect, useState } from "react";
import { errorText } from "../api/http";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import {
  commonFailures,
  currentTotal,
  getReport,
  gradeStatus,
  hasFlags,
  lastRun,
  parseScore,
  publish,
  publishSummary,
  saveGrade,
  type GradeStatus,
  type PublishApi,
  type ReportStudent,
  type RunApi,
} from "../api/report";
import { LoadFailed } from "../LoadFailed";
import { LoadFailure, useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";
import { workPath } from "./TeacherWork";

const RUN: Record<RunApi["status"], [string, string]> = {
  queued: ["chip warn", "В очереди"],
  running: ["chip warn", "Идёт проверка"],
  done: ["chip ok", "Проверено"],
  failed: ["chip bad", "Прогон не удался"],
};

type Filter = GradeStatus | "all" | "flagged";

const STATUS: Record<GradeStatus, [string, string]> = {
  none: ["chip", "Нет ответа"],
  submitted: ["chip info", "Отправлено для оценивания"],
  graded: ["chip ok", "Оценено"],
};

/** коротко, как в журнале СДО: «26.11, 22:32» */
const when = (iso: string | null) =>
  iso
    ? new Intl.DateTimeFormat("ru-RU", {
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      }).format(new Date(iso))
    : "—";

/** «Орлова Полина» → «ОП» */
const initials = (name: string) =>
  name
    .split(" ")
    .slice(0, 2)
    .map((w) => w[0])
    .join("");

/** среднее непустых значений до десятых; нет значений — прочерк */
function mean(values: (number | null)[]) {
  const xs = values.filter((v): v is number => v !== null);
  return xs.length
    ? Math.round((xs.reduce((a, b) => a + b, 0) / xs.length) * 10) / 10
    : "—";
}

type EditProps = {
  student: ReportStudent;
  id: string;
  max: number;
  colSpan: number;
  onSaved: (edit: Partial<ReportStudent>) => void;
  onCancel: () => void;
};

function EditRow({ student, id, max, colSpan, onSaved, onCancel }: EditProps) {
  const none = gradeStatus(student) === "none" && student.total === undefined;
  const [total, setTotal] = useState(none ? "" : String(currentTotal(student)));
  // без отправок черновик «Не засчитано ничего…» не нужен
  const [comment, setComment] = useState(none ? "" : student.comment);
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
            Отзыв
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
  const data = useLoad(() => getReport(id, groupId), [id, groupId], reload);
  const [edits, setEdits] = useState<Record<number, Partial<ReportStudent>>>(
    {},
  );
  const [filter, setFilter] = useState<Filter>(
    query.get("flagged") === "1" ? "flagged" : "all",
  );
  const [search, setSearch] = useState("");
  // «задача тест», чьи студенты показаны
  const [failure, setFailure] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [run, setRun] = useState<RunApi | null>(null);
  const [sent, setSent] = useState<PublishApi | null>(null);
  const [error, setError] = useState("");
  const [publishing, setPublishing] = useState(false);
  const gid = data instanceof LoadFailure ? undefined : data?.group?.group_id;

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
          () => setRun({ ...run }), // сбой — спросить снова
        ),
      5000,
    );
    return () => clearTimeout(timer);
  }, [id, gid, run, busy]);

  if (data === null) return null;
  if (data instanceof LoadFailure) return <LoadFailed failure={data} />;

  const { practice, tasks } = data;
  const students = data.students.map((s) => ({ ...s, ...edits[s.id] }));
  const max = tasks.reduce((a, t) => a + t.maxScore, 0);
  const onlyFlags = filter === "flagged";
  const workUrl = (s: ReportStudent, n: number) =>
    workPath(id, s.id, n, onlyFlags, gid);
  const needle = search.trim().toLowerCase();
  const failures = commonFailures(students);
  const chosen = failures.find((f) => `${f.n} ${f.label}` === failure);
  const shown = students.filter(
    (s) =>
      (!chosen || chosen.students.includes(s.id)) &&
      s.name.toLowerCase().includes(needle) &&
      (filter === "all" ||
        (onlyFlags ? hasFlags(s) : gradeStatus(s) === filter)),
  );
  // студент, итог, задачи, статус, изменение
  const cols = tasks.length + 4;
  const act = (call: Promise<void>) => {
    setError("");
    call.catch((e) => setError(errorText(e)));
  };

  return (
    <TeacherLayout practice={practice} id={id}>
      <div className="filters">
        <input
          type="search"
          aria-label="Поиск студента"
          placeholder="Поиск студента"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          aria-label="Группа"
          value={gid ?? ""}
          onChange={(e) => {
            query.set("group", e.target.value);
            setQuery(query);
            setSent(null);
            setFailure("");
          }}
        >
          {data.groups.map((g) => (
            <option value={g.group_id} key={g.group_id}>
              {g.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Статус"
          value={filter}
          onChange={(e) => setFilter(e.target.value as Filter)}
        >
          <option value="all">Все статусы</option>
          <option value="submitted">Отправлено для оценивания</option>
          <option value="graded">Оценено</option>
          <option value="none">Нет ответа</option>
          <option value="flagged">С отметками проверки</option>
        </select>
        <span className="spacer"></span>
        {/* законченный прогон — не новость; идущий блокирует «Выставить в журнал» */}
        {run && run.status !== "done" && (
          <span className={RUN[run.status][0]}>{RUN[run.status][1]}</span>
        )}
        {error && <span className="bad-text">{error}</span>}
        {sent && <span className="chip ok">{publishSummary(sent)}</span>}
        <button
          className="btn"
          disabled={!gid || publishing || busy}
          onClick={() => {
            setPublishing(true);
            setSent(null);
            act(
              publish(id, gid!)
                .then((r) => {
                  setSent(r);
                  setReload((n) => n + 1); // статусы «Оценено» — по свежему отчёту
                })
                .finally(() => setPublishing(false)),
            );
          }}
        >
          Выставить в журнал
        </button>
      </div>
      <div className="grid-wrap">
        <table className="grid" id="report">
          <thead>
            <tr>
              <th className="pin">Студент</th>
              <th className="c">Итог</th>
              {tasks.map((t) => (
                <th className="c" key={t.n} title={t.title}>
                  {t.n}. {t.short}
                </th>
              ))}
              <th>Статус</th>
              <th>Изменено</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((s) => {
              const open = () => setEditing(s.id);
              const [chip, label] = STATUS[gradeStatus(s)];
              // строка ведёт к первой сданной задаче
              const first = s.submissions.findIndex((x) => x !== null) + 1;
              return (
                <Fragment key={s.id}>
                  <tr
                    className={s.locked ? "locked" : undefined}
                    data-testid="student-row"
                  >
                    <td className="pin nowrap">
                      <Link className="who" to={workUrl(s, first || 1)}>
                        <span className="avatar" aria-hidden="true">
                          {initials(s.name)}
                        </span>
                        {s.name}
                      </Link>
                    </td>
                    <td
                      className="c num nowrap click"
                      title={s.comment || "Изменить итог и отзыв"}
                      onClick={open}
                      data-testid="total"
                    >
                      {gradeStatus(s) === "none" && s.total === undefined ? (
                        "—"
                      ) : (
                        <>
                          <b>{currentTotal(s)}</b>
                          <span className="of"> / {max}</span>
                        </>
                      )}
                      {s.locked && (
                        <>
                          {" "}
                          <Lock />
                        </>
                      )}
                      {s.total !== undefined && (
                        <>
                          {" "}
                          <span className="edited" title="Изменено вручную">
                            ✎
                          </span>
                        </>
                      )}
                    </td>
                    {s.scores.map((score, i) => {
                      if (s.submissions[i] === null)
                        return (
                          <td className="cell none" key={i}>
                            —
                          </td>
                        );
                      const mark =
                        score === null
                          ? ""
                          : score >= tasks[i].maxScore
                            ? " ok"
                            : " bad";
                      return (
                        <td
                          className={`cell click${mark}`}
                          key={i}
                          title={
                            s.flags[i].map((f) => f.title).join("; ") ||
                            "Открыть работу"
                          }
                          onClick={() => navigate(workUrl(s, i + 1))}
                        >
                          <Link to={workUrl(s, i + 1)}>
                            {score ?? "…"}
                            <span className="of"> / {tasks[i].maxScore}</span>
                          </Link>
                          {s.manual[i] && (
                            <span className="edited" title="Изменено вручную">
                              {" "}
                              ✎
                            </span>
                          )}
                          {s.flags[i].map((f, j) => (
                            <span
                              className={`dot ${f.kind}`}
                              role="img"
                              aria-label={f.title}
                              title={f.title}
                              key={j}
                            ></span>
                          ))}
                        </td>
                      );
                    })}
                    <td className="nowrap">
                      <span className={chip}>{label}</span>
                    </td>
                    <td className="nowrap muted">{when(s.changed)}</td>
                  </tr>
                  {onlyFlags && (
                    // причины флагов текстом, а не только во всплывающей подсказке
                    <tr className="flags-row">
                      <td className="pin"></td>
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
          <tfoot>
            <tr data-testid="mean-row">
              <td className="pin">Среднее по сдавшим</td>
              <td className="c num">
                {mean(
                  shown.map((s) =>
                    gradeStatus(s) === "none" ? null : currentTotal(s),
                  ),
                )}
              </td>
              {tasks.map((t, i) => (
                <td className="c num" key={t.n}>
                  {mean(
                    shown.map((s) =>
                      s.submissions[i] === null ? null : s.scores[i],
                    ),
                  )}
                </td>
              ))}
              <td colSpan={2}></td>
            </tr>
          </tfoot>
        </table>
      </div>
      {failures.length > 0 && (
        <p className="failures">
          Чаще всего не прошли:{" "}
          {failures.map((f) => (
            <button
              type="button"
              className={`chip${f === chosen ? " info" : ""}`}
              aria-pressed={f === chosen}
              title="Показать этих студентов"
              key={`${f.n} ${f.label}`}
              onClick={() =>
                setFailure(f === chosen ? "" : `${f.n} ${f.label}`)
              }
            >
              {f.n}. {f.label}: {f.students.length} из {f.works}
            </button>
          ))}
        </p>
      )}
      <ul className="legend small muted">
        <li>
          <span className="dot bad"></span>Нарушение правил, сильное подозрение
          на ИИ, проходит только примеры
        </li>
        <li>
          <span className="dot warn"></span>Оформление, похожесть, почерк,
          слабое подозрение на ИИ
        </li>
        <li>
          <span className="dot first"></span>Есть похожие, эта сдана первой
        </li>
        <li>
          <span className="dot late"></span>Сдано после дедлайна
        </li>
        <li>
          <span className="edited">✎</span>Изменено вручную
        </li>
        <li>
          <Lock />
          Выставлено очно
        </li>
      </ul>
    </TeacherLayout>
  );
}

/** Замок «выставлено очно»: контурный, в цвет текста, а не эмодзи. */
function Lock() {
  return (
    <svg
      className="lock"
      viewBox="0 0 12 14"
      width="11"
      height="13"
      role="img"
      aria-label="Выставлено очно"
    >
      <rect x="1" y="6" width="10" height="7" rx="1.5" fill="currentColor" />
      <path
        d="M3.5 6V4a2.5 2.5 0 0 1 5 0v2"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
      />
    </svg>
  );
}
