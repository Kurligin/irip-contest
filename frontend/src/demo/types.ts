export type FlagKind = "bad" | "warn" | "late" | "first";
export type WorkStyle = {
  /** few — прошлых работ мало для вывода */
  state: "few" | "usual" | "changed";
  works: number;
  reasons: { title: string; usual: string; now: string }[];
};
export type Flag = { kind: FlagKind; title: string };

export type Student = {
  id: number;
  name: string;
  /** балл по каждой задаче практики, null — не сдано */
  scores: (number | null)[];
  /** флаги по каждой задаче практики */
  flags: Flag[][];
  /** выставлено очно */
  locked: boolean;
  comment: string;
  /** итог, изменённый преподавателем вручную */
  total?: number;
};

export type TaskStatus =
  { kind: "solved"; score: number } | { kind: "pending" } | { kind: "new" };

export type Example = { input: string; output: string };

export type Task = {
  n: number;
  title: string;
  short: string;
  star: boolean;
  maxScore: number;
  timeLimit: number;
  memoryLimit: number;
  statement: string;
  inputFormat: string;
  examples: Example[];
  forbidden: string[];
  method: string;
};

export type Submission = {
  n: number;
  when: string;
  /** для баннера: «26 ноября в 21:40» */
  sent: string;
  language: string;
  /** null — ожидает проверки */
  score: number | null;
  note?: string;
};

export type Practice = {
  id: number;
  title: string;
  course: string;
  section: string;
  deadline: string;
  deadlineShort: string;
  group: string;
};

export type TestCase = {
  n: number;
  name: string;
  group: string;
  preview: string;
  input: string;
  output: string;
  /** null — эталон прошёл, иначе текст проблемы */
  problem: string | null;
};

export type GroupRun = {
  name: string;
  students: string;
  deadline: string;
  strictness: "мягкая" | "обычная" | "строгая";
  run: { kind: "done" | "running" | "never"; chip: string; note: string };
};

/** ссылка на строку кода: номер для якоря и подпись */
export type Ref = { line: number; label: string };

export type CodeLine = { text: string; hl?: "warn" | "bad"; note?: string };

export type Work = {
  studentId: number;
  task: number;
  header: string;
  language: string;
  code: CodeLine[];
  score: number;
  testScore: number;
  comment: string;
  /** id отправки: полный текст теста по «Показать полностью»; в макете его нет */
  sid?: number;
  tests: {
    name: string;
    time: string;
    memory: string;
    ok: boolean;
    /** WA, TLE, MLE, RE, CE; ввод, ответ и вывод — с живого API */
    verdict?: string;
    testId?: number;
    input?: string;
    expected?: string;
    output?: string | null;
    truncated?: boolean;
  }[];
  maxTime: string;
  maxMemory: string;
  /** «before <code>code</code> after · ссылка на строку» */
  rules: { before: string; code: string; after: string; ref?: Ref }[];
  /** sid — id похожей отправки, ссылка на неё; в макете его нет */
  similar: {
    name: string;
    percent: number;
    group?: string;
    sid?: number;
    uid?: number;
    groupId?: number;
    /** когда впервые отправил похожее решение: «13 дек., 14:20» */
    sent?: string;
    /** раньше всех из похожих */
    first?: boolean;
  }[];
  /** похожие есть, но эта работа отправлена раньше их всех */
  sentFirst?: boolean;
  /** сравнение с прошлыми работами студента; нет — сравнить нечего */
  style?: WorkStyle | null;
  /** null — подозрения нет */
  ai: { level: string | null; reasons: { text: string; ref?: Ref }[] };
};
