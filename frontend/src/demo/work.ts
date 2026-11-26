import type { Work } from "./types";

const code = `import sys


def merge(left: list[int], right: list[int]) -> list[int]:
    """Сливает два отсортированных списка в один.

    Сложность: O(len(left) + len(right)).
    """
    result = left + right
    # Объединяем элементы обоих списков и упорядочиваем их
    # по неубыванию, сохраняя устойчивость сортировки.
    # Это гарантирует корректность итогового результата
    # для любых входных данных.
    return sorted(result)


def merge_sort(a: list[int]) -> list[int]:
    if len(a) <= 1:
        return a
    mid = len(a) // 2
    return merge(merge_sort(a[:mid]), merge_sort(a[mid:]))


n = int(sys.stdin.readline())
a = list(map(int, sys.stdin.readline().split())) if n else []
print(*merge_sort(a))`;

const warn = new Set([5, 6, 7, 10, 11, 12, 13]);

const ms = (name: string, time: string, memory: string) => ({
  name,
  time,
  memory,
  ok: true,
});

// Работа Комарова Дениса по задаче 4 — та же, что в макете.
export const work: Work = {
  studentId: 11,
  task: 4,
  header: "Отправка №1 · 26 нояб., 22:48",
  language: "Python 3",
  code: code
    .split("\n")
    .map((text, i) =>
      i + 1 === 14
        ? { text, hl: "bad", note: "запрещено заданием" }
        : warn.has(i + 1)
          ? { text, hl: "warn" }
          : { text },
    ),
  score: 4,
  testScore: 10,
  comment:
    "Использована встроенная сортировка (строка 14), это запрещено заданием: слияние должно быть своим. Для повышения оценки защитите решение очно.",
  maxTime: "0,38 с из 1 с",
  maxMemory: "41 МБ из 256 МБ",
  tests: [
    ms("Три элемента", "0,02 с", "9 МБ"),
    ms("Случайные 1 000 чисел", "0,03 с", "9 МБ"),
    ms("С повторами", "0,02 с", "9 МБ"),
    ms("По убыванию", "0,02 с", "9 МБ"),
    ms("Пустой массив", "0,01 с", "8 МБ"),
    ms("Один элемент", "0,01 с", "8 МБ"),
    ms("Отрицательные и ноль", "0,02 с", "8 МБ"),
    ms("200 000 случайных чисел", "0,38 с", "41 МБ"),
  ],
  rules: [
    {
      before: "",
      code: "sorted",
      after: " запрещено заданием",
      ref: { line: 14, label: "строка 14" },
    },
    {
      before: "Метод не слиянием: ",
      code: "merge",
      after: " сортирует заново",
      ref: { line: 9, label: "строки 9–14" },
    },
  ],
  similar: [
    { name: "Ершов Максим", percent: 38 },
    { name: "Гришин Артём", percent: 22 },
  ],
  ai: {
    level: "сильное",
    reasons: [
      {
        text: "Запрещённая конструкция",
        ref: { line: 14, label: "строка 14" },
      },
      { text: "Не тот метод", ref: { line: 9, label: "строки 9–14" } },
      {
        text: "Развёрнутые комментарии и аннотации типов, нет в прошлых работах",
        ref: { line: 4, label: "строки 4–13" },
      },
      { text: "87% совпадения с решением нейросети для этого условия" },
    ],
  },
};

/** код-заглушка для работ без разбора, по номеру задачи */
export const stubCode: Record<number, string> = {
  1: `n = int(input())
a = list(map(int, input().split())) if n else []
s = 0
for x in a:
    s += x
print(s)`,
  2: `n = int(input())
a = list(map(int, input().split()))
best = 0
for i in range(1, n):
    if a[i] > a[best]:
        best = i
print(a[best], best + 1)`,
  4: `def merge(l, r):
    res, i, j = [], 0, 0
    while i < len(l) and j < len(r):
        if l[i] <= r[j]:
            res.append(l[i]); i += 1
        else:
            res.append(r[j]); j += 1
    return res + l[i:] + r[j:]


def merge_sort(a):
    if len(a) <= 1:
        return a
    m = len(a) // 2
    return merge(merge_sort(a[:m]), merge_sort(a[m:]))


n = int(input())
print(*merge_sort(list(map(int, input().split())) if n else []))`,
  5: `n, k = map(int, input().split())
a = list(map(int, input().split()))
seen, pairs = set(), set()
for x in a:
    if k - x in seen:
        pairs.add((min(x, k - x), max(x, k - x)))
    seen.add(x)
print(len(pairs))`,
};
