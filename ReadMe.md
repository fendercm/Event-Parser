\# Event Parser



Парсер концертов и мероприятий с сайтов, Telegram и Facebook.



\## Что умеет

\- парсинг сайтов

\- парсинг Telegram-каналов через userbot

\- парсинг Facebook-страниц/групп через авторизованный аккаунт

\- сохранение событий в Django admin



\---



\## Стек

\- Django 4

\- Docker Compose

\- PostgreSQL / SQLite

\- Playwright

\- Telethon

\- BeautifulSoup



\---



\## Запуск проекта



\### 1. Поднять контейнеры

```bash

docker-compose up -d --build

2\. Применить миграции

Bash



docker-compose exec web python manage.py migrate

3\. Создать администратора

Bash



docker-compose exec web python manage.py createsuperuser

4\. Открыть админку

Bash



http://localhost:8000/admin

Типы источников

SITE

Обычные сайты мероприятий.



TG

Telegram-каналы.

Для работы нужен авторизованный userbot (Telegram аккаунт + session).



FB

Facebook страницы/группы.

Для работы нужен авторизованный Facebook аккаунт или cookies.



Запуск парсеров

Все сайты

Bash



docker-compose exec web python manage.py run\_parsers

Только Telegram

Bash



docker-compose exec web python manage.py run\_parsers --source-type TG

Только Facebook

Bash



docker-compose exec web python manage.py run\_parsers --source-type FB

Один источник по ID

Bash



docker-compose exec web python manage.py run\_parsers --source-id 5

Проверить какие парсеры будут запущены

Bash



docker-compose exec web python manage.py run\_parsers --dry-run

docker-compose exec web python manage.py run\_parsers --source-type TG --dry-run

docker-compose exec web python manage.py run\_parsers --source-type FB --dry-run

Настройка Telegram

В модели SourcePreset добавлены поля:



tg\_api\_id

tg\_api\_hash

tg\_phone

tg\_session\_name

Авторизация Telegram userbot

Один раз создаётся session-файл:



Bash



docker-compose exec web python manage.py telegram\_auth --session telegram\_session

После авторизации аккаунт должен быть подписан на нужные каналы.



Важно

Telegram может ограничивать новые/виртуальные аккаунты:



не приходят коды

возможна временная заморозка

массовые подписки могут привести к блокировке

Рекомендуется:



использовать прогретые аккаунты

подписываться на каналы вручную

не делать массовые join через код

Настройка Facebook

В модели SourcePreset добавлены поля:



fb\_email

fb\_password

fb\_cookies

Для работы Facebook-парсера нужен:

либо рабочий аккаунт Facebook

либо cookies авторизованной сессии

Без авторизации Facebook обычно показывает только ограниченное число постов.



Админка

В разделе Источники для каждого источника доступны:



основные настройки

API

Telegram аккаунт

Facebook аккаунт

Это позволяет менять доступы без правок кода.



Полезные команды

Логи

Bash



docker-compose logs -f web

Перезапуск

Bash



docker-compose restart

Пересборка

Bash



docker-compose up -d --build

Проверить установленные пакеты

Bash



docker-compose exec web pip show telethon

docker-compose exec web pip show playwright

Текущий статус

SITE: готово

TG: код готов, нужен рабочий аккаунт и session

FB: код готов, нужен рабочий аккаунт/cookies

Возможные проблемы

Telegram не присылает код

Это ограничение Telegram для новых/виртуальных аккаунтов.

Решение:



подождать

использовать другой аккаунт

использовать уже прогретый аккаунт

Facebook показывает только 1 пост

Нужна авторизация через аккаунт/cookies.



Docker не видит новые зависимости

Пересобрать контейнер:



Bash



docker-compose up -d --build



Как менять аккаунты в админке

Откройте админку:

text



http://localhost:8000/admin

Перейдите в раздел Источники



Откройте нужный источник (Telegram или Facebook)



Для Telegram раскройте блок Telegram аккаунт и заполните:



Telegram API ID

Telegram API Hash

Telegram номер телефона

Telegram сессия (имя файла)

Для Facebook раскройте блок Facebook аккаунт и заполните:

Facebook Email

Facebook пароль

Facebook cookies (JSON)

Нажмите Сохранить

Важно по Telegram

Если меняется Telegram-аккаунт, нужно чтобы для него уже была создана session:



Bash



docker-compose exec web python manage.py telegram\_auth --session ИМЯ\_СЕССИИ

Например:



Bash



docker-compose exec web python manage.py telegram\_auth --session tg\_session\_1

И потом это же имя (tg\_session\_1) указывается в поле Telegram сессия в админке.



Важно по Facebook

Если меняется Facebook-аккаунт, достаточно обновить:



либо fb\_email + fb\_password

либо вставить новые fb\_cookies

Пример

Telegram

Telegram API ID: 123456

Telegram API Hash: abcdef123456

Telegram номер телефона: +1234567890

Telegram сессия: tg\_session\_1

Facebook

Facebook Email: example@mail.com

Facebook пароль: password123

Facebook cookies: \[{...}]



