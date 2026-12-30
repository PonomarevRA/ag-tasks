# Changelog / Что нового

Каждый выпуск содержит 1–5 коротких пунктов на русском и английском. Описывайте, что стало удобнее или надёжнее для пользователя. Оставляйте номера задач, внутренние детали и частные данные в рабочем репозитории.

Each release contains 1–5 short bullets in Russian and English. Explain what users can do or what works better. Keep internal tickets, implementation details, and private data in the working repository.

## [0.8.7]

### Русский

- Агенты могут читать задачи и очередь проверок без регистрации рабочего сеанса, восстановления архивов и изменения статусов.
- В краткой сводке видны критерии готовности, зависимости, следующий шаг и список пропущенных данных.
- Во время проверки агент видит подсказку, как отправить заключение по результату.

### English

- Agents can read tasks and the review queue without registering a session, restoring archives or changing task status.
- A compact summary shows readiness criteria, dependencies, the next step and any omitted information.
- During a review, agents see how to submit their verdict.

## [0.8.6]

### Русский

- В карточке задачи видны последний проверенный результат, следующий шаг и ссылки на материалы. Так проще продолжить работу после перерыва.
- Агентам можно передать компактную карточку задачи и получать краткие ответы при сохранении изменений.
- В задаче можно учитывать расход токенов по ролям и отдельно видеть объём входных данных из кэша.

### English

- Resume work from the task card with the last reviewed result, the next step and links to supporting materials.
- Agents can request compact task cards and shorter replies when saving changes.
- Track reported token usage by role for each task and see how much input came from the cache.

## [0.8.5]

### Русский

- ag-tasks проверяет наличие новых версий в фоне и предлагает обновиться после завершения работы агента.
- Проверку и страницу обновлений можно открыть из меню «Справка».
- Карточка показывает следующий шаг и возвращает фокус к исходной строке при закрытии.
- Готовые результаты остаются в очереди независимого ревью, пока ожидают проверки.

### English

- ag-tasks checks for new versions in the background and suggests updating after the agent finishes its work.
- Use the Help menu to check for updates and open the official release page.
- Task details show the next action and return focus to the original row when closed.
- Submitted results stay in the independent review queue while they await review.
