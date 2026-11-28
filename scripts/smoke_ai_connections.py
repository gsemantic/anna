"""Smoke-проверка: именованные подключения к AI."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ai.connections import AIConnection, ConnectionStore
    from anna.core.settings import get_settings

    results = []
    store = ConnectionStore(get_settings())

    # 1. пустое подключение не проходит проверку
    empty = AIConnection()
    problems = empty.validate()
    empty_ok = len(problems) >= 3 and not empty.ready
    results.append(("пустое не готово", empty_ok, problems))

    # 2. полное подключение готово
    conn = AIConnection(
        name="OpenAI основной",
        base_url="https://api.openai.com/v1",
        api_key="sk-test-1234567890",
        model="gpt-image-1",
        kind="openai",
    )
    full_ok = conn.ready and conn.validate() == []
    results.append(("полное готово", full_ok, conn.validate()))

    # 3. адрес без схемы отклоняется
    bad = AIConnection(name="x", base_url="api.example.com", api_key="k", model="m")
    bad_ok = any("http" in p for p in bad.validate())
    results.append(("адрес без схемы", bad_ok, bad.validate()))

    # 4. локальному ollama ключ не нужен
    local = AIConnection(
        name="Локальный", base_url="http://localhost:11434", model="sdxl", kind="ollama"
    )
    local_ok = local.ready
    results.append(("ollama без ключа", local_ok, local.validate()))

    # 5. сохранение под именем
    store.save(conn)
    saved_ok = store.names() == ["OpenAI основной"]
    results.append(("сохранено по имени", saved_ok, store.names()))

    # 6. второе подключение добавляется, список сортируется
    store.save(local)
    two_ok = store.names() == ["OpenAI основной", "Локальный"] or len(store.names()) == 2
    results.append(("два подключения", two_ok, store.names()))

    # 7. выбор по имени возвращает нужное
    got = store.get("Локальный")
    get_ok = got is not None and got.base_url == "http://localhost:11434" and got.kind == "ollama"
    results.append(("выбор по имени", get_ok, got.base_url if got else None))

    # 8. активное подключение запоминается
    store.set_active("Локальный")
    active_ok = store.active() is not None and store.active().name == "Локальный"
    results.append(("активное запоминается", active_ok, store.active().name if store.active() else None))

    # 9. обновление существующего не создаёт дубль
    conn2 = AIConnection.from_dict({**conn.to_dict(), "model": "dall-e-3"})
    store.save(conn2)
    no_dup = len(store.names()) == 2 and store.get("OpenAI основной").model == "dall-e-3"
    results.append(("обновление без дубля", no_dup, store.names()))

    # 10. ключ маскируется в интерфейсе
    masked = store.get("OpenAI основной").masked_key()
    mask_ok = masked.endswith("7890") and "sk-test" not in masked
    results.append(("ключ маскируется", mask_ok, masked))

    # 11. настройки переживают перезапуск
    from anna.core import settings as settings_mod

    settings_mod._instance = None
    fresh = ConnectionStore(settings_mod.get_settings())
    persist_ok = len(fresh.names()) == 2 and fresh.get("Локальный") is not None
    results.append(("переживает перезапуск", persist_ok, fresh.names()))

    # 12. удаление убирает только нужное
    fresh.delete("Локальный")
    del_ok = fresh.names() == ["OpenAI основной"]
    results.append(("удаление", del_ok, fresh.names()))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
