# Как вносить изменения

## Ветки
- Одна задача — одна ветка и один pull request в `main`.
- Сливаем после зелёных проверок и ревью.

## Проверки
```sh
cd backend && uv run pytest -q && uv run ruff check . && uv run black --check .
cd frontend && npm test && npm run build && npm run format:check
```
Тесты, которым нужна живая песочница, помечены `@pytest.mark.stand` и по умолчанию не запускаются.

## Стиль
- Python 3.12: `black`, `ruff`, аннотации типов.
- TypeScript: strict, `prettier`, функциональные компоненты.
- На новое поведение — тест.

## Что не коммитим
- Секреты: `.env`, ключи, токены, `demo-accounts.txt`.
- Персональные данные студентов. Демо-данные — только вымышленные.
