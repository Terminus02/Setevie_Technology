"""Ожидания контракта HTTP для планировщика из ПЗ9."""

import json
import re
from uuid import uuid4


OPERATIONS = {
    ("GET", "/"),
    ("GET", "/event/"),
    ("POST", "/event/new"),
    ("DELETE", "/event/"),
    ("GET", "/event/{id}"),
    ("PUT", "/event/{id}"),
    ("DELETE", "/event/{id}"),
    ("POST", "/user/signup"),
    ("POST", "/user/signin"),
}

NOT_FOUND = {"detail": "Event with supplied ID does not exist"}
EVENT_DELETED = {"message": "Event deleted successfully"}
ALL_DELETED = {"message": "Events deleted successfully"}
CREATED = {"message": "Event created successfully"}
OBJECT_ID = re.compile(r"[0-9a-f]{24}")


def pretty(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def fields(**expected):
    def compare(body):
        if not isinstance(body, dict):
            return False, f"ожидался объект JSON, получен {type(body).__name__}"
        observed = {key: body[key] for key in expected if key in body}
        return observed == expected, pretty(observed)

    return pretty(expected), compare


def creation(body):
    if not isinstance(body, dict):
        return False, f"ожидался объект JSON, получен {type(body).__name__}"
    event_id = body.get("id")
    valid_id = isinstance(event_id, str) and bool(OBJECT_ID.fullmatch(event_id))
    observed = {"message": body.get("message"), "id": event_id if valid_id else "некорректный"}
    return valid_id and body.get("message") == CREATED["message"], pretty(observed)


def event_list(*ids):
    def compare(body):
        if not isinstance(body, list):
            return False, f"ожидался массив JSON, получен {type(body).__name__}"
        observed = [item.get("_id") if isinstance(item, dict) else None for item in body]
        valid_ids = all(isinstance(value, str) for value in observed)
        return valid_ids and len(observed) == len(ids) and set(observed) == set(ids), pretty(observed)

    return f"массив с ID {pretty(ids)}", compare


def validation(source, field):
    def compare(body):
        details = body.get("detail") if isinstance(body, dict) else None
        errors = [
            item.get("loc") for item in details if isinstance(item, dict)
        ] if isinstance(details, list) else []
        return [source, field] in errors, f"поля ошибок {pretty(errors)}"

    return f"ошибка валидации {source}.{field}", compare


def exercise(check, run_id, passwords):
    account = {"email": f"test-{run_id}@example.com", "password": passwords[0]}
    event = {
        "title": f"Сетевые технологии {run_id[:8]}",
        "image": "https://example.com/event.png",
        "description": "Событие для HTTP-проверки",
        "tags": ["fastapi", "mongodb"],
        "location": "Аудитория 11",
    }
    missing_id = uuid4().hex[:24]
    event_route = "/event/{id}"
    create_expectation = ('сообщение об успешном создании и корректный ObjectId', creation)

    check("Стартовая страница", "GET", "/", 200,
          fields(message="Планировщик событий работает с MongoDB"))
    check("Регистрация", "POST", "/user/signup", 201,
          fields(message="User created successfully"), payload=account)
    check("Повторная регистрация", "POST", "/user/signup", 409,
          fields(detail="User with email provided exists already."), payload=account)
    check("Неверный email при регистрации", "POST", "/user/signup", 422,
          validation("body", "email"), payload={**account, "email": "invalid-email"})
    check("Регистрация без пароля", "POST", "/user/signup", 422,
          validation("body", "password"), payload={"email": account["email"]})
    check("Вход зарегистрированного пользователя", "POST", "/user/signin", 200,
          fields(message="User signed in successfully."), payload=account)
    check("Вход с неверным паролем", "POST", "/user/signin", 401,
          fields(detail="Invalid details passed."), payload={**account, "password": passwords[1]})
    check("Вход незарегистрированного пользователя", "POST", "/user/signin", 404,
          fields(detail="User with email does not exist."),
          payload={**account, "email": f"missing-{run_id}@example.com"})
    check("Неверный email при входе", "POST", "/user/signin", 422,
          validation("body", "email"), payload={**account, "email": "invalid-email"})

    check("Пустой список событий до создания", "GET", "/event/", 200, event_list())
    check("Создание без обязательного поля", "POST", "/event/new", 422,
          validation("body", "title"), payload={key: value for key, value in event.items() if key != "title"})
    check("Создание с неверным типом тегов", "POST", "/event/new", 422,
          validation("body", "tags"), payload={**event, "tags": "fastapi"})
    created = check("Создание события", "POST", "/event/new", 201, create_expectation, payload=event)
    event_id = created["id"] if created else None

    check("Созданное событие в списке", "GET", "/event/", 200,
          event_list(event_id), requires=[event_id])
    check("Чтение созданного события", "GET", event_route, 200,
          fields(_id=event_id, **event), event_id=event_id)
    check("Чтение отсутствующего события", "GET", event_route, 404,
          fields(**NOT_FOUND), event_id=missing_id)
    check("Чтение с невалидным ObjectId", "GET", event_route, 422,
          validation("path", "id"), event_id="invalid-id")

    changed = {**event, "title": f"Обновлённое {event['title']}", "location": "Аудитория 12"}
    check("Частичное обновление события", "PUT", event_route, 200,
          fields(_id=event_id, **changed), event_id=event_id,
          payload={"title": changed["title"], "location": changed["location"]})
    check("Чтение после обновления", "GET", event_route, 200,
          fields(_id=event_id, **changed), event_id=event_id)
    check("Обновление с неверным типом поля", "PUT", event_route, 422,
          validation("body", "tags"), event_id=event_id, payload={"tags": "fastapi"})
    check("Событие после отклонённого обновления", "GET", event_route, 200,
          fields(_id=event_id, **changed), event_id=event_id)
    check("Обновление отсутствующего события", "PUT", event_route, 404,
          fields(**NOT_FOUND), event_id=missing_id, payload={"title": "Новый заголовок"})
    check("Обновление с невалидным ObjectId", "PUT", event_route, 422,
          validation("path", "id"), event_id="invalid-id", payload={"title": "Новый заголовок"})

    check("Удаление отдельного события", "DELETE", event_route, 200,
          fields(**EVENT_DELETED), event_id=event_id)
    check("Чтение после удаления", "GET", event_route, 404, fields(**NOT_FOUND), event_id=event_id)
    check("Список после удаления одного события", "GET", "/event/", 200, event_list())
    check("Повторное удаление события", "DELETE", event_route, 404,
          fields(**NOT_FOUND), event_id=event_id)
    check("Удаление с невалидным ObjectId", "DELETE", event_route, 422,
          validation("path", "id"), event_id="invalid-id")

    bulk_ids = []
    for number in (1, 2):
        result = check(f"Создание события {number} для массового удаления", "POST", "/event/new", 201,
                       create_expectation, payload={**event, "title": f"{event['title']} / {number}"})
        bulk_ids.append(result["id"] if result else None)

    check("Два события перед массовым удалением", "GET", "/event/", 200,
          event_list(*bulk_ids), requires=bulk_ids)
    check("Удаление всех событий", "DELETE", "/event/", 200,
          fields(**ALL_DELETED), requires=bulk_ids)
    check("Пустой список после массового удаления", "GET", "/event/", 200,
          event_list(), requires=bulk_ids)
    for number, deleted_id in enumerate(bulk_ids, 1):
        check(f"Событие {number} отсутствует после массового удаления", "GET", event_route, 404,
              fields(**NOT_FOUND), event_id=deleted_id)
    check("Массовое удаление пустого списка", "DELETE", "/event/", 200, fields(**ALL_DELETED))
