"""The teacher's draft comment: one line, as a teacher writes it, naming the tasks that
are not counted and why: "Засчитано всё, кроме 4 (запрещено: встроенная сортировка)."
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TaskOutcome:
    number: int  # as the student sees it, from 1
    submitted: bool
    passed: int
    total: int
    error: bool  # the sandbox failed on the work
    forbidden: list[str]  # broken rules: "встроенная сортировка"

    @property
    def counted(self) -> bool:
        return (
            self.submitted
            and not self.error
            and not self.forbidden
            and self.passed == self.total
        )

    @property
    def why(self) -> str:
        if not self.submitted:
            return "не сдана"
        if self.error:
            return "ошибка проверки"
        parts = []
        if self.forbidden:
            parts.append("запрещено: " + ", ".join(self.forbidden))
        if self.passed < self.total:
            parts.append(f"тесты {self.passed} из {self.total}")
        return "; ".join(parts)


def draft_comment(outcomes: list[TaskOutcome]) -> str:
    if not outcomes:
        return ""
    missed = [f"{o.number} ({o.why})" for o in outcomes if not o.counted]
    if not missed:
        return "Засчитаны все задачи."
    if len(missed) == len(outcomes):
        return "Не засчитано ничего: " + ", ".join(missed) + "."
    return "Засчитано всё, кроме " + ", ".join(missed) + "."
