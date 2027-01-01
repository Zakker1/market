# Скилы проекта

Первые два взяты без изменений из https://github.com/mattpocock/skills (коммит a4351dd, лицензия MIT, см. `LICENSE-mattpocock-skills.txt`).

| Скил | Когда включается |
|---|---|
| `codebase-design` | проектируем или делим модуль, решаем, где его граница и как его тестировать |
| `diagnosing-bugs` | трудная ошибка или замедление: сначала команда, которая ловит ошибку, потом причина и правка |
| `web-quality-audit` | проверка скорости, доступности и SEO через Lighthouse |

`web-quality-audit` взят из https://github.com/addyosmani/web-quality-skills (коммит afa8da9, лицензия MIT, см.
`LICENSE-web-quality-skills.txt`) и изменён: убраны ссылки на соседние скилы, добавлен раздел «Sauda».

Почему только эти и что не взято: `docs/adr/0020-skills-and-web-pages-split.md`, `docs/adr/0023-second-skills-pass-and-file-versions.md`.
Обновить первые два: склонировать репозиторий заново и скопировать те же папки из `skills/engineering/` (без `agents/`).
