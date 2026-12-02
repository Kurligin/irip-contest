import { Link, useParams } from "react-router-dom";
import {
  deadlineText,
  getLesson,
  num,
  type Failed,
  type TaskItem,
} from "../api/student";
import { Layout } from "../Layout";
import { useLoad } from "../useLoad";

/** балл задачи — только опубликованный (score из API), до публикации его нет */
function StatusChip({ task }: { task: TaskItem }) {
  const points =
    task.score === null ? "" : ` · ${num(task.score)} / ${num(task.max_score)}`;
  if (task.solved) return <span className="chip ok">✓ Решено{points}</span>;
  if (task.score !== null)
    return <span className="chip">Проверено{points}</span>;
  if (task.submitted)
    return <span className="chip info">Ожидает проверки</span>;
  return <span className="chip">Не начато</span>;
}

/** 401/403 — «Откройте практику из курса в СДО», остальное — текст ошибки */
export function LoadFailed({ error }: Failed & { home: string }) {
  return (
    <Layout title="Практика">
      <p className="muted">{error}</p>
    </Layout>
  );
}

/** «на 1 дек., 14:20»: сданное позже в комментарии не учтено */
const commentDate = (iso: string) =>
  "на " +
  new Intl.DateTimeFormat("ru-RU", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));

export function StudentLesson() {
  const { id = "" } = useParams();
  const data = useLoad(() => getLesson(id), [id]);
  const home = `/practice/${id}`;
  if (!data) return null;
  if ("error" in data) return <LoadFailed error={data.error} home={home} />;
  const { tasks, progress, published, deadline } = data;
  const maxPoints = tasks.reduce((sum, t) => sum + t.max_score, 0);
  const percent = progress.total
    ? Math.round((progress.solved / progress.total) * 100)
    : 0;

  return (
    <Layout title={data.title} heading={data.title}>
      <div className="cols-side">
        <section>
          {tasks.map((t) => (
            <Link
              className="task-row"
              to={`${home}/task/${t.position}`}
              key={t.id}
            >
              <span className="n">{t.position}</span>
              {t.title}
              {t.starred && " ★"}
              <StatusChip task={t} />
            </Link>
          ))}
        </section>
        <aside className="card">
          <h2>Прогресс</h2>
          <div className="row" style={{ gap: 10 }}>
            <div className="progress" style={{ flex: 1 }}>
              <i style={{ width: `${percent}%` }}></i>
            </div>
            <span className="num">{percent}%</span>
          </div>
          <div className="row" style={{ marginTop: 16, gap: 40 }}>
            <div>
              <div className="muted">Задачи</div>
              <div className="num" style={{ fontSize: 24, fontWeight: 700 }}>
                {progress.solved}{" "}
                <span className="muted">/ {progress.total}</span>
              </div>
            </div>
            <div>
              <div className="muted">Баллы</div>
              <div className="num" style={{ fontSize: 24, fontWeight: 700 }}>
                {published?.score == null ? "—" : num(published.score)}{" "}
                <span className="muted">/ {num(maxPoints)}</span>
              </div>
            </div>
          </div>
          {published?.comment && (
            <>
              <hr
                style={{
                  border: 0,
                  borderTop: "1px solid var(--line)",
                  margin: "16px 0",
                }}
              />
              <div className="row">
                <span className="muted">Комментарий преподавателя</span>
                {published.at && (
                  <span className="small muted">
                    {commentDate(published.at)}
                  </span>
                )}
              </div>
              <p style={{ marginTop: 4, whiteSpace: "pre-wrap" }}>
                {published.comment}
              </p>
            </>
          )}
          {deadline && (
            <>
              <hr
                style={{
                  border: 0,
                  borderTop: "1px solid var(--line)",
                  margin: "16px 0",
                }}
              />
              <div className="muted">Дедлайн</div>
              <div style={{ fontWeight: 600 }}>
                {deadlineText(deadline, true)}
              </div>
              <p className="muted small" style={{ marginTop: 8 }}>
                Проверка после дедлайна {deadlineText(deadline).split(",")[0]}.
                Баллы выставит преподаватель.
              </p>
            </>
          )}
        </aside>
      </div>
    </Layout>
  );
}
