import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  deleteOwn,
  generate,
  getOwn,
  getTree,
  uploadOwn,
  type Difficulty,
  type Job,
  type MaterialNode,
  type OwnMaterial,
} from "../api/materials";
import { errorText } from "../api/http";
import { useShownInParent } from "../Layout";

// свои файлы — ветка того же дерева; id с префиксом, чтобы не спутать с узлами Moodle
const OWN = "own:";
const MAX_BYTES = 20 * 1024 * 1024;

/** отмечаемые листья узла: без детей и с текстом */
const leaves = (n: MaterialNode): string[] =>
  n.children.length ? n.children.flatMap(leaves) : n.has_text ? [n.id] : [];

const checkedLeaves = (n: MaterialNode): string[] =>
  n.children.length
    ? n.children.flatMap(checkedLeaves)
    : n.has_text && n.checked
      ? [n.id]
      : [];

function ownBranch(own: OwnMaterial[]): MaterialNode {
  return {
    id: "own",
    kind: "section",
    type: "section",
    name: "Свои материалы",
    path: "",
    has_text: true,
    checked: false,
    children: own.map((m) => ({
      id: OWN + m.id,
      kind: "file",
      type: "",
      name: m.name,
      path: "Свои материалы",
      has_text: true,
      checked: true,
      children: [],
    })),
  };
}

function toggled(set: Set<string>, ids: string[], on: boolean): Set<string> {
  const next = new Set(set);
  for (const id of ids) {
    if (on) next.add(id);
    else next.delete(id);
  }
  return next;
}

