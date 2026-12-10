# Откуда Unity получает адрес игрового сервера

Проверены ShotKing iOS 1.14.1 (50), `com.abc.defense`, и Kingshot iOS 1.14.28 (205), `com.run.tower.defense`. Сопоставлены зависимости Mach-O, доступные имена классов Unity, нативный путь входа ShotKing и назначения соединений при отдельных запусках двух приложений на iPhone.

## ShotKing 1.14.1

- `UnityFramework` загружает `QNSDK.framework` и ссылается на `QNApiFactory`. В `UnityFramework` есть маркер `SFSdkUnityWrapper`.
- `QNSdkConfigLoader` читает `qnsdk_config.json` из ресурсов SDK, расшифровывает контейнер `QNE1` и заполняет `serverBaseUrl`. `QNApiFactory.requestSdkInitInternal:` использует этот адрес для построения списка кандидатов SDK. После успешной инициализации `QNDomainResolver` может заменить его рабочим адресом.
- `QNSDKBridge.onLoginSuccess:` собирает результат входа и передаёт его в `QNApiFactory.dispatchLoginResult:`. Этот метод вызывает зарегистрированный `loginCallback`. В результате входа обнаружено поле `extraParam`. Среди присваиваний результата отдельного поля адреса сервера не найдено. Содержимое `extraParam` и использование этого поля в Unity не подтверждены.
- До входа в аккаунт новый процесс ShotKing открыл три TCP-соединения на порт 443. Соединение на игровой порт 30101 в этом сеансе не наблюдалось.

## Kingshot 1.14.28

- В `UnityFramework` обнаружены `CenturyGameSdkUnityWrapper`, `CenturyGameSdk` и нативные символы LuaSocket и sproto. Зависимости от `QNSDK.framework` в этой сборке нет.
- Во время запуска зафиксирована исходящая попытка TCP-соединения на порт 30101. UUID исполняемого файла процесса совпал с UUID в локальной IPA Kingshot 1.14.28. Номер порта совпадает с портом игрового обмена, указанным в 231BattleTools. Содержимое соединения для этой проверки не анализировалось. [231BattleTools](https://github.com/MrTheremy/231BattleTools#protocol-facts)
- В обеих сборках присутствуют `GameConfig`, `GameConfigWrap`, `LuaLoader` и ресурсы `SettingsLoginServerRoutePanel`. Стандартный Unity-ридер вернул `LZ4BlockError` при открытии панели и 64-битного Lua-пакета в обеих IPA. Заголовки таблиц IL2CPP также не распознаны как стандартные. По доступным данным нельзя проследить вызов от результата SDK до создания игрового сокета.

## Итог

У ShotKing подтверждён источник адреса **для инициализации SDK**. Источник адреса **игрового соединения Unity** остаётся неизвестным. Оба клиента имеют сходные элементы запуска Unity и Lua, но используют разные SDK входа. Перенос настройки `serverBaseUrl` в Kingshot 1.14.28 и наличие штатного способа указать локальный IP не подтверждены.
