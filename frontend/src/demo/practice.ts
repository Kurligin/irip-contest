import type { Practice, Submission, Task, TaskStatus } from "./types";

export const practice: Practice = {
  id: 1,
  title: "🧩 Практика. Массивы",
  course: "Алгоритмы и структуры данных [I.26-27]",
  section: "Массивы и строки",
  deadline: "3 декабря 2026, 23:59",
  deadlineShort: "3 декабря, 23:59",
  group: "ИКБО-01-26",
};

const base = {
  maxScore: 10,
  timeLimit: 1,
  memoryLimit: 256,
  forbidden: [],
  method: "",
};

export const tasks: Task[] = [
  {
    ...base,
    n: 1,
    title: "Сумма элементов",
    short: "Сумма",
    star: false,
    statement:
      "Дан массив из $n$ целых чисел. Выведите сумму его элементов.\n\n### Формат ввода\n\nПервая строка: $n$ ($0 \\le n \\le 10^5$). Вторая строка: элементы массива.",
    inputFormat:
      "Первая строка: $n$ ($0 \\le n \\le 10^5$). Вторая строка: элементы массива.",
    examples: [{ input: "3\n1 2 3", output: "6" }],
  },
  {
    ...base,
    n: 2,
    title: "Максимум и его позиция",
    short: "Максимум",
    star: false,
    statement:
      "Дан массив из n целых чисел. Выведите максимальный элемент и номер его первого вхождения.",
    inputFormat:
      "Первая строка: n (1 ≤ n ≤ 10⁵). Вторая строка: элементы массива.",
    examples: [{ input: "4\n3 9 1 9", output: "9 2" }],
  },
  {
    ...base,
    n: 3,
    title: "Циклический сдвиг на k",
    short: "Сдвиг",
    star: false,
    statement:
      "Дан массив из n целых чисел и число k. Сдвиньте массив циклически вправо на k позиций и выведите результат через пробел.",
    inputFormat:
      "Первая строка: n и k (0 ≤ n ≤ 10⁵, 0 ≤ k ≤ 10⁹). Вторая строка: элементы массива.",
    examples: [
      { input: "5 2\n1 2 3 4 5", output: "4 5 1 2 3" },
      { input: "3 7\n10 20 30", output: "30 10 20" },
    ],
  },
  {
    ...base,
    n: 4,
    title: "Сортировка слиянием",
    short: "Слияние",
    star: true,
    statement:
      "Дан массив из n целых чисел. Отсортируйте его по неубыванию сортировкой слиянием и выведите через пробел. Встроенные функции сортировки использовать нельзя.",
    inputFormat:
      "Первая строка: n (0 ≤ n ≤ 2·10⁵). Вторая строка: элементы массива, |aᵢ| ≤ 10⁹.",
    examples: [
      { input: "5\n3 1 4 1 5", output: "1 1 3 4 5" },
      { input: "0\n", output: "" },
    ],
    forbidden: ["sorted", "list.sort", "heapq"],
    method: "сортировка слиянием",
  },
  {
    ...base,
    n: 5,
    title: "Пары с заданной суммой",
    short: "Пары",
    star: false,
    statement:
      "Дан массив из n целых чисел и число s. Выведите количество пар i < j, для которых aᵢ + aⱼ = s.",
    inputFormat:
      "Первая строка: n и s (0 ≤ n ≤ 10⁵). Вторая строка: элементы массива.",
    examples: [{ input: "4 5\n1 4 2 3", output: "2" }],
  },
];

/** состояние задач у вошедшего студента */
export const myStatus: TaskStatus[] = [
  { kind: "solved", score: 10 },
  { kind: "solved", score: 8 },
  { kind: "pending" },
  { kind: "new" },
  { kind: "new" },
];

export const sampleCode = `n, k = map(int, input().split())
a = list(map(int, input().split())) if n else []
if n:
    k %= n
    a = a[n - k:] + a[:n - k]
print(*a)`;

/** история отправок вошедшего студента по номеру задачи, новые сверху */
export const mySubmissions: Record<number, Submission[]> = {
  3: [
    {
      n: 2,
      when: "26 нояб., 21:40",
      sent: "26 ноября в 21:40",
      language: "Python",
      score: null,
    },
    {
      n: 1,
      when: "20 нояб., 18:05",
      sent: "20 ноября в 18:05",
      language: "C++",
      score: 6,
      note: "Не проходит тест «пустой массив»: деление на ноль в k % n.",
    },
  ],
};

export const passedTopics = [
  "Циклы",
  "Функции",
  "Рекурсия",
  "Списки и массивы",
  "Контейнеры STL",
  "Строки",
];

export const ruleCatalog = [
  "sorted",
  "list.sort",
  "heapq",
  "bisect",
  "collections",
  "std::sort",
  "std::priority_queue",
  "Рекурсия",
  "Лямбды",
  "Списковые включения",
  "Контейнеры STL",
  "Классы",
];

export const referenceCode = `def merge_sort(a):
    if len(a) <= 1:
        return a
    m = len(a) // 2
    l, r = merge_sort(a[:m]), merge_sort(a[m:])
    res, i, j = [], 0, 0
    while i < len(l) and j < len(r):
        ...`;
