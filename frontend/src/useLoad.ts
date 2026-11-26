import { useEffect, useState } from "react";

/** Загружает данные при монтировании и смене зависимостей; до ответа — null. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]): T | null {
  const [value, setValue] = useState<T | null>(null);
  useEffect(() => {
    let alive = true;
    load().then((v) => alive && setValue(v));
    return () => {
      alive = false;
    };
  }, deps);
  return value;
}
