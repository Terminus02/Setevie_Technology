# ПЗ №12. Docker для планировщика событий

Приложение и его зависимости скопированы из проверенной версии ПЗ11
(`d71855a04a0d8ff3e2f2a40cd1c0b817c66ec458`). Образ использует Python 3.13,
как при прогоне ПЗ11. Dockerfile устанавливает зависимости и запускает
Uvicorn на порту 8080 от непривилегированного пользователя.

Compose запускает службы `api` и `database`. Имя `database` разрешается
во внутренней сети в адрес контейнера MongoDB. Адрес `localhost` внутри
контейнера API указывал бы на сам контейнер API. Порт MongoDB доступен в
сети Compose, а FastAPI опубликован на loopback хоста. При старте Compose
ждёт ответа MongoDB на `ping`, затем проверяет HTTP-ответ API. Именованный
том `setevie-pr12_planner_data` хранит файлы MongoDB в `/data/db`.

## Запуск

Запустите Docker Engine с Compose V2, например через Docker Desktop в
режиме Linux-контейнеров. Из папки ПЗ12 выполните:

```bash
docker compose config --quiet
docker pull mongo:8.0
docker build -t setevie-planner-api:practice12 .
docker compose up -d --build --wait
docker compose ps
docker ps
docker compose logs --no-color
```

В Windows службы также запускает `start_docker.bat`. Значения по
умолчанию подходят для локальной демонстрации. При необходимости
скопируйте `.env.example` в `.env` и задайте свободный `API_PORT`.
MongoDB работает без учётных данных во внутренней сети учебного проекта.
Версия API не использует `SECRET_KEY`.

## Демонстрация

1. Откройте Swagger по адресу [http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs).
2. Вызовите `GET /event/`. В новом томе ответом будет пустой список.
3. Вызовите `POST /user/signup` с новым демонстрационным email и случайным
   паролем. Успешная регистрация возвращает HTTP 201.
4. Создайте событие через `POST /event/new`, скопируйте `id` и
   запросите `GET /event/{id}`. Для создания нужны `title`, `image`,
   `description`, массив строк `tags` и `location`.
5. Выполните `docker compose down`, запустите проект снова через
   `docker compose up -d --wait` и повторите запрос события. Данные
   должны сохраниться в именованном томе.

Завершите демонстрацию через `docker compose down` или `stop_docker.bat`.
Штатная остановка сохраняет том.
