import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { errorText } from "../api/http";
import {
  ACCEPT,
  deadlineText,
  examplesPending,
  getHistory,
  getStudentTask,
  langOfFile,
  num,
  sentAt,
  sentWhen,
  shortWhen,
  submitSolution,
  WAITING,
  type HistoryItem,
} from "../api/student";
import { LanguagePicker } from "../LanguagePicker";
import { Layout } from "../Layout";
import { LoadFailed } from "../LoadFailed";
import { Markdown } from "../Markdown";
import { LoadFailure, useLoad } from "../useLoad";

/** 1000 → «1 секунда», 2000 → «2 секунды», 500 → «0,5 секунды» */
function seconds(ms: number) {
  const s = ms / 1000;
  const word = !Number.isInteger(s)
    ? "секунды"
    : s % 10 === 1 && s % 100 !== 11
      ? "секунда"
      : [2, 3, 4].includes(s % 10) && ![12, 13, 14].includes(s % 100)
        ? "секунды"
        : "секунд";
  return `${s.toLocaleString("ru-RU")} ${word}`;
}

const EXAMPLES_POLL_MS = 1500;
/** итог примеров цветом: прошли — зелёный, не прошли — красный */
const EXAMPLES_CLASS: Record<string, string> = {
  passed: "ok-text",
  ce: "bad-text",
  failed: "bad-text",
};

