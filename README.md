# Kingshot и ShotKing

[Библиотека гостевого мира для iOS](ios/README.md) прошла [проверку в симуляторе iPhone Air с iOS 26.5](https://github.com/ss1ned/kingshot-interop-notes/actions/runs/48893191340). Собраны статические ARM64-варианты для iPhone и симулятора. Для работы нужен проект с инициализированным Python. На физическом устройстве библиотека пока не тестировалась.

В репозитории есть [прототип локального сервера](offline/server.py) для части сообщений Kingshot iOS 1.14.28 и инструменты проверки. **Оригинальный клиент iPhone пока не входит в локальный мир.** На ПК проверены данные мира после входа. Игровая сессия, запуск SDK без сети и подключение iOS к серверу остаются нерешёнными.

В скомпилированной части подтверждён источник адресов. Это поле `data.ip` в ответе проверки версии. [Разбор HotFixConfig, сравнение с MSM и пример открытия гостевого профиля без сети](docs/hotfix-205.md).

Проверка на iPhone выявила остановку на 80% в авиарежиме. [Расшифровка шкалы, зависимости входа и сверка с Android](docs/startup-205.md).

## Запуск на Windows

Понадобится Python 3.10 или новее. После распаковки откройте `check.cmd` для теста на временной базе или `start.cmd` для запуска сервера. Сервис слушает только `127.0.0.1:30101` на ПК. Он не принимает подключения с iPhone. Остановка через Ctrl+C.

```console
python -m unittest discover -s tests -v
python -m offline.server --save world.sqlite3
```

Локальный профиль получает по 999 999 999 единиц пяти ресурсов. Улучшения шести зданий до уровня 30 проходят мгновенно и без списаний. Это правила эксперимента. Изменения сохраняются в SQLite. Внешние серверы и аккаунты не используются. [Как проверялись обе схемы и что ещё нужно для запуска на iPhone](docs/offline-1.14.28.md).

## Проверенные сборки

| Пакет | Версия | Сборка | Идентификатор | SDK |
| --- | --- | --- | --- | --- |
| Kingshot для iOS | 1.14.28 | 205 | `com.run.tower.defense` | Century Games SDK |
| ShotKing для iOS | 1.14.1 | 50 | `com.abc.defense` | `QNSDK.framework` 1.1.32 |

## Что известно о подключении

- В ShotKing оба конфигурационных файла QNSDK и все 42 ресурса JavaScript, HTML и CSS в `QNSDK.bundle` используют заголовок `QNE1`. Все 44 тела кратны 16 байтам. Вызов `CCCrypt` в `QNH5Crypto` указывает на AES-CBC с дополнением PKCS#7. Файлы конфигурации того же размера в Android-пакете содержат другие байты. [CommonCrypto](https://github.com/Apple-FOSS-Mirror/CommonCrypto/blob/master/CommonCrypto/CommonCryptor.h)
- `QNSdkConfigLoader` читает и расшифровывает конфигурацию из пакета, разбирает JSON и заполняет `serverBaseUrl`. Этот адрес используется при инициализации SDK. `QNDomainResolver` собирает кандидатов и обновляет адрес после успешной инициализации. SDK обслуживает вход, встроенные веб-страницы и платежи. Адрес игрового сокета Unity по этим данным остаётся неизвестным.
- В оригинальном Kingshot выбор игрового сервера прослеживается в Lua от `LoginDefine.ReleaseServer` через `LoginHelper.InitServerTab` до `ServerProxy.OnLoginServer`. Для ShotKing известен путь настройки SDK. [Первоначальное сравнение пакетов](docs/unity-game-server-discovery.md).
- В 231BattleTools описаны игровые соединения `sproto` и чат `FPNN`. Исходники декодера и сборщика TCP-потока содержат заглушки. Backend проекта принимает данные для аналитики. [231BattleTools](https://github.com/MrTheremy/231BattleTools)

## Сравнение пакетов

Для сравнения нужны два локальных IPA и Python 3.10 или новее. Скрипт читает `Info.plist` и оглавление ZIP без запуска приложений.

```console
python tools/compare_ipa_metadata.py /path/to/Kingshot.ipa /path/to/ShotKing.ipa
```
