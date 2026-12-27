# SauceDemo (https://www.saucedemo.com/) — досье

**Язык:** **RU** | [EN](en/saucedemo.md)

Проверено 24.12.2026: playwright-cli 0.1.27, Chrome, viewport 1280×720.
Демо-магазин Swag Labs: логин → каталог → корзина → оформление заказа.

Это стартовая карта, а не оракул. Ожидаемые результаты формулируй до прогона, а факты
сверяй с текущим сайтом: он обновляется, и поведение «проблемных» аккаунтов со временем меняется.

## Аккаунты

Пароль для всех: `secret_sauce` (опубликован на странице логина вместе со списком логинов).

`standard_user`, `locked_out_user`, `problem_user`, `performance_glitch_user`, `error_user`, `visual_user`

## Страницы и элементы (наблюдалось)

- `/` — форма Login: поля Username, Password, кнопка Login.
- `/inventory.html` — каталог: 6 товаров, сортировка с опциями Name (A to Z), Name (Z to A),
  Price (low to high), Price (high to low), у каждого товара кнопка «Add to cart»; в шапке
  «Open Menu» и корзина со счётчиком.
- `/cart.html` — корзина: список товаров, Remove, Continue Shopping, Checkout.
- Товары и цены в каталоге: Sauce Labs Backpack $29.99, Bike Light $9.99, Bolt T-Shirt $15.99,
  Fleece Jacket $49.99, Onesie $7.99, Test.allTheThings() T-Shirt (Red) $15.99.
- У элементов есть атрибуты `data-test` (например `[data-test="username"]`, `[data-test="login-button"]`),
  playwright-cli использует их в сгенерированном коде.

## Проверенное поведение

| Кто | Действие | Наблюдение |
|---|---|---|
| standard_user | вход | переход на `/inventory.html`, около 1.8 с |
| standard_user | все 4 сортировки | порядок корректный |
| locked_out_user | вход | остаётся на `/`, ошибка «Epic sadface: Sorry, this user has been locked out.» |
| problem_user | все 4 сортировки | порядок не меняется, остаётся по умолчанию |
| problem_user | картинки каталога | у всех 6 товаров один файл `sl-404-Cq1a9k9X.jpg` (alt у каждого свой) |
| problem_user | добавить Backpack в корзину | счётчик = 1, кнопка сменилась на Remove, в корзине 1 товар |
| performance_glitch_user | вход | проходит, около 6 с вместо 1.8 с |
| error_user | сменить сортировку | открывается `alert` «Sorting is broken! This error has been reported to Backtrace.» |
| visual_user | каталог и сортировки | цены не совпадают с номиналами и меняются при каждой сортировке (30.4, 74.95, 2.26, …) |

## Консоль (видно на каждой странице)

- `[ERROR] Failed to load resource: 401 (Unauthorized)` на `events.backtrace.io/…` — сторонняя
  телеметрия, повторяется. Не дефект продукта: выноси в наблюдения, а не в баги.
- `[ERROR] Permissions policy violation: unload is not allowed in this document` — из бандла
  приложения. Кандидат в minor-наблюдение.
- `[VERBOSE] Input elements should have autocomplete attributes (suggested: "current-password")` —
  подсказка браузера к полю Password.

## Не проверялось

Оформление заказа (шаги, валидация полей, итоги и налог), меню (All Items, About, Logout,
Reset App State), доступ к `/inventory.html` без логина, ссылки в футере, мобильная вёрстка,
какой именно товар попадает в корзину под problem_user. Для этих областей твой прогон — первый проход.
