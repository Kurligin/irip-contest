import { describe, expect, it } from "vitest";
import { cellWork, parseAiFlag } from "./data";
import { students } from "./demo/students";
import { tasks } from "./demo/practice";

describe("флаг подозрения на ИИ", () => {
  it("уровень и причины в скобках", () => {
    expect(
      parseAiFlag(
        "Подозрение на использование ИИ: сильное (скрытые символы, стиль)",
      ),
    ).toEqual({ level: "сильное", reasons: ["скрытые символы", "стиль"] });
  });

  it("старый формат без скобок", () => {
    expect(parseAiFlag("Подозрение на использование ИИ: слабое")).toEqual({
      level: "слабое",
      reasons: [],
    });
  });

  it("другой флаг — не ИИ", () => {
    expect(parseAiFlag("Нарушено правило: heapq")).toBeNull();
  });

  it("причины работы берутся из флага, а не из нарушенных правил", () => {
    const nikitin = students.find((s) => s.name === "Никитин Павел")!;
    const work = cellWork(nikitin, tasks[4])!;
    expect(work.ai).toEqual({
      level: "сильное",
      reasons: [{ text: "Скрытые символы" }],
    });
    const rules = cellWork(nikitin, tasks[3])!;
    expect(rules.ai).toEqual({ level: null, reasons: [] });
  });
});
