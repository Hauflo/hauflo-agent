# Security policy / Политика безопасности

## Reporting a vulnerability

Please report security problems **privately**, not in a public issue:

- email **support@hauflo.com** (international) or **support@hauflo.ru** (Russia), subject starting with `SECURITY`;
- say what you found, how to reproduce it, and which agent version (`Settings → Devices & services → Hauflo`);
- you get an acknowledgement within **3 working days** and a status update at least every **14 days** until it is fixed.

We ask for coordinated disclosure: please give us a reasonable time to ship a fix before publishing details. We do not
take legal action against good-faith research that avoids other people's data and stops at proof of the problem.

Machine-readable contact: `/.well-known/security.txt` on app.hauflo.com and hauflo.com.

## Scope

The Hauflo agent (this repository: the Home Assistant integration, its dashboard cards and icons) and the Hauflo service
it talks to. Out of scope: Home Assistant itself, KNX hardware, third-party integrations.

## Trust model

The agent opens one outgoing connection to Hauflo; nothing listens on the home network and Hauflo keeps no Home Assistant
token. Hauflo's requests run as the agent's system user **with administrator rights** (the commands it needs are
admin-only in Home Assistant); it has no password, can't sign in and is removed with the integration. Every request is
checked inside Home Assistant before it runs: against the one list
[`custom_components/hauflo/tunnel.json`](custom_components/hauflo/tunnel.json) (anything not named is refused), then by
ownership — Hauflo changes only what it made (`policy/`) — and by the owner's switch **Allow Hauflo to change this site's
setup** (off: only reads and the alarm settings pass). A way around any of the three is a vulnerability: please report it.

## Supported versions

Security fixes go into the latest released agent version; the agent updates through the Home Assistant Marketplace (HACS before HA 2026.11). Older versions are not patched.

## Сообщение об уязвимости

Сообщайте о проблемах безопасности **приватно**, не в публичных issue: на **support@hauflo.ru** (Россия) или
**support@hauflo.com**, тема письма начинается с `SECURITY`. Опишите находку, шаги воспроизведения и версию агента.
Подтверждение — в течение 3 рабочих дней, статус — не реже раза в 14 дней до исправления. Просим согласовывать
раскрытие: дайте время выпустить исправление.

Модель доверия: запросы Hauflo выполняются от системного пользователя агента **с правами администратора** (нужные команды
в Home Assistant доступны только администратору); пароля у него нет, войти им нельзя, он удаляется вместе с интеграцией.
Каждый запрос проверяется внутри Home Assistant: по списку `custom_components/hauflo/tunnel.json`, по владению (Hauflo
меняет только созданное им) и выключателем владельца. Обход любой из трёх проверок — уязвимость, сообщите о нём.