export function StudentTask() {
  const { id = "", n: nParam = "1" } = useParams();
  const n = Number(nParam);
  const data = useLoad(() => getStudentTask(id, n), [id, n]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [language, setLanguage] = useState("");
  const [code, setCode] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [justSent, setJustSent] = useState(false);
  /** когда отправлено то же самое решение, если его шлют ещё раз */
  const [sameAs, setSameAs] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!data || data instanceof LoadFailure || !data.task || !data.history)
      return;
    setHistory(data.history.submissions);
    setLanguage(data.task.languages[0] ?? "");
    setCode("");
    setFile(null);
    setJustSent(false);
    setSameAs(null);
    setError(null);
  }, [data]);

  // примеры проверяются: перечитываем историю, пока не придёт итог (не дольше 2 мин)
  const pendingId = examplesPending(history[0]?.examples)
    ? history[0].id
    : null;
  const taskId =
    data && !(data instanceof LoadFailure) ? data.task?.id : undefined;
  const polls = useRef(0);
  useEffect(() => {
    if (pendingId === null || taskId === undefined) return;
    if (polls.current >= 60) return;
    const timer = setTimeout(() => {
      polls.current += 1;
      getHistory(taskId).then(
        (h) => setHistory(h.submissions),
        () => setHistory((h) => [...h]), // сбой — спросить снова
      );
    }, EXAMPLES_POLL_MS);
    return () => clearTimeout(timer);
  }, [pendingId, taskId, history]);

  const home = `/practice/${id}`;
  if (!data) return null;
  if (data instanceof LoadFailure) return <LoadFailed failure={data} />;
  const { practice, task } = data;
  if (!task) return <p>Задача не найдена</p>;

  const tasks = practice.tasks;
  const prev = tasks.find((t) => t.position === n - 1);
  const next = tasks.find((t) => t.position === n + 1);
  const last = history[0];
  const score = data.history?.score ?? null;

  function pick(chosen: File | null) {
    setFile(chosen);
    // файл .cpp при выбранном C++ 20 остаётся C++ 20, иначе — первый вариант его языка
    const base = chosen && langOfFile(chosen.name);
    const current = task?.variants.find((v) => v.key === language);
    const first = task?.variants.find((v) => v.base === base);
    if (base && current?.base !== base && first) setLanguage(first.key);
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!task || sending) return;
    setSending(true);
    try {
      const sent = await submitSolution(task.id, language, file ?? code);
      polls.current = 0; // у новой сдачи свои 2 минуты ожидания примеров
      if (!sent.already_sent) setHistory((h) => [sent, ...h]);
      setJustSent(!sent.already_sent);
      setSameAs(sent.already_sent ? sent.created_at : null);
      setError(null);
      // какая теперь засчитывается, решает сервер
      getHistory(task.id).then(
        (h) => setHistory(h.submissions),
        () => undefined,
      );
    } catch (err) {
      setSameAs(null);
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <Layout title={task.title}>
      <Link className="back" to={home}>
        ← К уроку «{practice.title.replace(/^🧩 /, "")}»
      </Link>
      <div className="title-row">
        <h1>
          Задача {n}. {task.title}
        </h1>
        <span className="chip">Макс. балл: {num(task.max_score)}</span>
        {task.starred && <span className="chip">★ повышенной сложности</span>}
        {practice.deadline && (
          <span className="chip">
            Дедлайн: {deadlineText(practice.deadline)}
          </span>
        )}
      </div>
      {last && (last.status_text === WAITING || justSent) && (
        <div className="banner">
          <span className="i">i</span>
          <div>
            {last.status_text !== WAITING ? (
              <>
                <b>Решение отправлено</b> · {last.status_text.toLowerCase()}
              </>
            ) : justSent ? (
              <b>Загружено, будет проверено</b>
            ) : (
              <>
                <b>Решение отправлено</b> {sentWhen(last.created_at)} · ожидает
                проверки
              </>
            )}
            {last.examples && (
              <div className={EXAMPLES_CLASS[last.examples.state] ?? ""}>
                {last.examples.text}
              </div>
            )}
          </div>
        </div>
      )}
      <div className="cols">
        <section className="card">
          <table className="status-table" style={{ marginBottom: 16 }}>
            <tbody>
              <tr>
                <th>Ограничение времени</th>
                <td>{seconds(task.time_limit_ms)}</td>
              </tr>
              <tr>
                <th>Ограничение памяти</th>
                <td>{task.memory_mb} МБ</td>
              </tr>
            </tbody>
          </table>
          <Markdown text={task.statement_md} />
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
            <LanguagePicker
              options={task.variants}
              value={language}
              onChange={setLanguage}
            />
            <span className="spacer"></span>
            <label className="btn secondary">
              📎 {file ? file.name : "Загрузить решение"}
              <input
                type="file"
                accept={ACCEPT}
                hidden
                onChange={(e) => {
                  pick(e.target.files?.[0] ?? null);
                  e.target.value = ""; // тот же файл после правки выбирается снова
                }}
                aria-label="Файл решения"
              />
            </label>
            <button className="btn lg" type="submit" disabled={sending}>
              Отправить
            </button>
          </div>
          {error && (
            <p
              className="small"
              role="alert"
              style={{ color: "var(--danger)" }}
            >
              {error}
            </p>
          )}
          {sameAs && (
            <p className="small" role="status">
              Это решение уже отправлено {sentAt(sameAs)}
            </p>
          )}
          <textarea
            className="code"
            rows={9}
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
              setFile(null); // отправляется то, что выбрано последним
            }}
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
              {history.map((s, i) => (
                <tr key={s.id}>
                  <td>{history.length - i}</td>
                  <td className="num nowrap">{shortWhen(s.created_at)}</td>
                  <td>{s.lang_name}</td>
                  <td>
                    {s.verdicts ? (
                      <>
                        <b>
                          {score === null ? "—" : num(score)} /{" "}
                          {num(task.max_score)}
                        </b>
                        <div className="small">
                          Пройдено тестов:{" "}
                          {s.verdicts.filter((v) => v === "OK").length} из{" "}
                          {s.verdicts.length}
                        </div>
                      </>
                    ) : (
                      <>
                        <span
                          className={
                            s.status_text === WAITING ? "chip info" : "chip"
                          }
                        >
                          {s.status_text}
                        </span>
                        {s.examples && (
                          <div
                            className={`small ${EXAMPLES_CLASS[s.examples.state] ?? "muted"}`}
                          >
                            {s.examples.text}
                          </div>
                        )}
                      </>
                    )}
                    {s.counted && history.length > 1 && (
                      <div className="small ok-text">Засчитывается</div>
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
          <Link to={`${home}/task/${prev.position}`}>
            ◄ Задача {prev.position}. {prev.title}
          </Link>
        ) : (
          <span />
        )}
        {next && (
          <Link to={`${home}/task/${next.position}`}>
            Задача {next.position}. {next.title} ►
          </Link>
        )}
      </div>
    </Layout>
  );
}
