# Лотос на своём сервере в Казахстане

Набор для работы без Render. Что поднимается:
- приложение;
- PostgreSQL 16;
- HTTPS (Caddy сам получает и продлевает сертификат);
- ночные копии базы с проверкой восстановления;
- отправка копий в зашифрованном виде во внешнее хранилище.

Всё проверено локально (`docker compose up` с доменом `localhost`):

| Проверка | Результат |
|---|---|
| HTTPS и переход с http | работает |
| Вход в демо | работает |
| Приложение ходит в базу под ролью `crm_app`, RLS на месте | да |
| Подмена `X-Real-IP` и `cf-connecting-ip` | лимиты не обходит |
| Тело 3 МБ | 413 |
| Копия и проверка восстановления | выполнены |
| Копия во внешнем хранилище | зашифрована, расшифровывается паролем |
| `restore.sh` | восстановил базу, приложение поднялось с теми же данными |

## Что нужно от вас

1. **Сервер в РК:** Ubuntu 24.04. Для старта (до ~10–20 студий) хватит 2 vCPU / 2 ГБ / 40 ГБ (PS.KZ Basic-2) с файлом подкачки и настройками памяти ниже; с запасом — 4 vCPU / 4 ГБ (Basic-3). Тариф можно поднять позже без переноса данных.
2. **Объектное хранилище S3 в РК** для копий: бакет, ключ доступа и секрет.
3. **Домен:** A-запись, например `crm.ваш-домен.kz`, указывает на IP сервера.
4. **Аккаунт мониторинга**, например healthchecks.io (бесплатно):
   - проверка «копия базы» с периодом 1 день;
   - проверка доступности сайта `https://домен/api/health`.

## Первый запуск

```bash
# на сервере, под обычным пользователем с правом на docker
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git ufw
sudo usermod -aG docker $USER            # перелогиниться
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
# только для сервера 2 ГБ: файл подкачки 2 ГБ, чтобы сборка и пики не упирались в память
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
git clone https://github.com/nurduman/lotos.git && cd lotos/deploy
cp .env.example .env
bash scripts/gen_secrets.sh >> .env       # пароли и ключи; BACKUP_PASSPHRASE сохранить ещё и в менеджере паролей
nano .env                                  # DOMAIN, DGIS_API_KEY, OFFSITE_*, HEALTHCHECK_URL; удалить пустые строки секретов сверху; для 2 ГБ — раскомментировать PG_*
docker compose up -d --build
docker compose ps                          # все сервисы Up, app — healthy
docker compose exec backup bash /scripts/backup.sh now   # первая копия и проверка восстановления
docker compose exec offsite sh /scripts/offsite.sh now   # отправка во внешнее хранилище
```

Если репозиторий закрытый, клонируйте его по deploy-ключу только для чтения или выкатывайте через GitHub Actions (ниже).

## Переезд с Render

Время работы — 1–2 часа. Сайт недоступен 15–30 минут.

1. **Заранее:** поднять сервер по разделу выше, но с пустой базой: пропустить `docker compose up`, выполнить только `cp` и `gen_secrets`. Уменьшить TTL DNS-записи до 300 с.
2. **Перенести ключ подписи входа.** Если `JWT_SECRET` в `.env` совпадёт с секретом в Render, сотрудникам не придётся входить заново.
   - Значение — в панели Render: сервис → Environment.
   - Если ключ поменять, токен Kaspi придётся ввести заново: он зашифрован этим ключом.
3. **Остановить запись на Render:** сервис → Suspend, или временно поставить `DEMO_MODE` и предупредить студии.
4. **Перенести данные:**

   ```bash
    RENDER_URL='postgresql://...External Database URL из Render...' bash scripts/import_from_render.sh
   ```

   Пробел перед командой — чтобы адрес с паролем не попал в историю команд.
5. **Проверить на сервере:** вход, заказы, клиенты, финансы. Скрипт печатает число студий и заказов — сверить с Render.
6. **Переключить домен** на новый сервер. Если студии работали по адресу `lotos-crm.onrender.com`, сообщить им новый адрес. На Render можно временно оставить страницу «мы переехали».
7. **Через неделю после переезда** удалить базу и сервис на Render и отключить `.github/workflows/keepalive.yml`.

## Обычная работа

| Что | Команда |
|---|---|
| Выкатить новую версию | GitHub → Actions → «Выкатка на сервер» → Run workflow. Перед заменой делается копия; если новая версия не поднялась, возвращается прежняя |
| Выкатить вручную | `git pull && docker compose up -d --build` |
| Журналы | `docker compose logs -f --tail 100 app` |
| Последняя копия | `docker compose exec backup cat /backups/STATUS` |
| Список копий | `docker compose exec backup ls -lh /backups` |
| Восстановить из копии | `bash scripts/restore.sh lotos-ГГГГММДД-ЧЧММ.dump` (спросит подтверждение, прежнюю базу сохранит как `crm_old_*`) |
| Обновить систему | `sudo apt-get upgrade` раз в месяц; Docker-образы — `docker compose pull && docker compose up -d` |

Секреты для выкатки из GitHub — в шапке `.github/workflows/deploy.yml`. Ключ SSH заведите отдельный, только для выкатки.

## Восстановление, если сервер потерян

1. Новый сервер: раздел «Первый запуск», без `docker compose up`.
2. В `.env` указать те же `BACKUP_PASSPHRASE` и `OFFSITE_*`.
3. Скачать и расшифровать копию:

   ```bash
   docker compose run --rm --entrypoint sh offsite -c '
     export RCLONE_CONFIG_STORE_TYPE=s3 RCLONE_CONFIG_STORE_PROVIDER=Other RCLONE_CONFIG_STORE_ENDPOINT="$OFFSITE_ENDPOINT" \
       RCLONE_CONFIG_STORE_ACCESS_KEY_ID="$OFFSITE_ACCESS_KEY" RCLONE_CONFIG_STORE_SECRET_ACCESS_KEY="$OFFSITE_SECRET_KEY" \
       RCLONE_CONFIG_SAFE_TYPE=crypt RCLONE_CONFIG_SAFE_REMOTE="store:$OFFSITE_BUCKET/lotos" \
       RCLONE_CONFIG_SAFE_PASSWORD=$(rclone obscure "$BACKUP_PASSPHRASE");
     rclone ls safe:db; rclone copy safe:db /tmp/r --include "lotos-*.dump" --max-age 2d && ls -l /tmp/r'
   ```

   Удобнее смонтировать папку: добавить `-v $PWD/restore:/tmp/r`.
4. `docker compose up -d db backup`, затем `bash scripts/restore.sh restore/lotos-....dump`, затем `docker compose up -d`.

**Без `BACKUP_PASSPHRASE` копии из внешнего хранилища не расшифровать** — храните его вне сервера.

## Что где

| Файл | Зачем |
|---|---|
| `docker-compose.yml` | сервисы: db, app, caddy, backup, offsite |
| `Caddyfile` | HTTPS, предел размера запроса 2 МБ, настоящий IP клиента в `X-Real-IP` |
| `backup/backup.sh` | ночная копия, проверка восстановления, архив фото, чистка старых копий |
| `backup/offsite.sh` | шифрование и отправка копий, удаление старых, сигнал мониторингу |
| `scripts/gen_secrets.sh` | генерация паролей и ключей |
| `scripts/import_from_render.sh` | перенос данных с Render |
| `scripts/restore.sh` | восстановление из копии |
| `../.github/workflows/deploy.yml` | выкатка из GitHub |
