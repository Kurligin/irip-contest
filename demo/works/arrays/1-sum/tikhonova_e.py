from typing import List


def read_array() -> List[int]:
    """Считывает размер массива и его элементы из стандартного ввода.

    Первая строка содержит количество элементов n, вторая строка
    содержит n целых чисел, разделённых пробелами.
    """
    n = int(input().strip())
    # Если массив пустой, вторая строка может отсутствовать или быть пустой
    line = input().strip() if n > 0 else ""
    numbers = [int(token) for token in line.split()]
    return numbers[:n]


def calculate_sum(numbers: List[int]) -> int:
    """Возвращает сумму всех элементов списка.

    Args:
        numbers: список целых чисел.

    Returns:
        Сумма элементов; для пустого списка возвращается 0.
    """
    total = 0
    # Последовательно добавляем каждый элемент к накопленной сумме
    for value in numbers:
        total += value
    return total


def main() -> None:
    """Точка входа: читает данные, вычисляет сумму и выводит результат."""
    numbers = read_array()
    result = calculate_sum(numbers)
    # Выводим итоговую сумму элементов массива в стандартный поток вывода
    print(result)


if __name__ == "__main__":
    main()
