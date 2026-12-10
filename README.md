# Kingshot и ShotKing

Заметки о структуре iOS-пакетов и инструмент для воспроизводимого сравнения их метаданных. Сервер игры в этом репозитории отсутствует.

## Проверенные сборки

| Пакет | Версия | Сборка | Идентификатор | SDK |
| --- | --- | --- | --- | --- |
| Kingshot для iOS | 1.14.28 | 205 | `com.run.tower.defense` | Century Games SDK |
| ShotKing для iOS | 1.14.1 | 50 | `com.abc.defense` | `QNSDK.framework` 1.1.32 |

## Что известно о подключении

- В ShotKing оба конфигурационных файла QNSDK и все 42 ресурса JavaScript, HTML и CSS в `QNSDK.bundle` используют заголовок `QNE1`. Все 44 тела кратны 16 байтам. Вызов `CCCrypt` в `QNH5Crypto` указывает на AES-CBC с дополнением PKCS#7. Файлы конфигурации того же размера в Android-пакете содержат другие байты. [CommonCrypto](https://github.com/Apple-FOSS-Mirror/CommonCrypto/blob/master/CommonCrypto/CommonCryptor.h)
- `QNSdkConfigLoader` читает и расшифровывает конфигурацию из пакета, разбирает JSON и заполняет `serverBaseUrl`. Этот адрес используется при инициализации SDK. `QNDomainResolver` собирает кандидатов и обновляет адрес после успешной инициализации. SDK обслуживает вход, встроенные веб-страницы и платежи. Адрес игрового сокета Unity по этим данным остаётся неизвестным.
- В Kingshot 1.14.28 нет `QNSDK.framework`. Двоичные значения `umbra_gateway` присутствуют в `ddCommon.json`. Совместимость `QNE1` с этим конфигом и штатная настройка произвольного адреса для локального сервера остаются неподтверждёнными.
- В 231BattleTools описаны игровые соединения `sproto` и чат `FPNN`. Исходники декодера и сборщика TCP-потока содержат заглушки. Backend проекта принимает данные для аналитики. [231BattleTools](https://github.com/MrTheremy/231BattleTools)

## Сравнение пакетов

Для сравнения нужны два локальных IPA и Python 3.10 или новее. Скрипт читает `Info.plist` и оглавление ZIP без запуска приложений.

```console
python tools/compare_ipa_metadata.py /path/to/Kingshot.ipa /path/to/ShotKing.ipa
```
