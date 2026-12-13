import { useEffect, useRef, useState } from "react";
import { isOutage } from "./api/http";

/** Загрузка не удалась: что случилось и как повторить (страница — LoadFailed). */
export class LoadFailure {
  constructor(
    readonly error: unknown,
    readonly retry: () => void,
  ) {}
}

const RETRY_MS = 5000;

/** Загружает данные при монтировании и смене зависимостей; до ответа — null.
 * version — перечитать то же самое: если не вышло из-за сбоя, на экране остаётся прежнее
 * (вместе с введённым в формы), а запрос повторяется сам. */
export function useLoad<T>(
  load: () => Promise<T>,
  deps: unknown[],
  version = 0,
): T | LoadFailure | null {
  const [value, setValue] = useState<T | LoadFailure | null>(null);
  const [attempt, setAttempt] = useState(0);
  const shown = useRef<unknown[] | null>(null); // зависимости того, что на экране
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const retry = () => setAttempt((n) => n + 1);
    load().then(
      (v) => {
        if (!alive) return;
        shown.current = deps;
        setValue(v);
      },
      (e: unknown) => {
        if (!alive) return;
        if (isOutage(e) && shown.current?.every((d, i) => d === deps[i])) {
          timer = setTimeout(retry, RETRY_MS);
          return;
        }
        shown.current = null;
        setValue(new LoadFailure(e, retry));
      },
    );
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [...deps, version, attempt]);
  return value;
}
