from typing import List


def cyclic_shift_right(array: List[int], shift: int) -> List[int]:
    """Выполняет циклический сдвиг массива вправо на заданное число позиций.

    Args:
        array: исходный массив целых чисел.
        shift: количество позиций для сдвига (может превышать длину массива).

    Returns:
        Новый список, сдвинутый циклически вправо.
    """
    length = len(array)
    # Пустой массив сдвигать не нужно, это также защищает от деления на ноль
    if length == 0:
        return []
    # Сдвиг на длину массива возвращает его в исходное состояние
    effective_shift = shift % length
    # Последние effective_shift элементов переносятся в начало нового массива
    return array[length - effective_shift:] + array[:length - effective_shift]


def main() -> None:
    """Считывает входные данные, выполняет сдвиг и выводит результат."""
    n, k = map(int, input().split())
    numbers = list(map(int, input().split())) if n > 0 else []
    shifted = cyclic_shift_right(numbers, k)
    print(" ".join(str(value) for value in shifted))


if __name__ == "__main__":
    main()
