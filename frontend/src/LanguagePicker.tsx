// Выбор варианта языка с точной версией: «C++ 20 (GCC 9.2.0)».
// Студент выбирает один из вариантов задачи, преподаватель отмечает варианты задачи.
import { api } from "./api/http";
import { useLoad } from "./useLoad";

/** вариант языка (backend/app/sandbox/langs.py); base — язык расширения файла */
export type LangOption = { key: string; name: string; base?: string };

/** GET /api/languages: вариант → имя с версией, в порядке таблицы бэкенда */
export const getLanguages = () =>
  api.get<Record<string, string>>("/api/languages");

/** имя варианта для таблиц; неизвестный — ключом */
export const langName = (key: string, options: LangOption[]) =>
  options.find((o) => o.key === key)?.name ?? key;

type One = {
  multiple?: false;
  options: LangOption[];
  value: string;
  onChange: (key: string) => void;
};
/** флажки — полями формы `name`, варианты берутся из /api/languages */
type Many = { multiple: true; name: string; defaultValue: string[] };

export function LanguagePicker(props: One | Many) {
  return props.multiple ? <Checks {...props} /> : <Select {...props} />;
}

function Select({ options, value, onChange }: One) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      aria-label="Язык"
    >
      {options.map((o) => (
        <option key={o.key} value={o.key}>
          {o.name}
        </option>
      ))}
    </select>
  );
}

function Checks({ name, defaultValue }: Many) {
  const all = useLoad(
    () => getLanguages().catch((): Record<string, string> => ({})),
    [],
  );
  const options = Object.entries(all ?? {});
  // выбранные, которых нет в списке (ещё грузится, нет в песочнице), не теряются
  const kept = defaultValue.filter((k) => !options.some(([key]) => key === k));
  return (
    <>
      {options.map(([key, label]) => (
        <label className="check" key={key}>
          <input
            type="checkbox"
            name={name}
            value={key}
            defaultChecked={defaultValue.includes(key)}
          />
          {label}
        </label>
      ))}
      {kept.map((k) => (
        <input type="hidden" name={name} value={k} key={k} />
      ))}
    </>
  );
}
