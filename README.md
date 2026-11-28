# Anna Image Editor

Редактор изображений на Python + Qt6 (PySide6) с AI-генерацией/редакцией через внешних провайдеров и системой плагинов.

## Возможности

- Ручное редактирование: кисть, ластик, пипетка, слои, прозрачность.
- Просмотр и сохранение популярных форматов: PNG, JPEG, WEBP, BMP, TIFF, GIF.
- AI-генерация и редактирование через внешних провайдеров: OpenAI, Stability, Ollama (локально).
- Плагины: точки расширения `tools`, `panels`, `menu` (пример — `anna/plugins/builtin.py`).
- Дочерние окна (canvas/layers/AI/плагины) перемещаются и масштабируются внутри родительского, привязываются к сетке, включаются/выключаются из меню «Вид».
- Профили пользователя: все настройки и состояние окон сохраняются в профиль; новая сессия загружает последний активный профиль.

## Установка зависимостей (в папке проекта)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Запуск

```bash
source .venv/bin/activate
python -m anna.main
```

## Настройки и профили

Конфигурация хранится в `$XDG_CONFIG_HOME/anna` (или `~/.config/anna`):
- `settings.json` — глобальные настройки;
- `profiles/<имя>.json` — пользовательские профили (включая состояние окон).

## AI-провайдеры

- **OpenAI** — модели `gpt-image-1`, `dall-e-3` (нужен API-ключ).
- **Stability** — `stable-image-core` (API-ключ).
- **Ollama** — локальный `http://localhost:11434` (модели `sdxl`, `flux`).

Ключ и модель вводятся в панели AI. Для редактирования выберите режим `edit` — исходное изображение будет передано как init.

## Плагины

Плагин — наследник `anna.core.plugins.Plugin` с фабрикой `PLUGIN()`. В `setup(ctx)` доступны:
- `ctx.register_tool(tool)` — инструмент;
- `ctx.register_panel(factory)` — дочернее окно-панель;
- `ctx.register_menu_action(action)` — пункт меню.

Добавьте модуль в `anna/plugins/` и включите его в `PluginRegistry.discover()`.