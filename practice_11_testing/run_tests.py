"""Внешние HTTP-проверки с отдельной базой MongoDB для каждого запуска."""

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
from uuid import uuid4
import webbrowser

import httpx
from pymongo import MongoClient

from reporting import Report, Result
from scenarios import OPERATIONS, exercise


ROOT = Path(__file__).resolve().parent
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def listen_port(url: str) -> int:
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
                and parsed.netloc == f"127.0.0.1:{parsed.port}"
                and parsed.path in ("", "/") and not parsed.query and not parsed.fragment):
            return parsed.port
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Укажите http://127.0.0.1:ПОРТ (порт 0 для автовыбора)")


@contextmanager
def server(port, uri, db_name, report):
    with TemporaryDirectory(prefix="setevie-pr11-") as temporary:
        ready = Path(temporary, "ready")
        raw_log = Path(temporary, "uvicorn.log")
        env = {key: value for key, value in os.environ.items() if key.upper() != "DATABASE_URL"}
        env.update(DATABASE_URL=uri, PYTHONIOENCODING="utf-8")

        with raw_log.open("wb") as log:
            process = subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "test_server.py"), str(port), str(ready), db_name],
                cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
                start_new_session=os.name != "nt",
            )
        try:
            deadline = time.monotonic() + 20
            while not ready.is_file():
                code = process.poll()
                if code is not None:
                    raise RuntimeError(f"Uvicorn остановился при запуске с кодом {code}. См. server.log.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Uvicorn не подтвердил готовность за 20 с. См. server.log.")
                time.sleep(0.1)
            yield ready.read_text(encoding="utf-8"), process
        finally:
            process.stdin.close()
            try:
                code = process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                code = process.wait(timeout=5)
                report.problem("По таймауту завершён только дочерний Uvicorn.")
            report.write("server.log", raw_log.read_text(encoding="utf-8", errors="replace"))
            report.log(f"Uvicorn завершил работу с кодом {code}.")
            if code != 0:
                report.problem("Ошибка дочернего Uvicorn. См. server.log.")


def inspect_openapi(client, report):
    response = client.get("/openapi.json")
    report.log(f"GET /openapi.json → HTTP {response.status_code}")
    response.raise_for_status()
    document = response.json()
    report.openapi = {
        (method.upper(), path)
        for path, methods in document["paths"].items()
        for method in methods
        if method in HTTP_METHODS
    }

    for path, marker in [("/docs", "SwaggerUIBundle"), ("/redoc", "<redoc"),
                         ("/docs/oauth2-redirect", "oauth2")]:
        response = client.get(path)
        report.log(f"GET {path} → HTTP {response.status_code}")
        if response.status_code != 200 or marker not in response.text:
            report.problem(f"Служебный маршрут {path} не вернул ожидаемую страницу HTML.")

    if report.openapi != OPERATIONS:
        difference = sorted(report.openapi.symmetric_difference(OPERATIONS))
        raise RuntimeError(f"Набор операций отличается от исходного контракта: {difference!r}")


def check_case(client, process, report, title, method, route, expected_status,
               expectation, *, payload=None, event_id=None, requires=()):
    start = time.monotonic()
    label, compare = expectation
    test_type = "Отрицательный" if expected_status >= 400 else "Положительный"
    passed = False
    response_received = False
    body = None

    if ("{id}" in route and event_id is None) or None in requires:
        actual = "Запрос пропущен: отсутствует ID из предыдущего шага."
    elif process.poll() is not None:
        actual = "Запрос пропущен: дочерний Uvicorn завершился."
    else:
        path = route.replace("{id}", event_id or "")
        try:
            response = client.request(method, path, json=payload)
            response_received = True
            try:
                body = response.json()
            except ValueError:
                pass
            matches, observed = compare(body)
            passed = response.status_code == expected_status and matches
            actual = f"HTTP {response.status_code}, {observed}"
        except httpx.RequestError as error:
            actual = f"Ошибка HTTP-клиента: {type(error).__name__}"

    result = Result(
        number=len(report.results) + 1, kind=test_type, title=title,
        method=method, route=route, expected=f"HTTP {expected_status}, {label}",
        actual=report.redact(actual), passed=passed, response_received=response_received,
        milliseconds=round((time.monotonic() - start) * 1000, 1),
    )
    report.results.append(result)
    report.log(f"{result.number:02d} {result.verdict} {method} {route} · {title} · {actual}")
    return body if passed else None


def run(args, report):
    db_name = report.db_name
    uri = f"mongodb://127.0.0.1:{args.mongo_port}/{db_name}?directConnection=true&serverSelectionTimeoutMS=4000"
    db_filter = {"name": db_name}

    report.log(f"Начало прогона {report.started.isoformat(timespec='seconds')}")
    report.log(f"Изолированная база {db_name}")
    try:
        with MongoClient(uri) as mongo:
            mongo.admin.command("ping")
            if mongo.list_databases(nameOnly=True, filter=db_filter).to_list():
                raise RuntimeError("Имя тестовой базы уже существует. Запуск отменён.")
            try:
                with server(args.base_url, uri, db_name, report) as (url, process):
                    report.url = url
                    report.log(f"Uvicorn запущен, имя активной БД подтверждено: {url}")
                    with httpx.Client(base_url=url, timeout=5, trust_env=False) as client:
                        inspect_openapi(client, report)

                        def check(*case, **options):
                            return check_case(client, process, report, *case, **options)

                        exercise(check, report.run_id, report.passwords)
            finally:
                mongo.drop_database(db_name)
                if mongo.list_databases(nameOnly=True, filter=db_filter).to_list():
                    report.problem("Тестовая база осталась после очистки.")
                else:
                    report.log(f"Проверено удаление базы {db_name}.")
    except KeyboardInterrupt:
        report.problem("Прогон прерван.")
    except Exception as error:
        report.problem(f"{type(error).__name__}: {error}")

    counts = Counter(result.kind for result in report.results)
    report.log(
        f"Сценарии: {len(report.results)}, прошли: {report.passed}, "
        f"не прошли: {len(report.results) - report.passed}."
    )
    report.log(
        f"Положительные: {counts['Положительный']}, отрицательные: {counts['Отрицательный']}. "
        f"Охват OpenAPI: {len(report.covered)}/{len(report.openapi)}."
    )
    report.render()
    print(f"Отчёт: {report.directory / 'report.html'}")
    if args.show_report:
        webbrowser.open((report.directory / "report.html").as_uri())
    return 0 if report.success else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", type=listen_port, default="http://127.0.0.1:0",
                        help="URL для запуска собственного Uvicorn, порт 0 означает автовыбор")
    parser.add_argument("--mongo-port", type=int, default=27017, help="порт локальной MongoDB")
    parser.add_argument("--report-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--show-report", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.mongo_port <= 65535:
        parser.error("Порт MongoDB должен быть от 1 до 65535")
    directory = args.report_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / ".running"
    try:
        with lock.open("x", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
    except FileExistsError:
        parser.error("Папка отчёта уже используется. Укажите другую через --report-dir.")
    try:
        run_id = uuid4().hex
        report = Report(directory, datetime.now().astimezone(), run_id,
                        (token_urlsafe(24), token_urlsafe(24)))
        return run(args, report)
    finally:
        lock.unlink()


if __name__ == "__main__":
    sys.exit(main())
