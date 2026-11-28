import { Link, useParams } from "react-router-dom";
import {
  deadlineText,
  getLesson,
  type Failed,
  type TaskItem,
} from "../api/student";
import { SdoLayout, type Crumb } from "../SdoLayout";
import { useLoad } from "../useLoad";

function StatusChip({
  task,
  published,
}: {
  task: TaskItem;
  published: boolean;
}) {
  // solved на бэкенде — балл не ниже максимума, поэтому показываем максимум
  if (task.solved)
    return (
      <span className="chip ok">
        ✓ Решено · {task.max_score} / {task.max_score}
      </span>
    );
  if (task.submitted)
    return published ? (
      <span className="chip">Проверено</span>
    ) : (
      <span className="chip info">Ожидает проверки</span>
    );
  return <span className="chip">Не начато</span>;
}

export const practiceCrumbs = (course: string): Crumb[] => [
  { label: "Домашняя страница" },
  { label: course },
];

/** 401/403 — «Откройте практику из курса в СДО», остальное — текст ошибки */
export function LoadFailed({ error, home }: Failed & { home: string }) {
  return (
    <SdoLayout
      title="Практика"
      practiceTo={home}
      crumbs={[{ label: "Домашняя страница" }]}
    >
      <p className="muted">{error}</p>
    </SdoLayout>
  );
}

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
    <SdoLayout
      title={data.title}
      practiceTo={home}
      crumbs={[...practiceCrumbs(data.course), { label: data.title }]}
    >
      <h1>{data.title}</h1>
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
              <StatusChip task={t} published={published !== null} />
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
                {published?.score ?? "—"}{" "}
                <span className="muted">/ {maxPoints}</span>
              </div>
            </div>
          </div>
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
      <div className="activity-nav">
        <a href="#">◄ ❓✅ Тест для самоподготовки</a>
        <select>
          <option>Перейти к активности…</option>
        </select>
        <a href="#">🎁 Дополнительные материалы ►</a>
      </div>
    </SdoLayout>
  );
}
