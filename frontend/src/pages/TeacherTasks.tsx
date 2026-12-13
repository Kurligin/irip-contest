import { useState } from "react";
import { NavLink, useParams } from "react-router-dom";
import { errorText } from "../api/http";
import { addTask, getTeacherPractice, layoutPractice } from "../api/tasks";
import type { Job } from "../api/materials";
import { LoadFailed } from "../LoadFailed";
import { LoadFailure, useLoad } from "../useLoad";
import { DraftBar, GenerationStatus } from "./Drafts";
import { MaterialsDialog } from "./MaterialsDialog";
import { TaskStrip, TeacherLayout } from "./TeacherLayout";
import { TaskForm } from "./TeacherTaskEdit";
import { TaskTests } from "./TeacherTests";

const SUBTABS = [
  ["", "Условие"],
  ["tests", "Тесты"],
  ["settings", "Настройки"],
] as const;

/** Вкладка «Задачи»: полоса номеров и у выбранной задачи «Условие» | «Тесты» | «Настройки». */
export function TeacherTasks() {
  const { id = "", sub } = useParams();
  const [version, setVersion] = useState(0);
  const data = useLoad(() => getTeacherPractice(id), [id], version);
  const [n, setN] = useState(1);
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  if (!data) return null;
  if (data instanceof LoadFailure) return <LoadFailed failure={data} />;
  const count = data.tasks.length;
  const task = data.tasks[Math.min(n, count) - 1];
  const part = sub === "tests" || sub === "settings" ? sub : "statement";
  const root = `/teacher/practice/${id}/tasks`;
  const reload = () => setVersion((v) => v + 1);

  function select(next: number) {
    setN(next);
    setError("");
  }

  async function add() {
    try {
      await addTask(id, { title: "Новая задача", max_score: 1 });
      select(count + 1);
      reload();
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <TeacherLayout practice={layoutPractice(data)} id={id}>
      <GenerationStatus key={id} id={id} started={job} onTasks={reload} />
      <TaskStrip
        count={count}
        current={task ? n : 0}
        name={task?.title ?? ""}
        onSelect={select}
        onAdd={add}
        onAddFromMaterials={() => setDialog(true)}
        drafts={data.tasks}
      />
      {error && <p className="bad-text">{error}</p>}
      {task?.draft && (
        <DraftBar key={task.id} task={task} onPublished={reload} />
      )}
      {dialog && (
        <MaterialsDialog
          id={id}
          onClose={() => setDialog(false)}
          onStarted={(j) => {
            setDialog(false);
            setJob(j);
          }}
        />
      )}
      {task && (
        <>
          <nav className="tabs sub">
            {SUBTABS.map(([path, label]) => (
              <NavLink key={path} to={path ? `${root}/${path}` : root} end>
                {label}
              </NavLink>
            ))}
          </nav>
          <TaskForm
            key={task.id}
            task={task}
            catalog={data.rule_catalog}
            part={part}
            onRemoved={() => {
              select(Math.max(1, n - 1));
              reload();
            }}
            reload={reload}
          />
          {/* скрыта, а не снята: несохранённые правки тестов переживают смену подвкладки */}
          <div hidden={part !== "tests"}>
            <TaskTests key={task.id} id={id} task={task} reload={reload} />
          </div>
        </>
      )}
    </TeacherLayout>
  );
}
