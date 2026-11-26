import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { getStudentTask, submitSolution } from "../data";
import type { Submission } from "../demo/types";
import { courseCrumbs, SdoLayout } from "../SdoLayout";
import { useLoad } from "../useLoad";

const LANGUAGES = ["Python 3", "C++ 17"];

export function StudentTask() {
  const { id = "", n: nParam = "1" } = useParams();
  const n = Number(nParam);
  const data = useLoad(() => getStudentTask(id, n), [id, n]);
  const [history, setHistory] = useState<Submission[]>([]);
  const [language, setLanguage] = useState(LANGUAGES[0]);
  const [code, setCode] = useState("");
  const [file, setFile] = useState<File | null>(null);

  useEffect(() => {
    if (!data) return;
    setHistory(data.submissions);
    setCode(data.code);
    setFile(null);
  }, [data]);

  if (!data) return null;
  const { practice, tasks, task } = data;
  const home = `/practice/${id}`;
  if (!task) return <p>Задача не найдена</p>;

  const prev = tasks.find((t) => t.n === n - 1);
  const next = tasks.find((t) => t.n === n + 1);
  const last = history[0];

  async function send(e: FormEvent) {
    e.preventDefault();
    const sent = await submitSolution(id, n, language, file ?? code);
    setHistory((h) => [sent, ...h]);
  }

  return (
    <SdoLayout
      title={task.title}
      practiceTo={home}
      crumbs={[
        ...courseCrumbs(practice),
        { label: practice.title, to: home },
        { label: `Задача ${n}` },
      ]}
    >
      <Link className="back" to={home}>
        ← К уроку «{practice.title.replace(/^🧩 /, "")}»
      </Link>
      <div className="title-row">
        <h1>
          Задача {n}. {task.title}
        </h1>
        <span className="chip">Макс. балл: {task.maxScore}</span>
        <span className="chip">Дедлайн: {practice.deadlineShort}</span>
      </div>
      {last && last.score === null && (
        <div className="banner">
          <span className="i">i</span>
          <div>
            <b>Решение отправлено</b> {last.sent} · ожидает проверки
          </div>
        </div>
      )}
      <div className="cols">
        <section className="card">
          <table className="status-table" style={{ marginBottom: 16 }}>
            <tbody>
              <tr>
                <th>Ограничение времени</th>
                <td>{task.timeLimit} секунда</td>
              </tr>
              <tr>
                <th>Ограничение памяти</th>
                <td>{task.memoryLimit} МБ</td>
              </tr>
            </tbody>
          </table>
          <p>{task.statement}</p>
          <p className="muted">{task.inputFormat}</p>
          {task.examples.map((ex, i) => (
            <div key={i}>
              <h3>Пример {i + 1}</h3>
              <div className="io">
                <div>
                  Ввод<pre>{ex.input}</pre>
                </div>
                <div>
                  Вывод<pre>{ex.output}</pre>
                </div>
              </div>
            </div>
          ))}
        </section>
        <form className="card" onSubmit={send}>
          <div className="row" style={{ marginBottom: 10 }}>
            <select
              style={{ width: 150 }}
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              aria-label="Язык"
            >
              {LANGUAGES.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
            <span className="spacer"></span>
            <label className="btn secondary">
              📎 {file ? file.name : "Загрузить решение"}
              <input
                type="file"
                accept=".cpp,.py,.ipynb"
                hidden
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <button className="btn lg" type="submit">
              Отправить
            </button>
          </div>
          <textarea
            className="code"
            rows={9}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            aria-label="Код решения"
          />
          <h3 style={{ marginTop: 16 }}>История отправок</h3>
          <table className="table">
            <tbody>
              <tr>
                <th>№</th>
                <th>Когда</th>
                <th>Язык</th>
                <th>Результат</th>
              </tr>
              {history.map((s) => (
                <tr key={s.n}>
                  <td>{s.n}</td>
                  <td className="num nowrap">{s.when}</td>
                  <td>{s.language}</td>
                  <td>
                    {s.score === null ? (
                      <span className="chip info">Ожидает проверки</span>
                    ) : (
                      <>
                        <b>
                          {s.score} / {task.maxScore}
                        </b>
                        {s.note && <div className="small">{s.note}</div>}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </form>
      </div>
      <div className="activity-nav">
        {prev ? (
          <Link to={`${home}/task/${prev.n}`}>
            ◄ Задача {prev.n}. {prev.title}
          </Link>
        ) : (
          <span />
        )}
        {next && (
          <Link to={`${home}/task/${next.n}`}>
            Задача {next.n}. {next.title} ►
          </Link>
        )}
      </div>
    </SdoLayout>
  );
}
