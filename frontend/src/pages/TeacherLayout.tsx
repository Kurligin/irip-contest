import type { MouseEvent, ReactNode } from "react";
import { NavLink } from "react-router-dom";
import type { Practice } from "../demo/types";
import { Layout, type Crumb } from "../Layout";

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
}: {
  count: number;
  current: number;
  name: string;
  onSelect: (n: number) => void;
  /** «+» — добавить задачу */
  onAdd?: () => void;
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
      {Array.from({ length: count }, (_, i) => i + 1).map((n) => (
        <a
          key={n}
          href="#"
          className={n === current ? "active" : undefined}
          onClick={go(n)}
        >
          {n}
        </a>
      ))}
      <a href="#" title="Следующая" onClick={go(current + 1)}>
        ►
      </a>
      {onAdd && (
        <a
          href="#"
          title="Добавить задачу"
          onClick={(e) => {
            e.preventDefault();
            onAdd();
          }}
        >
          +
        </a>
      )}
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
