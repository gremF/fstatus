# Factory Status (fstatus.ru)

Всё разворачивается кодом (Ansible-роли + GitLab CI). Вручную — только разовый bootstrap доступов и init/unseal Vault.

# 1.Создать ноды: 4 шт.

- fstatus-stage - приложение stage + exporters
- fstatus-prod - приложение prod + exporters + DB (MariaDB)
- fstatus-runner - GitLab Runner (сборка/деплой)
- fstatus-observability | точка входа через Traefik + мониторинг + Vault + Consul

# 2. Что cделать вручную

#### Подготовить SSH доступ на отдельной управляющей (control) ноде

Создать SSH ключи без passphrase для автоматизации, но при желании - passphrase + ssh-agent
```bash
ssh-keygen -t ed25519 -f ~/.ssh/fstatus -C "fstatus-ansible" -N "" && chmod 600 ~/.ssh/fstatus && chmod 644 ~/.ssh/fstatus.pub
```

Скопировать публичный SSH ключ на каждую ноду
```bash
# IP/порт stage-ноды
ssh-copy-id -i ~/.ssh/fstatus.pub -p <PORT_STAGE> root@<IP_STAGE>
# IP/порт prod-ноды
ssh-copy-id -i ~/.ssh/fstatus.pub -p <PORT_PROD> root@<IP_PROD>
# IP/порт runner-ноды
ssh-copy-id -i ~/.ssh/fstatus.pub -p <PORT_RUNNER> root@<IP_RUNNER>
# IP/порт observability-ноды
ssh-copy-id -i ~/.ssh/fstatus.pub -p <PORT_OBSERV> root@<IP_OBSERV>
```

# 3. Проверить доступ по ключу и `hostname`: сверить отпечаток hostname, НЕ вслепую!
```bash
for vip_pass in "<IP_STAGE>:<PORT_STAGE>" "<IP_PROD>:<PORT_PROD>" "<IP_RUNNER>:<PORT_RUNNER>" "<IP_OBSERV>:<PORT_OBSERV>"; do
  ssh -i ~/.ssh/fstatus -p "${vip_pass#*:}" "root@${vip_pass%:*}" hostname
done
```

# 4. Установить права на SSH ключ и SSH директорию на всех нодах
```bash
for vip_pass in "<IP_STAGE>:<PORT_STAGE>" "<IP_PROD>:<PORT_PROD>" "<IP_RUNNER>:<PORT_RUNNER>" "<IP_OBSERV>:<PORT_OBSERV>"; do
  ssh -i ~/.ssh/fstatus -p "${vip_pass#*:}" "root@${vip_pass%:*}" 'chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys'
done
```

# 5. Подготовить инфраструктуру в `ansible` (директория `factory-infra`) до запуска плейбука

Генерация пароля для `vault.secrets` (пишется сразу в файл)
```bash
cd factory-infra && openssl rand -base64 32 > vault.secrets && chmod 600 vault.secrets
```

Записать IP и порты от созданных нод в `inventory/inventory.ini` (хосты `fstatus-*`)


# 6. Первоначальный запуск

  - создать пользователя `fstatus`
  - прописать SSH ключ
  - добавить пользователя `fstatus` в sudo
  - отключить root SSH и парольный вход

```bash
cd factory-infra
ansible-playbook bootstrap.yml
```

После чего в файле `factory-infra/ansible.cfg` у параметра `remote_user` = **root** заменить на **fstatus**

# 7. HasiCorp Vault

Хранилище секретов. UI выключен, доступ только локальный, порт 8200 закрыт наружу.
Команды bootstrap выполнять **на ноде observability**. Приложение `factory-status` к Vault не обращается.

# После установки контейнера первичная настройка, разово.

