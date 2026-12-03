import { useEffect, useRef, type ReactNode } from "react";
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

/** Во фрейме Moodle: высота содержимого — родителю, он подстраивает фрейм
 * (moodle/sdo_look.php), и у страницы одна прокрутка, а не две. Без Moodle — ничего. */
function useFrameHeight() {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || window.parent === window) return;
    const send = () =>
      window.parent.postMessage(
        {
          type: "irip:height",
          // низ содержимого, а не высота окна: иначе фрейм не смог бы стать ниже
          height:
            Math.ceil(el.getBoundingClientRect().bottom + window.scrollY) + 24,
        },
        "*",
      );
    send();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(send);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return ref;
}

/** Окно поверх страницы во фрейме Moodle. Фрейм высотой во всё содержимое, окно — у его
 * верха, а какая часть фрейма видна, знает только Moodle: окно просит его (moodle/sdo_look.php)
 * прокрутить страницу так, чтобы окно начиналось под шапкой, и берёт высоту, оставшуюся до
 * низа окна браузера (без нижней панели «Назад / Далее»), как --irip-viewport. Без Moodle — ничего. */
export function useShownInParent<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || window.parent === window) return;
    const onMessage = (e: MessageEvent) => {
      if (e.source !== window.parent || e.data?.type !== "irip:viewport")
        return;
      const height = Number(e.data.height);
      if (height > 0)
        el.style.setProperty("--irip-viewport", `${Math.round(height)}px`);
    };
    window.addEventListener("message", onMessage);
    window.parent.postMessage(
      { type: "irip:show", top: Math.round(el.getBoundingClientRect().top) },
      "*",
    );
    return () => window.removeEventListener("message", onMessage);
  }, []);
  return ref;
}

/** Каркас страницы сервиса: шапку, меню и курс рисует Moodle, у нас только содержимое. */
export function Layout({ title, heading, crumbs = [], children }: Props) {
  useEffect(() => {
    document.title = title;
  }, [title]);
  const frame = useFrameHeight();
  const embedded = isEmbedded();
  return (
    <main ref={frame} className={embedded ? "content embedded" : "content"}>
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
