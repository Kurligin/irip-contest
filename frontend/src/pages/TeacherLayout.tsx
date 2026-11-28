import type { MouseEvent, ReactNode } from "react";
import { NavLink } from "react-router-dom";
import type { Practice } from "../demo/types";
import { courseCrumbs, SdoLayout, type Crumb } from "../SdoLayout";

const TABS = [
  ["task", "Задание"],
  ["tests", "Тесты"],
  ["groups", "Группы и прогон"],
  ["report", "Отчёт"],
] as const;

type Props = {
  practice: Pick<Practice, "title" | "course" | "section">;
  id: string;
  /** вкладка, подсвеченная вручную (страница работы — внутри «Отчёта») */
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
    <SdoLayout
      title={practice.title}
      practiceTo={report}
      crumbs={[
        ...courseCrumbs(practice).filter((c) => c.label),
        tail.length
          ? { label: practice.title, to: report }
          : { label: practice.title },
        ...tail,
      ]}
    >
      <h1>{practice.title}</h1>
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
    </SdoLayout>
  );
}

/** Полоса номеров задач над редактором и тестами. */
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
    <SdoLayout
      title="Практика"
      practiceTo="#"
      crumbs={[{ label: "Домашняя страница" }]}
    >
      <p className="bad-text">{text}</p>
    </SdoLayout>
  );
}
