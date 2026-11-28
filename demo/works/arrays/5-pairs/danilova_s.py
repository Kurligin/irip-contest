from collections import defaultdict
from typing import List


def count_pairs_with_sum(numbers: List[int], target: int) -> int:
    """Подсчитывает количество пар индексов i < j, для которых numbers[i] + numbers[j] == target.

    Используется хеш-таблица: для каждого элемента проверяем, сколько раз
    ранее встречалось дополняющее его до target значение. Это даёт
    линейную сложность O(n) по времени и O(n) по памяти.
    """
    seen_counts = defaultdict(int)  # сколько раз каждое значение уже встречалось ранее
    pair_count = 0  # итоговое количество пар; в Python целые числа не переполняются
    for value in numbers:
        complement = target - value
        # Каждое предыдущее вхождение дополнения образует пару с текущим элементом
        pair_count += seen_counts[complement]
        # Учитываем текущий элемент только после подсчёта, чтобы не образовать пару с самим собой
        seen_counts[value] += 1
    return pair_count


def main() -> None:
    """Считывает входные данные и выводит количество подходящих пар."""
    n, s = map(int, input().split())
    # При n = 0 вторая строка пустая, поэтому сразу используем пустой список
    numbers = list(map(int, input().split())) if n > 0 else []
    print(count_pairs_with_sum(numbers, s))


if __name__ == "__main__":
    main()
