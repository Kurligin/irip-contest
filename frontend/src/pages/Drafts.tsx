import { useEffect, useRef, useState } from "react";
import { errorText } from "../api/http";
import { getJob, getLastJob, publishTask, type Job } from "../api/materials";
import type { ApiTask } from "../api/tasks";

const POLL_MS = 3000;

/** «+» полосы задач: пустая задача или задача по материалам курса. */
export function AddMenu({
  onAdd,
  onMaterials,
}: {
  onAdd: () => void;
  onMaterials?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const pick = (action: () => void) => () => {
    setOpen(false);
    action();
  };
  return (
    <span
      className="add-menu"
      ref={box}
      onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
    >
      <a
        href="#"
        title="Добавить задачу"
        aria-expanded={onMaterials ? open : undefined}
        onClick={(e) => {
          e.preventDefault();
          if (onMaterials) setOpen(!open);
          else onAdd();
        }}
      >
        +
      </a>
      {open && onMaterials && (
        <span className="add-menu-list" role="menu">
          <button type="button" role="menuitem" onClick={pick(onAdd)}>
            Новая задача
          </button>
          <button type="button" role="menuitem" onClick={pick(onMaterials)}>
            Задача по материалам курса
          </button>
        </span>
      )}
    </span>
  );
}

/**
 * Строка статуса генерации над полосой задач. Опрашивает сервер раз в 3 с, пока идёт;
 * после перезагрузки страницы подхватывает идущую генерацию практики.
 */
export function GenerationStatus({
  id,
  started,
  onTasks,
}: {
  id: string;
  /** генерация, только что запущенная из окна */
  started: Job | null;
  /** появились новые черновики или генерация закончилась */
  onTasks: () => void;
}) {
  const [job, setJob] = useState<Job | null>(null);

  useEffect(() => {
    let alive = true;
    getLastJob(id)
      .then((j) => {
        if (alive && j?.status === "running") setJob((cur) => cur ?? j);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [id]);

  useEffect(() => {
    if (started) setJob(started);
  }, [started]);

  useEffect(() => {
    if (job?.status !== "running") return;
    const timer = setTimeout(
      () => getJob(job.id).then(setJob, () => setJob({ ...job })), // сбой — опросить снова
      POLL_MS,
    );
    return () => clearTimeout(timer);
  }, [job]);

  const made = job?.task_ids.length ?? 0;
  const status = job?.status;
  useEffect(() => {
    if (status && (made > 0 || status !== "running")) onTasks();
  }, [made, status]);

  if (!job) return null;
  return (
    <div className="gen-status">
      <div className="row">
        {job.status === "failed" ? (
          <span className="bad-text">{job.error}</span>
        ) : (
          <span>{job.stage}</span>
        )}
        {job.status !== "running" && (
          <button
            type="button"
            className="mt-del"
            aria-label="Скрыть"
            title="Скрыть"
            onClick={() => setJob(null)}
          >
            ✕
          </button>
        )}
      </div>
      {job.skipped.length > 0 && (
        <ul className="small muted">
          {job.skipped.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Над черновиком: пометки генерации и «Опубликовать». */
export function DraftBar({
  task,
  onPublished,
}: {
  task: ApiTask;
  onPublished: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function publish() {
    if (!window.confirm(`Опубликовать «${task.title}»? Студенты увидят задачу`))
      return;
    setBusy(true);
    setError("");
    try {
      await publishTask(task.id);
      onPublished();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  return (
    <div className="draft-bar row">
      <button type="button" className="btn" disabled={busy} onClick={publish}>
        Опубликовать
      </button>
      {task.draft_note && <span className="muted">{task.draft_note}</span>}
      {error && <span className="bad-text">{error}</span>}
    </div>
  );
}