```bash
# проверка статуса Vault (если Sealed=false - распечатан)
docker exec -it hashicorp-vault vault status

# создать мастер-ключ, делить на 5 частей (-shares), для распечатывания достаточно 3х (-threshold).
# ВНИМАНИЕ! БУДЕТ ПОКАЗАНО ТОЛЬКО РАЗ! 5 unseal-ключей и initial root token сохранить отдельно! (вне Git, password-менеджер и т.п.).
docker exec -it hashicorp-vault vault operator init -key-shares=5 -key-threshold=3 -format=json

# распечатываем: выполнить команду 3 раза с 3мя разными ключами
docker exec -it hashicorp-vault vault operator unseal <unseal_key_b64>

# логин в Vault: токен запишется в ~/.vault-token внутри контейнера
docker exec -it hashicorp-vault vault login <root_token>

# включить движок секретов KV v2 (-path=kv: префикс для путей, kv-v2: версия движка)
docker exec -it hashicorp-vault vault secrets enable -path=kv kv-v2

# записываем секреты в Vault
# пароль доступа к странице приложения (stage нода)
docker exec -it hashicorp-vault vault kv put kv/fstatus/traefik/stage username=stage password='<пароль_stage>'
# пароль доступа к странице приложения (stage нода)
docker exec -it hashicorp-vault vault kv put kv/fstatus/traefik/prod username=prod password='<пароль_prod>'
# пароль доступа к Grafana
docker exec -it hashicorp-vault vault kv put kv/fstatus/traefik/grafana admin_password='<пароль_grafana>'
# логин и пароль доступа к БД
docker exec -it hashicorp-vault vault kv put kv/fstatus/mariadb/prod db_user='fstatus' db_passwd='<пароль>'
# пароль для дашборда Traefik
docker exec -it hashicorp-vault vault kv put kv/fstatus/traefik/dashboard username=admin password='<пароль_dashboard>'

# устанавливаем политику для ansible: только чтение секретов
echo 'path "kv/data/fstatus/*" { capabilities = ["read"] }' | docker exec -i hashicorp-vault vault policy write ansible -

# создаем временный токен доступа для ansible (-policy=ansible (политика), -orphan (работает без root-токена), -ttl=720h (время жизни: 30 дней)
docker exec -it hashicorp-vault vault token create -policy=ansible -orphan -ttl=720h

# ВНИМАНИЕ! Полученный временный токен (hvs.xxxxx) положить в group_vars/observability/vault.yml через ansible vault
# observability нода: берет секреты для traefik/grafana
# prod нода: берет секреты для MariaDB/mysql_exporter через ansible delegate_to: fstatus-observability

```bash
# на управляющей (control) ноде
cd factory-infra
ansible-vault edit /group_vars/observability/vault.yml
```

# удалить ранее введенны секреты из буфер оболочки и файла с историей
```bash
history -c && cat /dev/null > ~/.bash_history
```

### Что повторять вручную и при каких условяих:
- **распечатать 3мя ключами** - после КАЖДОЙ перезагрузки сервиса docker/контейнера или перезагрузки ноды.
- **логин в Vault:** - разово после перзагрузки/пересоздания контейнера
- **исиекло время жизни токена** - по окончании TTL (30д) создать новый токен через `token create` и обновить в `xx/vault.yml`.
- **создание нового мастер-ключа НЕ повторять** - повтор невозможен без потери данных

### Адреса доступов:
приложение на stage: https://stage.fstatus.ru
приложение на prod: https://prod.fstatus.ru
Grafana (метрики всех нод и приложения): https://status.fstatus.ru



ansible-playbook site.yml -u fstatus --syntax-check
ansible-playbook site.yml -u fstatus -t vault
# 7. Основной запуск

```bash
ansible-playbook site.yml
ansible-playbook site.yml   # второй запуск — без необоснованных `changed`
```

# 8. Работа с секретами через `ansible-vault`

Пароль для расшифровки берётся автоматически из `vault.secrets

```bash
# создать новый зашифрованный файл
ansible-vault create factory-infra/group_vars/stage/vault.yml
ansible-vault create factory-infra/group_vars/prod/vault.yml
ansible-vault create factory-infra/group_vars/runner/vault.yml
ansible-vault create factory-infra/group_vars/observability/vault.yml

# отредактировать существующий
ansible-vault edit factory-infra/group_vars/stage/vault.yml

# зашифровать уже существующий открытый файл
ansible-vault encrypt factory-infra/group_vars/stage/vault.yml

# посмотреть содержимое без сохранения
ansible-vault view factory-infra/group_vars/stage/vault.yml
```
