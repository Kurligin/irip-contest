def find_max_with_position(values):
    """Возвращает максимальный элемент и номер его первого вхождения (с единицы)."""
    max_value = values[0]
    max_index = 0
    for index, value in enumerate(values):
        # строгое сравнение, чтобы сохранить первое вхождение максимума
        if value > max_value:
            max_value = value
            max_index = index
    return max_value, max_index + 1


n = int(input())
values = list(map(int, input().split()))
maximum, position = find_max_with_position(values)
print(f"{maximum} {position}")
