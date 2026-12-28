[English](README.md) | [Русский](README.ru.md)

<table>
  <tr>
    <td valign="top">
      <h1>Tona</h1>
      <p><strong>Radio Without Boundaries</strong> - Self-hosted веб-плеер интернет-радио. Поддержка M3U/PLS, собственных папок и потоков (вкл. HLS), дедупликация по URL, ICY-теги, серверный поиск с ленивой подгрузкой, синхронизируемое избранное с шерингом и RBAC.</p>
    </td>
    <td align="right" valign="top">
      <img src="frontend/public/icon-192.png" alt="Tona" width="96">
    </td>
  </tr>
</table>

<img width="1344" height="728" alt="screenshot" src="https://github.com/user-attachments/assets/ebc6e7c9-fc34-4872-b296-cef3bcbf5bf2" />

## Запуск (Docker)


```shell
cp env.example .env
docker compose up -d --build
docker compose logs tona # первичный пароль админа (смена при первом входе)
```

Доступен на `http://localhost:8000`.

## HTTPS

Встроенный TLS (укажите `DOMAIN` в `.env`, порты 80/443 должны быть открыты):


```shell
docker compose -f compose.yaml -f compose.https.yaml up -d --build
```

**За reverse proxy:** Задайте `COOKIE_SECURE=true` и `FORWARDED_ALLOW_IPS=<proxy_ip>` (IP можно посмотреть в `docker compose logs tona`). Прокси обязан передавать `X-Forwarded-For` и `X-Forwarded-Proto`. Не ставьте `*`, если порт `8000` торчит наружу (защита от спуфинга IP и обхода rate-limit).


## Роли

|Роль|Прослушивание|Плейлисты и папки|Пользователи|
|---|---|---|---|
|Слушатель|да|нет|нет|
|Редактор|да|да|нет|
|Админ|да|да|да|

Сброс пароля админа:

```shell
docker compose exec tona python -m app.manage reset-password admin
```

## Локализация

Скопируйте `frontend/src/locales/en.json` в `<lang>.json`, переведите значения и пересоберите проект — язык подхватится автоматически. API возвращает `code` ошибки и `detail` на английском; клиент переводит по коду.

## Безопасность

- Хеши паролей `scrypt`; сессионные cookie `HttpOnly`, `SameSite=Strict` (TTL 30 дней).
    
- Rate-limit на вход, CSRF, CSP и базовые заголовки безопасности.
    
- Смена/сброс пароля и блокировка отзывают активные сессии.
    
- Редакторы имеют доступ к LAN-адресам (для локальных потоков) - выдавайте роль с осторожностью.
    
- Без прокси браузер тянет потоки напрямую.
    

## Сборка без Docker (Python 3.12+, Node 22+)

Bash

```shell
cd frontend && npm ci && npm run build
cd ../backend && python -m venv .venv && . .venv/bin/activate # Win: .venv\Scripts\activate
pip install -r requirements.txt && uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Переменные окружения


| Переменная | Значение | Описание |
|---|---|---|
| `PORT` | `8000` | Порт, на котором запускается приложение |
| `ADMIN_USERNAME` | `admin` | Имя первого администратора (создаётся, только пока нет пользователей) |
| `ADMIN_PASSWORD` | *(пусто)* | Пароль администратора. При пустом значении генерируется случайный и выводится в лог |
| `COOKIE_SECURE` | `false` | `true`, если сайт открывается только по HTTPS |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | IP собственного reverse proxy в представлении контейнера (см. «Own reverse proxy» в README) |
| `DOMAIN` | *(пусто)* | Домен для `compose.https.yaml` |
| `DEFAULT_PLAYLIST_URL` | *(пусто)* | Плейлист, добавляемый при самом первом запуске (опционально) |
| `REFRESH_MINUTES` | `30` | Интервал обновления (в минутах) |
| `PROXY_STREAMS` | `true` | Проксирование потоков |

## Языки

Встроенные языки интерфейса:

| Язык | Файл | Статус |
|---|---|---|
| English (по умолчанию) | `en.json` | оригинал |
| Deutsch | `de.json` | машинный перевод |
| Español | `es.json` | машинный перевод |
| Français | `fr.json` | машинный перевод |
| Italiano | `it.json` | машинный перевод |
| 日本語 | `ja.json` | машинный перевод |
| 한국어 | `ko.json` | машинный перевод |
| Nederlands | `nl.json` | машинный перевод |
| Polski | `pl.json` | машинный перевод |
| Português (Brasil) | `pt-BR.json` | машинный перевод |
| Русский | `ru.json` | машинный перевод |
| Türkçe | `tr.json` | машинный перевод |
| 简体中文 | `zh-CN.json` | машинный перевод |

> **Примечание:** английский - исходный язык и язык по умолчанию. Все остальные переводы выполнены с помощью **Google Translate** и могут содержать неточности.

***

**Заметки:** Названия треков требуют ICY-метаданных. HLS не проксируется.
Для PWA нужен HTTPS или `localhost`. Лимит - 2000 станций на плейлист.
