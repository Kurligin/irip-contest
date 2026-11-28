import { describe, expect, it } from "vitest";
import { parseAiFlag } from "./data";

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
});
