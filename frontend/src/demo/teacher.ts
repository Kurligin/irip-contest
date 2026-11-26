import type { GroupRun, TestCase } from "./types";

export const tests: TestCase[] = [
  {
    n: 1,
    name: "Три элемента",
    group: "Простые",
    preview: "3 …",
    input: "3\n3 1 2",
    output: "1 2 3",
    problem: null,
  },
  {
    n: 2,
    name: "Случайные 1 000 чисел",
    group: "Средние",
    preview: "1000 …",
    input: "1000\n58 -4 913 207 -66 …",
    output: "-998 -995 -990 …",
    problem: null,
  },
  {
    n: 3,
    name: "С повторами",
    group: "Средние",
    preview: "8 …",
    input: "8\n2 2 1 2 1 1 3 3",
    output: "1 1 1 2 2 2 3 3",
    problem: null,
  },
  {
    n: 4,
    name: "По убыванию",
    group: "Средние",
    preview: "6 …",
    input: "6\n9 7 5 3 1 0",
    output: "0 1 3 5 7 9",
    problem: null,
  },
  {
    n: 5,
    name: "Пустой массив",
    group: "Краевые",
    preview: "0",
    input: "0",
    output: "",
    problem: null,
  },
  {
    n: 6,
    name: "Один элемент",
    group: "Краевые",
    preview: "1 …",
    input: "1\n42",
    output: "42",
    problem: null,
  },
  {
    n: 7,
    name: "Отрицательные и ноль",
    group: "Краевые",
    preview: "4 …",
    input: "4\n0 -1 -1000000000 0",
    output: "-1000000000 -1 0 0",
    problem: null,
  },
  {
    n: 8,
    name: "200 000 случайных чисел",
    group: "Сложные",
    preview: "200000 …",
    input: "200000\n-731 9044 12 …",
    output: "-999998 -999871 …",
    problem: null,
  },
  {
    n: 9,
    name: "10 000 000 разных чисел",
    group: "Сложные",
    preview: "10000000 …",
    input: "10000000\n5 3 …",
    output: "",
    problem: "Эталон не уложился в 1 с",
  },
];

export const testsMeta = {
  reference: "Python 3 · 14 строк",
  generated: "9 тестов · 27 нояб., 10:12",
};

export const groups: GroupRun[] = [
  {
    name: "ИКБО-01-26",
    students: "25 студентов",
    deadline: "2026-11-26T23:59",
    strictness: "обычная",
    run: { kind: "done", chip: "Готово", note: "27 нояб., 03:14 · 25 работ" },
  },
  {
    name: "ИКБО-02-26",
    students: "27 студентов",
    deadline: "2026-12-03T23:59",
    strictness: "строгая",
    run: { kind: "running", chip: "Идёт: 11 из 27", note: "с 10:42" },
  },
  {
    name: "ИКБО-03-26",
    students: "24 студента",
    deadline: "2026-12-04T23:59",
    strictness: "мягкая",
    run: { kind: "never", chip: "Не запускался", note: "5 дек., 03:00" },
  },
];
