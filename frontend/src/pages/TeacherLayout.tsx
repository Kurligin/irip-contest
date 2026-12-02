import type { MouseEvent, ReactNode } from "react";
import { NavLink } from "react-router-dom";
import type { Practice } from "../demo/types";
import { Layout, type Crumb } from "../Layout";
import { AddMenu } from "./Drafts";

// названия как в Moodle; «Ответы на задание» — ежедневная, открывается по умолчанию
const TABS = [
  ["report", "Ответы на задание"],
  ["groups", "Группы и прогон"],
  ["tasks", "Задачи"],
] as const;

type Props = {
  practice: Pick<Practice, "title" | "course" | "section">;
  id: string;
  /** вкладка, подсвеченная вручную (страница работы — внутри «Ответов на задание») */
  active?: (typeof TABS)[number][0];
  tail?: Crumb[];
  children: ReactNode;
};

/** Каркас страниц преподавателя: заголовок практики и вкладки. */
export function TeacherLayout({
  practice,
  id,
  active,
  tail = [],
  children,
}: Props) {
  const root = `/teacher/practice/${id}`;
  const report = `${root}/report`;
  return (
    <Layout
      title={practice.title}
      heading={practice.title}
      crumbs={
        tail.length ? [{ label: "Ответы на задание", to: report }, ...tail] : []
      }
    >
      <nav className="tabs">
        {TABS.map(([path, label]) => (
          <NavLink
            key={path}
            to={`${root}/${path}`}
            className={({ isActive }) =>
              isActive || active === path ? "active" : ""
            }
          >
            {label}
          </NavLink>
        ))}
      </nav>
      {children}
    </Layout>
  );
}

/** Полоса номеров задач на вкладке «Задачи». */
export function TaskStrip({
  count,
  current,
  name,
  onSelect,
  onAdd,
  onAddFromMaterials,
  drafts = [],
}: {
  count: number;
  current: number;
  name: string;
  onSelect: (n: number) => void;
  /** «+» — добавить задачу */
  onAdd?: () => void;
  /** второй пункт меню «+» — задача по материалам курса */
  onAddFromMaterials?: () => void;
  /** задачи по номерам: черновики — серым */
  drafts?: { draft?: boolean; draft_note?: string }[];
}) {
  const go = (n: number) => (e: MouseEvent) => {
    e.preventDefault();
    if (n >= 1 && n <= count) onSelect(n);
  };
  return (
    <div className="task-strip">
      <a href="#" title="Предыдущая" onClick={go(current - 1)}>
        ◄
      </a>
      {Array.from({ length: count }, (_, i) => i + 1).map((n) => {
        const d = drafts[n - 1];
        return (
          <a
            key={n}
            href="#"
            className={
              [n === current && "active", d?.draft && "draft"]
                .filter(Boolean)
                .join(" ") || undefined
            }
            title={d?.draft ? d.draft_note || "Черновик" : undefined}
            onClick={go(n)}
          >
            {n}
            {d?.draft && <small>черновик</small>}
          </a>
        );
      })}
      <a href="#" title="Следующая" onClick={go(current + 1)}>
        ►
      </a>
      {onAdd && <AddMenu onAdd={onAdd} onMaterials={onAddFromMaterials} />}
      <span className="name">{name}</span>
    </div>
  );
}

/** Страница, которую не удалось загрузить: текст ошибки в каркасе СДО. */
export function LoadError({ text }: { text: string }) {
  return (
    <Layout title="Практика">
      <p className="bad-text">{text}</p>
    </Layout>
  );
}
