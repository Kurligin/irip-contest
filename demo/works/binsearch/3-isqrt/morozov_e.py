from typing import List


def integer_square_root(number: int) -> int:
    """Вычисляет целую часть квадратного корня методом половинного деления.

    Ищется наибольшее целое r, такое что r * r <= number. Поиск ведётся
    на отрезке [low, high], а последнее подходящее значение сохраняется
    в переменной answer.
    """
    # Корень из числа не больше 10^18 не превосходит 10^9, поэтому отрезок ограничен
    low, high = 0, min(number, 10 ** 9)
    answer = 0
    while low <= high:
        middle = (low + high) // 2
        # Сравниваем квадрат середины с исходным числом без операций с плавающей точкой
        if middle * middle <= number:
            # Середина подходит, запоминаем её и пробуем найти значение побольше
            answer = middle
            low = middle + 1
        else:
            # Квадрат середины больше числа, значит искомый корень находится левее
            high = middle - 1
    return answer


def main() -> None:
    """Считывает запросы и выводит целую часть корня для каждого числа."""
    query_count = int(input())
    results: List[int] = []
    for _ in range(query_count):
        # Каждое число задано на отдельной строке, ответы копим для единого вывода
        number = int(input())
        results.append(integer_square_root(number))
    # Выводим каждый ответ на отдельной строке, как требует формат вывода
    print("\n".join(str(result) for result in results))


if __name__ == "__main__":
    main()
