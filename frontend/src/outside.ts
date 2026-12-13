import { isEmbedded } from "./Layout";

/** Страница открыта не во фрейме Moodle (скопированная ссылка): куда уйти, чтобы СДО сама
 * решила, кто вошёл; null — мы во фрейме. Сервер забывает прежнего пользователя и
 * перенаправляет на активность практики (backend/app/lti/launch.py, /lti/open). */
export function outsideMoodle(pathname: string): string | null {
  if (isEmbedded()) return null;
  const id = /\/practice\/(\d+)/.exec(pathname)?.[1] ?? "0";
  return `/lti/open/${id}`;
}
