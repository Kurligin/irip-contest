import gerb from "./assets/mirea-gerb.png";
import { useEffect, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { getMe, type Me } from "./data";
import { useLoad } from "./useLoad";

export type Crumb = { label: string; to?: string };

const BRAND = "Дистанционное обучение РТУ МИРЭА";

// Ящик курса — как в СДО; наша практика в нём единственная живая ссылка.
const drawer: (string | { item: string; practice?: boolean })[] = [
  "Общее",
  { item: "📢 Объявления" },
  { item: "📦 Рабочая программа" },
  "Массивы и строки",
  { item: "📦 Презентация" },
  { item: "📚 Текст лекции" },
  { item: "❓✅ Тест для самоподготовки" },
  { item: "🧩 Практика. Массивы", practice: true },
  { item: "🎁 Дополнительные материалы" },
  "Сортировки и поиск",
  { item: "📦 Презентация" },
  { item: "📚 Текст лекции" },
  { item: "🧩 Практика. Сортировки" },
  "Алгоритмы на графах: циклы, остовные деревья",
  { item: "📦 Презентация" },
  { item: "🧩 Практика. Реализация алгоритмов Прима и Крускала" },
];

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");
}

type Props = {
  title: string;
  crumbs: Crumb[];
  /** куда ведёт пункт практики в ящике */
  practiceTo: string;
  children: ReactNode;
};

export function SdoLayout({ title, crumbs, practiceTo, children }: Props) {
  const me: Me | null = useLoad(getMe, []);

  useEffect(() => {
    document.title = `${title} | ${BRAND}`;
  }, [title]);

  return (
    <>
      <header className="navbar">
        <a className="brand" href="#">
          <img className="crest" src={gerb} alt="" />
          {BRAND}
        </a>
        <nav className="menu">
          <a href="#">В начало</a>
          <a href="#">Мои курсы</a>
          <a href="#">Все дисциплины</a>
          <a href="#">Телефоны уч. отд.</a>
          <a href="#">Пересдачи</a>
        </nav>
        <div className="nav-right">
          <span className="bell">
            🔔<span className="count">3</span>
          </span>
          {me && (
            <span className="avatar" title={me.name} aria-label={me.name}>
              {initials(me.name)}
            </span>
          )}
          <span>⌄</span>
        </div>
      </header>
      <div className="page">
        <aside className="drawer">
          <div className="drawer-head">
            <span>✕</span>
            <span>⋮</span>
          </div>
          {drawer.map((entry, i) =>
            typeof entry === "string" ? (
              <div className="drawer-section" key={i}>
                {entry}
              </div>
            ) : entry.practice ? (
              <Link className="drawer-item active" to={practiceTo} key={i}>
                {entry.item}
              </Link>
            ) : (
              <a className="drawer-item" href="#" key={i}>
                {entry.item}
              </a>
            ),
          )}
        </aside>
        <main className="content">
          <nav className="crumbs">
            {crumbs.map((c, i) =>
              c.to ? (
                <Link to={c.to} key={i}>
                  {c.label}
                </Link>
              ) : i < crumbs.length - 1 ? (
                <a href="#" key={i}>
                  {c.label}
                </a>
              ) : (
                <span key={i}>{c.label}</span>
              ),
            )}
          </nav>
          {children}
        </main>
      </div>
    </>
  );
}

/** Начало крошек любой страницы практики: главная, курс, секция. */
export function courseCrumbs(p: { course: string; section: string }): Crumb[] {
  return [
    { label: "Домашняя страница" },
    { label: p.course },
    { label: p.section },
  ];
}
