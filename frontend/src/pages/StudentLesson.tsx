import { Link, useParams } from "react-router-dom";
import { getLesson } from "../data";
import type { TaskStatus } from "../demo/types";
import { courseCrumbs, SdoLayout } from "../SdoLayout";
import { useLoad } from "../useLoad";

function StatusChip({ status, max }: { status: TaskStatus; max: number }) {
  if (status.kind === "solved")
    return (
      <span className="chip ok">
        ✓ Решено · {status.score} / {max}
      </span>
    );
  if (status.kind === "pending")
    return <span className="chip info">Ожидает проверки</span>;
  return <span className="chip">Не начато</span>;
}

export function StudentLesson() {
  const { id = "" } = useParams();
  const data = useLoad(() => getLesson(id), [id]);
  if (!data) return null;
  const { practice, tasks, status } = data;
  const solved = status.filter((s) => s.kind === "solved");
  const points = solved.reduce(
    (sum, s) => sum + (s.kind === "solved" ? s.score : 0),
    0,
  );
  const maxPoints = tasks.reduce((sum, t) => sum + t.maxScore, 0);
  const percent = Math.round((solved.length / tasks.length) * 100);
  const home = `/practice/${id}`;

  return (
    <SdoLayout
      title={practice.title}
      practiceTo={home}
      crumbs={[...courseCrumbs(practice), { label: practice.title }]}
    >
      <h1>{practice.title}</h1>
      <div className="cols-side">
        <section>
          {tasks.map((t, i) => (
            <Link className="task-row" to={`${home}/task/${t.n}`} key={t.n}>
              <span className="n">{t.n}</span>
              {t.title}
              {t.star && " ★"}
              <StatusChip status={status[i]} max={t.maxScore} />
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
                {solved.length} <span className="muted">/ {tasks.length}</span>
              </div>
            </div>
            <div>
              <div className="muted">Баллы</div>
              <div className="num" style={{ fontSize: 24, fontWeight: 700 }}>
                {points} <span className="muted">/ {maxPoints}</span>
              </div>
            </div>
          </div>
          <hr
            style={{
              border: 0,
              borderTop: "1px solid var(--line)",
              margin: "16px 0",
            }}
          />
          <div className="muted">Дедлайн</div>
          <div style={{ fontWeight: 600 }}>{practice.deadline}</div>
          <p className="muted small" style={{ marginTop: 8 }}>
            Проверка после дедлайна{" "}
            {practice.deadline.split(" ").slice(0, 2).join(" ")}. Баллы выставит
            преподаватель.
          </p>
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
