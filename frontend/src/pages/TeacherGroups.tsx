import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  errorText,
  getGroups,
  getRuns,
  getTeacherPractice,
  layoutPractice,
  orError,
  runNow,
  saveGroups,
  syncGroups,
  type GroupSettings,
  type Run,
  type Strictness,
} from "../api/tasks";
import { useLoad } from "../useLoad";
import { LoadError, TeacherLayout } from "./TeacherLayout";

const STRICTNESS: [Strictness, string][] = [
  ["soft", "мягкая"],
  ["normal", "обычная"],
  ["strict", "строгая"],
];

const CHIP: Record<Run["status"], [string, string]> = {
  queued: ["chip info", "В очереди"],
  running: ["chip info", "Идёт"],
  done: ["chip ok", "Готово"],
  failed: ["chip bad", "Ошибка"],
};

const pad = (x: number) => String(x).padStart(2, "0");

/** ISO из API → значение datetime-local в поясе браузера */
const localInput = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

const when = (iso: string | null) =>
  iso
    ? new Intl.DateTimeFormat("ru-RU", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      }).format(new Date(iso))
    : "";

export function TeacherGroups() {
  const { id = "" } = useParams();
  const [version, setVersion] = useState(0);
  const data = useLoad(
    () =>
      orError(
        Promise.all([getTeacherPractice(id), getGroups(id), getRuns(id)]).then(
          ([practice, groups, runs]) => ({ practice, groups, runs }),
        ),
      ),
    [id, version],
  );
  const [edits, setEdits] = useState<Record<number, Partial<GroupSettings>>>(
    {},
  );
  const [note, setNote] = useState<{ busy?: boolean; error?: string }>({});
  if (!data) return null;
  if ("error" in data) return <LoadError text={data.error} />;
  const rows = data.groups.map((g) => ({ ...g, ...edits[g.group_id] }));
  const edit = (gid: number, change: Partial<GroupSettings>) =>
    setEdits({ ...edits, [gid]: { ...edits[gid], ...change } });

  async function act(run: () => Promise<unknown>) {
    setNote({ busy: true });
    try {
      await run();
      setNote({});
      setVersion((v) => v + 1);
    } catch (e) {
      setNote({ error: errorText(e) });
    }
  }

  const save = () =>
    act(async () => {
      await saveGroups(
        id,
        rows.map(({ name: _, ...g }) => g),
      );
      setEdits({});
    });

  return (
    <TeacherLayout practice={layoutPractice(data.practice)} id={id}>
      <div className="card" style={{ padding: "6px 12px" }}>
        <table className="table">
          <tbody>
            <tr>
              <th>Группа</th>
              <th>Дедлайн</th>
              <th>Строгость</th>
              <th>Когда проверять</th>
              <th>Последний прогон</th>
              <th></th>
            </tr>
            {rows.map((g) => {
              const run = data.runs.find((r) => r.group_id === g.group_id);
              const [chip, label] = run
                ? CHIP[run.status]
                : ["chip", "Не запускался"];
              const busy =
                run?.status === "queued" || run?.status === "running";
              return (
                <tr key={g.group_id}>
                  <td style={{ fontWeight: 600, paddingTop: 16 }}>{g.name}</td>
                  <td>
                    <input
                      type="datetime-local"
                      value={localInput(g.deadline)}
                      onChange={(e) =>
                        edit(g.group_id, {
                          deadline: e.target.value
                            ? new Date(e.target.value).toISOString()
                            : null,
                        })
                      }
                    />
                  </td>
                  <td>
                    <select
                      value={g.strictness}
                      onChange={(e) =>
                        edit(g.group_id, {
                          strictness: e.target.value as Strictness,
                        })
                      }
                    >
                      {STRICTNESS.map(([value, text]) => (
                        <option key={value} value={value}>
                          {text}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select
                      value={g.run_hour ?? ""}
                      onChange={(e) =>
                        edit(g.group_id, {
                          run_hour:
                            e.target.value === ""
                              ? null
                              : Number(e.target.value),
                        })
                      }
                    >
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>
                          после дедлайна в {pad(h)}:00
                        </option>
                      ))}
                      <option value="">вручную</option>
                    </select>
                  </td>
                  <td>
                    <span className={chip}>{label}</span>
                    {run && (
                      <div className="small">
                        {run.error ??
                          when(
                            run.finished_at ??
                              run.started_at ??
                              run.scheduled_at,
                          )}
                      </div>
                    )}
                    {run?.status === "done" && (
                      <Link
                        className="small"
                        to={`/teacher/practice/${id}/report?group=${g.group_id}`}
                      >
                        Открыть отчёт →
                      </Link>
                    )}
                  </td>
                  <td>
                    <button
                      className="btn"
                      disabled={busy || note.busy}
                      style={busy ? { opacity: 0.5 } : undefined}
                      onClick={() => act(() => runNow(id, g.group_id))}
                    >
                      ▶ Запустить сейчас
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="row">
        <button className="btn lg" disabled={note.busy} onClick={save}>
          Сохранить
        </button>
        <button
          className="btn secondary"
          disabled={note.busy}
          onClick={() => act(() => syncGroups(id))}
        >
          Обновить из СДО
        </button>
        {note.error && <span className="bad-text">{note.error}</span>}
      </div>
    </TeacherLayout>
  );
}