/** Окно «Задача по материалам курса»: дерево материалов, свои файлы, наводка и запуск генерации. */
export function MaterialsDialog({
  id,
  onClose,
  onStarted,
}: {
  id: string;
  onClose: () => void;
  onStarted: (job: Job) => void;
}) {
  const [tree, setTree] = useState<MaterialNode[] | null>(null);
  const [reason, setReason] = useState<string | null>(null);
  const [own, setOwn] = useState<OwnMaterial[]>([]);
  const [checked, setChecked] = useState(new Set<string>());
  const [open, setOpen] = useState(new Set<string>(["own"]));
  const [prompt, setPrompt] = useState("");
  const [difficulty, setDifficulty] = useState<Difficulty>("medium");
  const [count, setCount] = useState(1);
  const [fileNote, setFileNote] = useState<{ busy?: boolean; error?: string }>(
    {},
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const dialog = useShownInParent<HTMLFormElement>();

  useEffect(() => {
    let alive = true;
    getTree(id)
      .then((t) => {
        if (!alive) return;
        const on = t.nodes.flatMap(checkedLeaves);
        setTree(t.nodes);
        setReason(t.reason);
        setChecked((c) => toggled(c, on, true));
        // раскрыты разделы, где что-то отмечено
        const opened = t.nodes.filter((n) => checkedLeaves(n).length);
        setOpen((o) =>
          toggled(
            o,
            opened.map((n) => n.id),
            true,
          ),
        );
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setTree([]);
        setReason(errorText(e));
      });
    getOwn(id)
      .then((list) => {
        if (!alive) return;
        setOwn(list);
        setChecked((c) =>
          toggled(
            c,
            list.map((m) => OWN + m.id),
            true,
          ),
        );
      })
      .catch((e: unknown) => {
        if (alive) setFileNote({ error: errorText(e) });
      });
    return () => {
      alive = false;
    };
  }, [id]);

  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setFileNote({ error: "Файл больше 20 МБ" });
      return;
    }
    setFileNote({ busy: true });
    try {
      const m = await uploadOwn(id, file);
      setOwn((list) => [...list, m]);
      setChecked((c) => toggled(c, [OWN + m.id], true));
      setFileNote({});
    } catch (err) {
      setFileNote({ error: errorText(err) });
    }
  }

  async function remove(m: OwnMaterial) {
    if (!window.confirm(`Удалить «${m.name}» из своих материалов?`)) return;
    try {
      await deleteOwn(m.id);
      setOwn((list) => list.filter((x) => x.id !== m.id));
      setFileNote({});
    } catch (err) {
      setFileNote({ error: errorText(err) });
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (prompt.trim().length < 3) {
      setError("Опишите, что за задача нужна");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const job = await generate(id, {
        material_ids: [...checked].filter((i) => !i.startsWith(OWN)),
        own_ids: own.map((m) => m.id).filter((i) => checked.has(OWN + i)),
        prompt: prompt.trim(),
        difficulty,
        count,
      });
      onStarted(job);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  const row = (n: MaterialNode, depth: number): ReactNode => {
    const ids = leaves(n);
    const on = ids.filter((i) => checked.has(i)).length;
    const folder = n.children.length > 0;
    const expanded = open.has(n.id);
    const mine = own.find((m) => OWN + m.id === n.id);
    return (
      <li key={n.id}>
        <div
          className={ids.length ? "mt-row" : "mt-row off"}
          style={{ paddingLeft: depth * 20 }}
          title={ids.length ? undefined : "Без текста"}
        >
          {folder ? (
            <button
              type="button"
              className="mt-fold"
              aria-label={expanded ? "Свернуть" : "Развернуть"}
              aria-expanded={expanded}
              onClick={() => setOpen(toggled(open, [n.id], !expanded))}
            >
              {expanded ? "▾" : "▸"}
            </button>
          ) : (
            <span className="mt-fold" />
          )}
          <label>
            {ids.length > 0 && (
              <input
                type="checkbox"
                checked={on === ids.length}
                ref={(el) => {
                  if (el) el.indeterminate = on > 0 && on < ids.length;
                }}
                onChange={() =>
                  setChecked(toggled(checked, ids, on < ids.length))
                }
              />
            )}
            <span>{n.name}</span>
          </label>
          {mine && (
            <button
              type="button"
              className="mt-del"
              title="Удалить"
              aria-label={`Удалить ${mine.name}`}
              onClick={() => remove(mine)}
            >
              ✕
            </button>
          )}
        </div>
        {folder && expanded && (
          <ul>{n.children.map((c) => row(c, depth + 1))}</ul>
        )}
      </li>
    );
  };

  const nodes = [...(own.length ? [ownBranch(own)] : []), ...(tree ?? [])];

  return (
    <div className="modal-back">
      <form
        ref={dialog}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="mt-title"
        onSubmit={submit}
        onKeyDown={(e) => e.key === "Escape" && onClose()}
      >
        <h2 id="mt-title">Задача по материалам курса</h2>
        <div className="mt-body">
          <div className="mt-col">
            <div className="mt-head">Материалы</div>
            <div className="mt-tree">
              {tree === null && <p className="muted">Загрузка…</p>}
              {tree?.length === 0 && reason && (
                <p className="muted">{reason}</p>
              )}
              <ul>{nodes.map((n) => row(n, 0))}</ul>
            </div>
            <div className="mt-upload">
              <button
                type="button"
                className="btn secondary"
                disabled={fileNote.busy}
                onClick={() => fileInput.current?.click()}
              >
                {fileNote.busy ? "Загрузка…" : "Добавить файл"}
              </button>
              <input
                ref={fileInput}
                type="file"
                hidden
                aria-label="Свой файл"
                accept=".pdf,.docx,.pptx,.txt,.md"
                onChange={upload}
              />
              <span className="small muted">
                PDF, DOCX, PPTX, TXT, MD до 20 МБ. Тексты материалов
                отправляются в GigaChat
              </span>
            </div>
            {fileNote.error && (
              <p className="bad-text small">{fileNote.error}</p>
            )}
          </div>
          <div className="mt-col">
            <label className="field">
              <span>Что за задача</span>
              <textarea
                rows={6}
                maxLength={4000}
                aria-required="true"
                autoFocus
                placeholder="Например: Дейкстра с кучей, граф до 10⁵ вершин"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Сложность</span>
              <select
                value={difficulty}
                onChange={(e) => setDifficulty(e.target.value as Difficulty)}
              >
                <option value="easy">Лёгкая</option>
                <option value="medium">Средняя</option>
                <option value="hard">★ Повышенной сложности</option>
              </select>
            </label>
            <label className="field">
              <span>Сколько задач</span>
              <select
                value={count}
                onChange={(e) => setCount(Number(e.target.value))}
              >
                {[1, 2, 3].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
          </div>
        </div>
        {error && <p className="bad-text">{error}</p>}
        <div className="row mt-actions">
          <button className="btn" disabled={busy}>
            Создать
          </button>
          <button type="button" className="btn secondary" onClick={onClose}>
            Отмена
          </button>
        </div>
      </form>
    </div>
  );
}
