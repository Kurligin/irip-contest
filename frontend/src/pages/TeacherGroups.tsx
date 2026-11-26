import { Link, useParams } from "react-router-dom";
import { getGroups, getPractice } from "../data";
import { useLoad } from "../useLoad";
import { TeacherLayout } from "./TeacherLayout";

const CHIP = { done: "chip ok", running: "chip info", never: "chip" } as const;

export function TeacherGroups() {
  const { id = "" } = useParams();
  const data = useLoad(
    async () => ({ ...(await getPractice(id)), ...(await getGroups(id)) }),
    [id],
  );
  if (!data) return null;
  return (
    <TeacherLayout practice={data.practice} id={id}>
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
            {data.groups.map((g) => (
              <tr key={g.name}>
                <td style={{ fontWeight: 600, paddingTop: 16 }}>
                  {g.name}
                  <div className="muted small" style={{ fontWeight: 400 }}>
                    {g.students}
                  </div>
                </td>
                <td>
                  <input type="datetime-local" defaultValue={g.deadline} />
                </td>
                <td>
                  <select defaultValue={g.strictness}>
                    <option>мягкая</option>
                    <option>обычная</option>
                    <option>строгая</option>
                  </select>
                </td>
                <td>
                  <select>
                    <option>после дедлайна в 03:00</option>
                    <option>вручную</option>
                  </select>
                </td>
                <td>
                  <span className={CHIP[g.run.kind]}>{g.run.chip}</span>
                  <div className="small">{g.run.note}</div>
                  {g.run.kind === "done" && (
                    <Link
                      className="small"
                      to={`/teacher/practice/${id}/report`}
                    >
                      Открыть отчёт →
                    </Link>
                  )}
                </td>
                <td>
                  {g.run.kind === "running" ? (
                    <button className="btn" disabled style={{ opacity: 0.5 }}>
                      ▶ Запустить сейчас
                    </button>
                  ) : (
                    <button className="btn">▶ Запустить сейчас</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row">
        <button className="btn lg">Сохранить</button>
      </div>
    </TeacherLayout>
  );
}
