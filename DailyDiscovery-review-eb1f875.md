# Daily Discovery Navidrome — повторная проверка

[jeiwan10/DailyDiscoveryNavidrome · main · eb1f875](https://github.com/jeiwan10/DailyDiscoveryNavidrome/tree/eb1f8756185fd641cc8cec07f9f856ae019a5c9d) • 20 декабря 2026, 14:17 UTC

**Вывод. До исправления пунктов 1–5 не рекомендуется запускать установку или ротацию на единственной копии медиатеки.** Установщик предлагает проверку с ответом «да» по умолчанию. Выберите **n**. В этой ревизии `--dry-run` может удалить файлы и изменить плейлисты. Для просмотра локального состояния предусмотрен отдельный режим `--check`.

Проверены непосредственно файлы этой ревизии, README, русская документация, пример конфигурации и сценарий сборки. Архив GitHub сверён с распакованным исходником. Промежуточные RC не использовались как база. Изменения в проект не вносились.

**Воспроизведено** означает, что сценарий проверен на отдельной копии с временными данными. Внешние API, загрузчик и системные операции при необходимости заменены имитацией. **По коду** означает вывод из конкретной ветки программы, без запуска на сервере. Для каждого пункта приведена минимальная граница исправления.

## 1. В первую очередь

### 1. Проверка выполняет реальную ротацию — воспроизведено

[daily_discovery.py 999–1034](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L999-L1034) · [daily_discovery.py 850–862](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L850-L862) · [install.sh 1789–1793](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1789-L1793) · [install.sh 1847–1850](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1847-L1850) · [i18n.py 109](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/i18n.py#L109-L109)

Флаг меняет только dry_run_download. До проверки этого значения вызывается обработка файлов, а после подбора выполняются синхронизация и запись JSON. В тесте при RETENTION_DAYS=30 время было сдвинуто на 40 дней. После сообщения «только проверки, без записи и удаления» программа удалила временный test.flac. Подмена Navidrome зарегистрировала startScan и два updatePlaylist. На диске появился файл состояния.

**Исправление.** Завершать диагностическую ветку до обработки файлов и записи состояния. Не вызывать обновление токенов и сканирование. Не скрывать сбой проверки через `|| true`. Если нужен запуск с записью списков без загрузки файлов, обозначить его отдельным явным режимом. Проверить, что оба входа в --dry-run оставляют музыку, сессии, плейлисты и рабочие JSON без изменений.

### 2. Пустой результат стирает рабочий плейлист — воспроизведено

[daily_discovery.py 376–398](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L376-L398) · [daily_discovery.py 425–443](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L425-L443) · [daily_discovery.py 1025–1034](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L1025-L1034)

При передаче пустого списка для существующего плейлиста с одной песней получен запрос songIndexToRemove=0 и сообщение об успешном обновлении до нуля. Сценарий достижим при инициализации трёх списков из маленькой библиотеки с общей дедупликацией. При ошибке второй пачки прежнее содержимое уже утрачено. При одинаковых именах словарь оставляет последний ID.

**Исправление.** Отбрасывать пустой результат до get_or_create_playlist_id. При неоднозначности сверять сохранённый ID или пропускать запись. Сохранять исходную последовательность ID до очистки. После записи перечитать список и проверить порядок, количество и ID. При сбое показать результат восстановления. Обновлять last_updated только после проверки. Отдельно проверить сбой на второй порции из 50 песен. Не менять без согласования поведение коротких непустых списков.

### 3. Ошибка проверки воспроизведения считается отсутствием слушателей — воспроизведено

[daily_discovery.py 405–423](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L405-L423) · [daily_discovery.py 525–559](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L525-L559) · [daily_discovery.py 982–1033](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L982-L1033)

Таймаут getNowPlaying возвращает пустое множество. При --init или отсутствии одного из трёх списков выбор возвращает все цели до проверки занятости. В обычном режиме между проверкой и записью может пройти весь цикл загрузки. Обработка файлов идёт ещё до проверки воспроизведения.

**Исправление.** Различать пустой ответ и недоступность API. Не выполнять необратимые действия при неизвестном статусе. Исключить играющие треки из очистки. Повторить проверку конкретного списка перед записью, включая инициализацию. Проверить начало воспроизведения в середине подбора.

### 4. Недельная ротация на стандартном Debian cron может не стартовать — по коду и правилам cron

[install.sh 1734–1742](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1734-L1742) · [install.sh 1832–1838](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1832-L1838)

В строке задания есть `RANDOM * 4 % …`. В [Debian crontab(5)](https://manpages.debian.org/bookworm/cron/crontab.5.en.html) первый неэкранированный процент завершает командную часть. Оболочке достаётся незавершённое арифметическое выражение. Дополнительно стандартный /bin/sh не гарантирует RANDOM, а нулевой предел даёт деление по модулю нуля. Пакет cron в списке установки Debian отсутствует. Таймер прогрева MusicBrainz не запускает ротацию.

**Исправление.** Вынести вычисление задержки из строки crontab в существующий Python-процесс или отдельный вызов оболочки с определённой семантикой. Обрабатывать ноль как отсутствие задержки. Проверять наличие crontab и активность планировщика. Сохранить вторник 04:00 и текущий диапазон задержки. Проверить именно запуск через cron в тестовой среде.

### 5. Обновление и удаление затрагивают чужие задания — по коду

[install.sh 660–674](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L660-L674) · [install.sh 1736–1754](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1736-L1754)

Фильтр удаляет любую строку с daily_discovery.py либо cron.log. Например, независимое задание резервного копирования с выводом в /var/log/cron.log исчезнет. При ошибке чтения основной таблицы установка всё равно пытается записать новую из одной строки. При удалении приложения каталог APP_DIR стирается целиком. Если внутри находится музыкальная папка, обещание «музыка останется» не выполняется.

**Исправление.** Удалять только точную строку своего проекта, хранить копию прежней таблицы. Различать отсутствие таблицы и ошибку чтения. Перед удалением проверять пересечение канонических путей приложения и музыки, включая отдельные каталоги назначения. Проверить повторное обновление на таблице с чужими заданиями и отказ чтения.

### 6. Занятую блокировку можно потерять через час — воспроизведено

[daily_discovery.py 172–258](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L172-L258) · [mb_prefetch.py 68–127](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/mb_prefetch.py#L68-L127) · [web_panel.py 144–205](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L144-L205)

В тесте один исполнитель удерживал flock. После имитации возраста файла более 3600 секунд второй исполнитель удалил имя файла, создал новый файл и тоже получил блокировку. Оба контекстных менеджера вернули True. Есть также промежуток между освобождением и удалением файла. Веб-панель может удалить его при проверке.

**Исправление.** Использовать постоянный файл блокировки, не удалять его при нормальном завершении или по возрасту. Владение определять результатом flock, PID и возраст оставить для диагностики. Проверить двумя процессами, включая живую задачу старше часа. По истечении 300 секунд ожидания ротация сейчас выходит без ошибки. Отдельно обозначать такой пропуск в диагностике.

### 7. Граница прав между установщиком и службой нарушена — по коду

[install.sh 418–447](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L418-L447) · [install.sh 558–585](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L558-L585) · [install.sh 1524–1534](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1524-L1534) · [install.sh 1789–1792](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1789-L1792)

Служба может записывать .env. Функция load_env_safe принимает любое синтаксически допустимое имя переменной и устанавливает его в текущий Bash с экспортом. При следующем запуске установщика от root это касается и его собственных управляющих переменных и путей. При отсутствии navidrome и www-data мастер предлагает root. Установочный --dry-run запускает Python от текущего пользователя, поэтому после sudo рабочие файлы могут сменить владельца.

**Исправление.** Читать явно разрешённые параметры в отдельную структуру и проверять пути перед привилегированными действиями. Не импортировать из .env параметры работы самого установщика. Отказаться от автоматического выбора UID 0. Выполнять прикладные операции под выбранной служебной учётной записью.

## 2. Подбор музыки и сохранность библиотеки

### 8. Число скачиваний превышает оставшиеся места, фильтры обходятся после скана — воспроизведено

[daily_discovery.py 891–979](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L891-L979)

При TOTAL_TRACKS=4 на два места рекомендаций пришлось шесть успешных вызовов подменённого загрузчика. Глобальный лимит 20 при этом не превышался. До скана в new_ids учитываются только найденные локально песни. После скана программа повторно перебирает все shuffled_recs. В отдельном сценарии в итог попали два ID, из которых один уже использовался в другом списке, а второй принадлежал исполнителю с достигнутым лимитом.

**Исправление.** Запоминать конкретные успешно загруженные рекомендации. До скана учитывать их как занятые места. После скана сопоставлять только их и проверять число фактически полученных ID. Не учитывать ожидающие записи дважды. При недоступном ID добирать локальные треки. Проверить 55 локальных совпадений плюс 20 новых и общий лимит на три списка.

### 9. Таймаут TIDAL записывает песню в постоянный чёрный список — воспроизведено

[daily_discovery.py 768–792](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L768-L792) · [daily_discovery.py 805–856](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L805-L856) · [daily_discovery.py 936–948](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L936-L948)

При имитации сетевого таймаута код сообщил «Not found on TIDAL» и добавил нормализованное название в blacklist. Сетевой сбой также не учитывается в последовательности ошибок загрузчика. При постоянной недоступности API можно потерять значительную часть рекомендаций за один проход.

**Исправление.** Разделить подтверждённый пустой результат, ошибку авторизации и временную ошибку сети. Изменять blacklist только после достоверного отсутствия песни. Сохранить запасной поиск по исполнителю и названию. Старые записи автоматически не удалять.

### 10. Очистка не проверяет конечный путь и коллизии имён — по коду

[daily_discovery.py 472–498](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L472-L498) · [daily_discovery.py 525–555](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L525-L555)

Проверка строкового префикса пути из API недостаточна для подтверждения реального расположения файла. Отсутствует проверка положительного срока хранения. Для одинаковых имён используется один суффикс с точностью до секунды, причём now один на весь проход. Третий одноимённый файл может заменить второй.

**Исправление.** Перед изменением проверять границы реальных каталогов, симлинки, тип файла и RETENTION_DAYS > 0. При конфликте выбирать действительно свободное имя. Сохранить текущий отсчёт от st_ctime и прямое удаление без корзины.

### 11. Обход библиотеки неполный — по коду

[daily_discovery.py 472–505](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L472-L505) · [daily_discovery.py 950–962](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L950-L962)

Семь запросов search3 с лимитом 1000 без смещения не гарантируют, что в ответ попадут все треки DailyDiscovery. Ожидание ровно SCAN_WAIT_SEC не подтверждает завершение индексации. Следствия — пропущенные лайки и загруженные файлы, отсутствующие в плейлисте.

**Исправление.** Проверить постраничный обход именно на используемой версии Navidrome. Прекращать обработку при повторе страницы и явно указывать неполный результат. Если сервер поддерживает статус скана, использовать его с ограниченным ожиданием. Измерить число запросов на большой библиотеке, особенно на слабом сервере.

### 12. Нормализация теряет названия на других языках — по коду

[daily_discovery.py 280–284](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L280-L284) · [daily_discovery.py 905–920](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L905-L920)

Белый список символов оставляет только латиницу ASCII, русские буквы и цифры. Для полностью японского исполнителя и названия может получиться пустой ключ. Рекомендация отбрасывается, несколько локальных песен сводятся к одному ключу.

**Исправление.** Сохранять буквы и цифры Unicode. Если ключ пуст, для локального трека использовать ID. Перед изменением проверить совместимость со старым blacklist.

## 3. MusicBrainz и диагностика

### 13. Ложный отчёт об актуальности кэша и потеря очереди — воспроизведено

[mb_prefetch.py 202–244](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/mb_prefetch.py#L202-L244) · [mb_prefetch.py 246–316](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/mb_prefetch.py#L246-L316)

При недоступном ListenBrainz и пустой очереди сразу после ошибки выводится «Cache is up to date». Во втором тесте один MBID получил три таймаута MusicBrainz. Добавлено ноль записей, очередь после завершения пуста. Такой MBID может вернуться с будущими рекомендациями, но не сохраняется для повтора. Отдельная ветка глобальной 503 сохраняет остаток, однако рассчитанный Retry-After не используется внешним циклом повторов.

**Исправление.** Разделить недоступность источника, успешный пустой ответ и отсутствие новых MBID. Возвращать временные ошибки в очередь. Сохранять уже обработанные результаты. В итоговой строке показывать добавлено, всего, осталось и причину остановки.

**Что уже работает.** В этой ревизии прогрев выводит сообщения в stdout и файл. В опубликованном daily_discovery.log есть завершение с 6 добавленными записями, итогом 78 и отложенными 72 MBID. Это пример из репозитория, он не показывает текущее состояние сервера. При MB_CACHE_ONLY=1 автоподбор использует только записи, уже разрешённые в кэше. Нулевая доля новых треков при пустом кэше сама по себе не подтверждает ошибку загрузчика.

### 14. Повреждённый JSON принимается за начальное состояние — по коду

[daily_discovery.py 308–359](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L308-L359) · [mb_prefetch.py 142–169](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/mb_prefetch.py#L142-L169)

Атомарная запись реализована, но ошибка чтения существующего состояния, чёрного списка или очереди приводит к пустой структуре. Последующая запись может затереть данные, пригодные для восстановления.

**Исправление.** Различать первый запуск и ошибку чтения. При повреждении сохранять исходный файл и сообщать его путь. Не перезаписывать его пустой структурой.

## 4. Установка, обновление и авторизация

### 15. Повторная настройка из установленного каталога завершается ошибкой — воспроизведено

[install.sh 1507–1515](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1507-L1515) · [install.sh 1774–1777](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1774-L1777) · [install.sh 1872–1879](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1872-L1879)

Итоговая подсказка рекомендует /opt/daily_discovery/install.sh --reconfigure. При совпадении SRC_DIR и APP_DIR программа копирует i18n.py на самого себя. В изолированном тесте cp вернул ошибку. Из-за set -e выполнение прекращается. К этому моменту collect_env уже мог записать новые настройки и изменить Nginx, а служба ещё не перезапущена.

**Исправление.** Пропускать копирование одного и того же файла. В режиме перенастройки отдельно применять права и обновление служб. Проверить запуск из каталога исходников и из установленной копии.

### 16. Переключение языка перезаписывается старым значением — воспроизведено

[install.sh 493–508](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L493-L508) · [install.sh 1816–1829](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1816-L1829) · [i18n.py 4](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/i18n.py#L4-L4) · [index.html 305–316](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/index.html#L305-L316) · [index.html 383–391](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/index.html#L383-L391)

При сохранённом en после выбора ru повторное чтение .env восстанавливает en. Повтор последовательности из --lang дал UI_LANG="en". Перезапуск службы скрывает ошибку через || true. README заявляет семь языков, в CLI, Python и веб-странице поддерживаются два. Панель получает default_lang, но не использует его.

**Исправление.** Сначала загрузить конфиг, затем применить явный аргумент. При --lang не задавать лишний вопрос. Проверить сохранённое значение после перезапуска. Согласовать список языков с документацией. Учитывать серверный язык при отсутствии подходящего пользовательского выбора.

### 17. Обновление сессии может вернуть старую авторизацию — воспроизведено на двух тестовых JSON

[install.sh 780–796](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L780-L796) · [install.sh 852–872](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L852-L872) · [install.sh 960–980](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L960-L980) · [install.sh 1007–1028](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1007-L1028) · [daily_discovery.py 656–669](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L656-L669)

check_yadal_sessions выбирает первый непустой файл, начиная с config/yadal, и копирует его в остальные профили. В тесте старая версия из config заменила более новую в config_single. Код возврата PKCE игнорируется, поэтому присутствие старого файла может быть принято за успех нового входа. При этом Python сначала ищет сессию в config_single. Отдельный список TIDAL_SESSION_FILES существует, но интерактивная синхронизация одной сессии не обновляет произвольные файлы из этого списка.

**Исправление.** Разделить проверку наличия и копирование. Обновлять только после успешной авторизации из подтверждённого нового файла. При ошибке сохранять прежнюю рабочую сессию. Проверить разные аккаунты в профилях и ручное обновление одного из них.

### 18. Путь к yadal и пути с пробелами — воспроизведено

[install.sh 1625–1628](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1625-L1628) · [daily_discovery.py 140–142](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L140-L142) · [daily_discovery.py 845–847](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L845-L847) · [daily_discovery.py 872](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L872-L872) · [web_panel.py 345](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L345-L345)

При YADAL_BIN=/opt/music/yadal штатный шаблон автоподбора продолжил вызывать /usr/local/bin/yadal. Каталог «two words» превратился в два аргумента. В панели используется YADAL_BIN напрямую. Поэтому ручная загрузка может работать при неисправном автоподборе.

**Исправление.** Для обоих стандартных шаблонов использовать выбранный бинарник. Сначала разбить шаблон на аргументы, затем подставлять значения внутрь каждого аргумента. Сохранить явно заданные команды. Проверить варианты с сессией и без неё.

### 19. Редактор шаблонов может записать невалидный TOML — воспроизведено

[install.sh 1189–1203](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1189-L1203) · [install.sh 1256–1288](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1256-L1288)

После сохранения шаблона с апострофом стандартный tomllib отклонил файл на строке 3. Для существующего файла удвоение апострофа также не является корректным экранированием TOML. Замена через регулярное выражение не добавляет отсутствующий ключ и не ограничена секцией download.

**Исправление.** Кодировать значение по правилам TOML, проверять результат до замены исходника. Менять только два поля секции download. Проверить сохранность пользовательских тегов и max_parallel.

### 20. Генерируемый Nginx-фрагмент зависит от необъявленных зон — по коду

[install.sh 1327–1384](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1327-L1384) · [install.sh 1401–1475](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1401-L1475) · [install.sh 1489–1504](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1489-L1504) · [install.sh 1637–1639](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1637-L1639)

В шаблоне используются discovery_auth и discovery_conn. Объявлений limit_req_zone и limit_conn_zone в проекте нет. Без внешней настройки зон фрагмент не проходит проверку. Минимальный пример в русской документации отличается от вывода установщика. Дополнительно sub_filter помещён на уровне server и может менять другие HTML-страницы этого хоста.

При выборе одного сайта ранее отмеченный фрагмент удаляется из всего файла. Неверный номер заменяется единицей. Пароль записывается до согласия на автоматическую настройку, а откат восстанавливает только файл сайта. Для нового файла паролей выставляется 0640, группа рабочего процесса не назначается. При обычном root:root и непривилегированном Nginx файл может быть недоступен.

**Исправление.** Проверять наличие зон до изменения, показать необходимые объявления для http. Заменять только участок выбранного server. При неверном индексе повторить вопрос. Проверить чтение файла паролей рабочим пользователем, сохранять и восстанавливать его вместе с конфигом. Проверить приложение через реальный HTTPS-префикс.

Справка Nginx — [limit_req_zone](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html#limit_req_zone), [limit_conn_zone](https://nginx.org/en/docs/http/ngx_http_limit_conn_module.html#limit_conn_zone).

### 21. Пароли и токены — по коду

[install.sh 706–716](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L706-L716) · [install.sh 754–762](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L754-L762) · [install.sh 1327–1339](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1327-L1339) · [web_panel.py 46–47](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L46-L47) · [daily_discovery.py 115–116](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L115-L116)

Проверка Navidrome передаёт пароль в GET-параметре и аргументе curl. Токен ListenBrainz находится в аргументе заголовка. htpasswd запускается с -bB. При пустом WEB_PASS панель подставляет известное значение changeme. Это не доказывает наличие внешнего доступа к серверу, который слушает loopback.

**Исправление.** Требовать явные непустые учётные данные. Использовать механизм авторизации Navidrome, уже применённый в приложении. Передавать секреты вне аргументов процессов и URL. Для htpasswd использовать stdin. Не выводить необработанные ответы авторизации в лог. См. [Apache htpasswd](https://httpd.apache.org/docs/2.4/programs/htpasswd.html#security).

## 5. Панель и Nextcloud

### 22. Заданные пути Nextcloud игнорируются — воспроизведено

[install.sh 1587–1601](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1587-L1601) · [install.sh 1628](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/install.sh#L1628-L1628) · [daily_discovery.py 556–559](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L556-L559) · [daily_discovery.py 951](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/daily_discovery.py#L951-L951) · [web_panel.py 337–342](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L337-L342) · [web_panel.py 372–395](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L372-L395)

Мастер сохраняет NC_PATH_MUSIC, NC_PATH_DISCOVERY, NC_PATH_VARIOUS, NC_PATH_VARIOUS_ALBUMS. Python их не читает. При заданном acct/files/audio ручной вызов передал стандартный путь пользователя files/music. Отказ сканирования не помешал сообщению о завершении.

**Исправление.** Читать все четыре настройки в ручной и автоматической ветках. Стандартный путь использовать только при пустом значении. Различать сохранение музыки и успешное обновление индекса.

### 23. Ошибка фонового задания не отражается в статусе — воспроизведено

[web_panel.py 292–376](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L292-L376) · [web_panel.py 463–485](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/web_panel.py#L463-L485) · [index.html 432–444](https://github.com/jeiwan10/DailyDiscoveryNavidrome/blob/eb1f8756185fd641cc8cec07f9f856ae019a5c9d/index.html#L432-L444)

При коде возврата 1 дочернего процесса программа записала обычное Finished daily_discovery. После TimeoutExpired загрузчика статус ZIP остался running. Обработчик фонового потока сбрасывает общий индикатор, но не завершает конкретное задание. При 404 страница продолжает опрашивать исчезнувшее задание. После выдачи ZIP удаляется каталог, но запись ready сохраняется.

**Исправление.** Проверять returncode. Завершать каждое задание при любом исключении, удалять собственные временные файлы и синхронизировать статус с наличием архива. Прекращать опрос при 404. Проверить прерывание передачи и перезапуск панели.

## Что подтверждено отдельно

- Bash проходит bash -n, четыре файла Python компилируются, встроенный JavaScript проходит node --check. Синтаксические проверки не подтверждают работоспособность сервисов.
- На момент проверки GitHub API возвращал релиз yadal-683d16b6bd88-r1 с обоими архивами. Запрос HEAD для amd64 через releases/latest/download завершился HTTP 200. Прежнюю ошибку 404 на этой ревизии не воспроизвёл. Бинарники не запускались.
- Веб-панель передаёт X-Discovery-Request, однако middleware его не проверяет. Если заголовок задуман как обязательный, проверку необходимо согласовать со сторонними клиентами. Работоспособность POST за конкретным прокси отдельно не проверялась.
- Реальные Nginx, cron, systemd, Navidrome, Nextcloud, TIDAL и аккаунты владельца не изменялись. Установка на чистом сервере не проводилась.

## Дополнительные предложения без изменения функционала

1. В конце подбора выводить фактические числа локальных песен, известных рекомендаций, загрузок, найденных после скана ID и локального добора. Так можно объяснить результат 150/150 при лимите 20 загрузок.
2. В --check показывать размер кэша в записях, остаток очереди и время следующей попытки из фактических MB_CACHE_FILE и RETRY_QUEUE_FILE. Проверять наличие именно недельного задания отдельно от таймера прогрева.
3. Сохранить тесты на отсутствие изменений в dry-run, обрыв записи плейлиста, параллельный запуск и повторную настройку из установленного каталога. Их можно выполнять без учётных данных и доступа к библиотеке.
