import { useEffect, type ReactNode } from "react";
import { Link } from "react-router-dom";

export type Crumb = { label: string; to?: string };

/** Открыты во фрейме страницы Moodle: заголовок практики уже показан самим Moodle. */
export function isEmbedded(): boolean {
  try {
    return window.self !== window.top;
  } catch {
    return true; // чужой родитель не даёт себя прочитать — значит, во фрейме
  }
}

type Props = {
  title: string;
  /** заголовок страницы; во фрейме Moodle не показывается — там он уже есть */
  heading?: ReactNode;
  /** путь внутри практики, например «Отчёт › Иванов И.»; показывается, если глубже одного уровня */
  crumbs?: Crumb[];
  children: ReactNode;
};

/** Каркас страницы сервиса: шапку, меню и курс рисует Moodle, у нас только содержимое. */
export function Layout({ title, heading, crumbs = [], children }: Props) {
  useEffect(() => {
    document.title = title;
  }, [title]);
  const embedded = isEmbedded();
  return (
    <main className={embedded ? "content embedded" : "content"}>
      {crumbs.length > 1 && (
        <nav className="crumbs">
          {crumbs.map((c, i) =>
            c.to ? (
              <Link to={c.to} key={i}>
                {c.label}
              </Link>
            ) : (
              <span key={i}>{c.label}</span>
            ),
          )}
        </nav>
      )}
      {heading && !embedded && <h1>{heading}</h1>}
      {children}
    </main>
  );
}
