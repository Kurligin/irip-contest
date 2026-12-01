import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { groupCounts } from "../api/report";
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
    : "—";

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
  // счётчики из отчёта групп — отдельно, чтобы таблица не ждала отчёты
  const counts = useLoad(
    () =>
      getGroups(id)
        .then((gs) =>
          Promise.all(
            gs.map((g) =>
              groupCounts(id, g.group_id).then(
                (c) => [g.group_id, c] as const,
                () => [g.group_id, null] as const,
              ),
            ),
          ),
        )
        .then((pairs) => new Map(pairs))
        .catch(() => new Map()),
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
  const groupName = (gid: number) =>
    data.groups.find((g) => g.group_id === gid)?.name ?? "—";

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
      <div className="filters">
        <span className="spacer"></span>
        {note.error && <span className="bad-text">{note.error}</span>}
        <button
          className="btn secondary"
          disabled={note.busy}
          onClick={() => act(() => syncGroups(id))}
        >
          Обновить из СДО
        </button>
        <button className="btn" disabled={note.busy} onClick={save}>
          Сохранить
        </button>
      </div>
      <div className="grid-wrap">
        <table className="grid" data-testid="groups">
          <thead>
            <tr>
              <th className="pin">Группа</th>
              <th className="c">Студентов</th>
              <th className="c">Сдали</th>
              <th>Дедлайн</th>
              <th>Строгость</th>
              <th>Когда проверять</th>
              <th>Последний прогон</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((g) => {
              const run = data.runs.find((r) => r.group_id === g.group_id);
              const [chip, label] = run
                ? CHIP[run.status]
                : ["chip", "Не запускался"];
              const busy =
                run?.status === "queued" || run?.status === "running";
              const count = counts?.get(g.group_id);
              return (
                <tr key={g.group_id} data-testid="group-row">
                  <td className="pin nowrap">
                    <b>{g.name}</b>
                  </td>
                  <td className="c num">{count?.students ?? "—"}</td>
                  <td className="c num">{count?.submitted ?? "—"}</td>
                  <td>
                    <input
                      type="datetime-local"
                      aria-label={`Дедлайн ${g.name}`}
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
                      aria-label={`Строгость ${g.name}`}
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
                      aria-label={`Когда проверять ${g.name}`}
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
                  <td className="nowrap">
                    <span className={chip}>{label}</span>{" "}
                    {run && (
                      <span className="muted small">
                        {when(
                          run.finished_at ?? run.started_at ?? run.scheduled_at,
                        )}
                      </span>
                    )}
                    {run?.status === "done" && (
                      <>
                        {" "}
                        <Link
                          className="small"
                          to={`/teacher/practice/${id}/report?group=${g.group_id}`}
                        >
                          Открыть отчёт →
                        </Link>
                      </>
                    )}
                  </td>
                  <td className="nowrap">
                    <button
                      className="btn secondary"
                      disabled={busy || note.busy}
                      onClick={() => act(() => runNow(id, g.group_id))}
                    >
                      Запустить прогон
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {data.runs.length > 0 && (
        <>
          <h3>История прогонов</h3>
          <div className="grid-wrap">
            <table className="grid" data-testid="runs">
              <thead>
                <tr>
                  <th className="pin">Группа</th>
                  <th>Запуск</th>
                  <th>Запланирован</th>
                  <th>Начат</th>
                  <th>Завершён</th>
                  <th>Статус</th>
                </tr>
              </thead>
              <tbody>
                {data.runs.map((r) => (
                  <tr key={r.id}>
                    <td className="pin nowrap">{groupName(r.group_id)}</td>
                    <td>{r.nightly ? "По расписанию" : "Вручную"}</td>
                    <td className="nowrap">{when(r.scheduled_at)}</td>
                    <td className="nowrap">{when(r.started_at)}</td>
                    <td className="nowrap">{when(r.finished_at)}</td>
                    <td>
                      <span className={CHIP[r.status][0]}>
                        {CHIP[r.status][1]}
                      </span>
                      {r.error && (
                        <span className="bad-text small"> {r.error}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </TeacherLayout>
  );
}
