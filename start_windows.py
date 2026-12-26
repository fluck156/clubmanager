"""Non-destructive first-run setup on Windows; retains credentials in memory only."""
import os
import subprocess
import sys
import getpass
import webbrowser
import threading
from pathlib import Path
import psycopg
from psycopg.conninfo import make_conninfo

BASE = Path(__file__).resolve().parent
EXPECTED = {"clients", "staff", "halls", "computers", "bookings", "sessions", "payments"}

def setup():
    print("PostgreSQL должен быть уже установлен и запущен.")
    port_text = input("Порт PostgreSQL [5433]: ").strip() or "5433"
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise RuntimeError("Укажите допустимый номер порта.")
    password = getpass.getpass("Пароль пользователя postgres (ввод скрыт): ")
    base = dict(host="localhost", port=int(port_text), user="postgres", password=password, connect_timeout=5)
    with psycopg.connect(**base, dbname="postgres", autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = 'club_manager'").fetchone()
        if not exists:
            conn.execute("CREATE DATABASE club_manager ENCODING 'UTF8'")
            print("База club_manager создана.")
    with psycopg.connect(**base, dbname="club_manager", autocommit=True) as conn:
        names = {r[0] for r in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()}
        if not names:
            conn.execute((BASE / "schema.sql").read_text(encoding="utf-8"))
            print("Семь таблиц созданы.")
            conn.execute((BASE / "seed.sql").read_text(encoding="utf-8"))
            print("Демонстрационные записи добавлены.")
        elif names != EXPECTED:
            raise RuntimeError("В базе club_manager найдены посторонние таблицы. Ничего не изменено.")
        else:
            print("Существующая база сохранена. Повторно данные не загружаются.")
    env = os.environ.copy()
    env["DATABASE_URL"] = make_conninfo(**base, dbname="club_manager")
    print("Открой http://127.0.0.1:5000. Логин manager, пароль demo12345.")
    print("Не закрывай это окно во время работы приложения.")
    timer = threading.Timer(3, lambda: webbrowser.open("http://127.0.0.1:5000"))
    timer.daemon = True
    timer.start()
    return subprocess.call([sys.executable, str(BASE / "app.py")], env=env, cwd=BASE)

if __name__ == "__main__":
    try:
        sys.exit(setup())
    except KeyboardInterrupt:
        print("\nПриложение остановлено.")
    except (psycopg.Error, RuntimeError) as err:
        print(f"Ошибка: {err}")
        sys.exit(1)
