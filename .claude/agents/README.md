# Агенты проекта (wshobson/agents)

Взяты из https://github.com/wshobson/agents (коммит ec7a90c, лицензия MIT, см. `LICENSE-wshobson-agents.txt`).
Claude Code подхватывает их из `.claude/agents/` при старте сессии; вызываются по имени из поля `name`.

| Часть сайта | Агенты |
|---|---|
| Бэкенд, FastAPI | `python-development-fastapi-pro`, `python-pro`, `backend-development-backend-architect`, `backend-development-performance-engineer` |
| Поиск и разбор запросов | `ai-engineer` (NLP, ранжирование), `database-cloud-optimization-database-optimizer`, `sql-pro` |
| База данных | `database-design-database-architect`, `database-cloud-optimization-database-optimizer`, `sql-pro` |
| Безопасность | `security-scanning-security-auditor`, `threat-modeling-expert`, `backend-api-security-backend-security-coder`, `frontend-security-coder`, `mobile-security-coder` |
| Сайт (шаблоны, CSS, JS) | `frontend-mobile-development-frontend-developer`, `ui-ux-designer` |
| Приложение Flutter | `flutter-expert`, `mobile-security-coder` |
| Тесты и отладка | `backend-development-test-automator`, `unit-testing-debugger`, `comprehensive-review-code-reviewer` |
| SEO | `seo-structure-architect`, `seo-meta-optimizer`, `seo-keyword-strategist` |

Обновить: склонировать репозиторий заново и скопировать те же файлы из `plugins/<плагин>/agents/`.
