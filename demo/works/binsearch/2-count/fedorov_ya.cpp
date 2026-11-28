/**
 * @file count_occurrences.cpp
 * @brief Подсчёт количества вхождений чисел в отсортированный массив.
 *
 * Для каждого запроса выполняется двоичный поиск левой и правой границы
 * диапазона равных элементов, что даёт сложность O(log n) на один запрос.
 */
#include <iostream>
#include <vector>

/**
 * @brief Находит индекс первого элемента, не меньшего заданного значения.
 * @param values Отсортированный по неубыванию массив.
 * @param target Искомое значение.
 * @return Индекс первого элемента >= target или values.size(), если такого нет.
 */
std::size_t findLowerBound(const std::vector<long long>& values, long long target) {
    std::size_t left = 0;
    std::size_t right = values.size();
    while (left < right) {
        const std::size_t middle = left + (right - left) / 2;
        // Если средний элемент меньше искомого, граница находится правее середины
        if (values[middle] < target) {
            left = middle + 1;
        } else {
            right = middle;
        }
    }
    return left;
}

/**
 * @brief Находит индекс первого элемента, строго большего заданного значения.
 * @param values Отсортированный по неубыванию массив.
 * @param target Искомое значение.
 * @return Индекс первого элемента > target или values.size(), если такого нет.
 */
std::size_t findUpperBound(const std::vector<long long>& values, long long target) {
    std::size_t left = 0;
    std::size_t right = values.size();
    while (left < right) {
        const std::size_t middle = left + (right - left) / 2;
        // Элементы, равные искомому, тоже остаются левее правой границы диапазона
        if (values[middle] <= target) {
            left = middle + 1;
        } else {
            right = middle;
        }
    }
    return left;
}

int main() {
    // Отключаем синхронизацию с stdio для ускорения ввода большого объёма данных
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    std::size_t n = 0;
    std::cin >> n;
    // Массив по условию уже отсортирован по неубыванию, поэтому сразу пригоден для поиска
    std::vector<long long> values(n);
    for (auto& value : values) {
        std::cin >> value;
    }

    std::size_t queryCount = 0;
    std::cin >> queryCount;
    // Каждый запрос обрабатывается независимо двумя двоичными поисками
    for (std::size_t i = 0; i < queryCount; ++i) {
        long long target = 0;
        std::cin >> target;
        // Количество вхождений равно длине полуинтервала [lower, upper)
        const std::size_t count = findUpperBound(values, target) - findLowerBound(values, target);
        std::cout << count << (i + 1 < queryCount ? " " : "\n");
    }
    return 0;
}
