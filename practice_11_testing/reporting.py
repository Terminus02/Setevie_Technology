"""Одна таблица фактических результатов для HTML, XML и журнала."""

from dataclasses import dataclass, fields
from html import escape
from xml.etree import ElementTree as ET


SOURCE = "practice_9_mongodb · 74f570c6500d6d6fe0800ca3db820902f6a5236e"
COLUMNS = [
    ("number", "№"), ("kind", "Тип"), ("title", "Сценарий"), ("operation", "Операция"),
    ("expected", "Ожидалось"), ("actual", "Получено"), ("verdict", "Итог"),
    ("milliseconds", "мс"),
]


@dataclass
class Result:
    number: int
    kind: str
    title: str
    method: str
    route: str
    expected: str
    actual: str
    passed: bool
    response_received: bool
    milliseconds: float

    @property
    def operation(self):
        return f"{self.method} {self.route}"

    @property
    def verdict(self):
        return "ПРОЙДЕН" if self.passed else "НЕ ПРОЙДЕН"


class Report:
    def __init__(self, directory, started, run_id, passwords):
        self.directory = directory
        self.started = started
        self.run_id = run_id
        self.db_name = f"planner_test_{run_id}"
        self.passwords = passwords
        self.url = ""
        self.openapi = set()
        self.results = []
        self.problems = []
        self.messages = []
        self.write("server.log", "")

    def redact(self, value):
        for secret in self.passwords:
            value = value.replace(secret, "[скрыто]")
        return value

    def log(self, message):
        safe = self.redact(message)
        self.messages.append(safe)
        print(safe, flush=True)

    def problem(self, message):
        self.problems.append(self.redact(message))
        self.log(f"ОШИБКА · {message}")

    def write(self, name, content):
        temporary = self.directory / f".{name}.tmp"
        temporary.write_text(self.redact(content), encoding="utf-8")
        temporary.replace(self.directory / name)

    @property
    def passed(self):
        return sum(result.passed for result in self.results)

    @property
    def covered(self):
        requested = {(row.method, row.route) for row in self.results if row.response_received}
        return self.openapi.intersection(requested)

    @property
    def success(self):
        return bool(self.results and not self.problems and self.passed == len(self.results)
                    and self.openapi == self.covered)

    def render(self):
        metadata = {
            "source": SOURCE,
            "started": self.started.isoformat(timespec="seconds"),
            "run_id": self.run_id,
            "url": self.url or "не запущен",
            "database": self.db_name,
            "total": len(self.results),
            "passed": self.passed,
            "failed": len(self.results) - self.passed,
            "positive": sum(row.kind == "Положительный" for row in self.results),
            "negative": sum(row.kind == "Отрицательный" for row in self.results),
            "covered": len(self.covered),
            "operations": len(self.openapi),
            "status": "ПРОЙДЕН" if self.success else "НЕ ПРОЙДЕН",
        }
        self.write("run.log", "\n".join(self.messages) + "\n")
        self.render_xml(metadata)
        self.render_html(metadata)

    def render_xml(self, metadata):
        root = ET.Element("test-report", {key: str(value) for key, value in metadata.items()})
        problems = ET.SubElement(root, "problems")
        for issue in self.problems:
            ET.SubElement(problems, "problem").text = issue
        infrastructure = ET.SubElement(root, "infrastructure")
        for message in self.messages:
            if message.startswith("GET /"):
                ET.SubElement(infrastructure, "request").text = message
        operations = ET.SubElement(root, "openapi")
        for method, path in sorted(self.openapi):
            ET.SubElement(operations, "operation", method=method, path=path,
                          covered=str((method, path) in self.covered).lower())
        results = ET.SubElement(root, "scenarios")
        for row in self.results:
            node = ET.SubElement(results, "scenario", number=str(row.number), verdict=row.verdict)
            for column in fields(row)[1:]:
                value = getattr(row, column.name)
                ET.SubElement(node, column.name).text = str(value)
        ET.indent(root)
        self.write("report.xml", ET.tostring(root, encoding="unicode", xml_declaration=True))

    def render_html(self, data):
        header = "".join(f'<th scope="col">{escape(label)}</th>' for _, label in COLUMNS)
        rows = []
        for row in self.results:
            cells = "".join(f"<td>{escape(str(getattr(row, key)))}</td>" for key, _ in COLUMNS)
            rows.append(f'<tr class="{"pass" if row.passed else "fail"}">{cells}</tr>')
        issues = "".join(f"<li>{escape(item)}</li>" for item in self.problems)
        infra = " · ".join(escape(line) for line in self.messages if line.startswith("GET /"))
        self.write("report.html", f"""<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ПЗ №11 · Протокол HTTP-тестирования</title>
<style>
* {{ box-sizing: border-box }}
body {{ font: 15px/1.4 system-ui, sans-serif; margin: 26px auto; padding: 0 20px;
       max-width: 1480px; color: #172538; background: #f5f7fa }}
h1 {{ margin: 0; font-size: 28px }}
p {{ margin: 8px 0 }}
.summary {{ display: flex; flex-wrap: wrap; gap: 12px; margin: 15px 0 }}
.summary strong {{ padding: 8px 12px; background: #e5edf7; border-radius: 5px }}
.scroll {{ overflow-x: auto }}
table {{ background: white; border-collapse: collapse; width: 100%; font-size: 13px }}
th, td {{ text-align: left; vertical-align: top; padding: 7px 8px; border-bottom: 1px solid #dde5ec }}
th {{ background: #213957; color: white }}
td:nth-child(4) {{ font-family: monospace; white-space: nowrap }}
td:nth-child(5), td:nth-child(6) {{ width: 24%; overflow-wrap: anywhere }}
td:nth-child(7) {{ font-weight: bold; white-space: nowrap }}
.pass td:nth-child(7) {{ color: #126039 }}
.fail td:nth-child(7), .issues {{ color: #9c2030 }}
tr:nth-child(even) {{ background: #f3f7fb }}
</style>
<h1>ПЗ №11. Тестирование API планировщика событий</h1>
<p>Прогон {escape(data['started'])} · {escape(data['url'])} · {escape(data['source'])}</p>
<p>MongoDB · <code>{escape(data['database'])}</code></p>
<div class="summary">
<strong>Сценарии {data['total']}</strong><strong>Прошли {data['passed']}</strong>
<strong>Не прошли {data['failed']}</strong><strong>Положительных {data['positive']}</strong>
<strong>Отрицательных {data['negative']}</strong>
<strong>Операции OpenAPI {data['covered']}/{data['operations']}</strong>
<strong>{data['status']}</strong>
</div>
<p>Служебные маршруты · {infra or 'нет результатов'}</p>
<p><a href="report.xml">XML</a> · <a href="run.log">Журнал прогона</a> · <a href="server.log">Журнал Uvicorn</a></p>
{f'<ul class="issues">{issues}</ul>' if issues else ''}
<div class="scroll">
<table><thead><tr>{header}</tr></thead><tbody>{''.join(rows)}</tbody></table>
</div>
</html>
""")
