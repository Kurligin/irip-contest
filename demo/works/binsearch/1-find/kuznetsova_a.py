from typing import List


def find_first_occurrence(sorted_values: List[int], target: int) -> int:
    """Находит позицию первого вхождения target в отсортированном списке.

    Используется двоичный поиск левой границы: поддерживается полуинтервал
    [left, right), в котором может находиться искомая позиция.

    Returns:
        Номер первого вхождения (нумерация с единицы) или -1, если элемента нет.
    """
    left, right = 0, len(sorted_values)
    while left < right:
        middle = (left + right) // 2
        # Если средний элемент меньше искомого, ответ находится правее середины
        if sorted_values[middle] < target:
            left = middle + 1
        else:
            right = middle
    # После завершения цикла left указывает на первый элемент, не меньший target
    if left < len(sorted_values) and sorted_values[left] == target:
        return left + 1
    return -1


def main() -> None:
    """Считывает массив и запросы, затем выводит ответы через пробел."""
    n = int(input())
    # Массив по условию уже отсортирован по неубыванию, дополнительная сортировка не нужна
    values = list(map(int, input().split()))
    q = int(input())
    queries = list(map(int, input().split()))
    # Для каждого запроса выполняем независимый двоичный поиск за O(log n)
    answers = [find_first_occurrence(values, query) for query in queries]
    # Выводим все ответы одной строкой, чтобы не тратить время на многократный вывод
    print(" ".join(map(str, answers)))


if __name__ == "__main__":
    main()
