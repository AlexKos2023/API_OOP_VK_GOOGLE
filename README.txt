# VK Photo Backup

Проект предназначен для получения фотографий из VK и последующей загрузки их в облачное хранилище: Яндекс.Диск или Google Drive.

## Оглавление

- [Описание](#описание)
- [Возможности](#возможности)
- [Установка](#установка)
- [Подготовка](#подготовка)
- [Использование](#использование)
- [Структура классов](#структура-классов)
- [Примечания](#примечания)

## Описание

Код состоит из трех классов.

- `VK` — предназначен для получения доступа к ресурсу VK с использованием API VK.
- `YANDEX` — предназначен для загрузки фотографий в Яндекс.Диск.
- `GOOGLE` — предназначен для работы с Google API и загрузки файлов в Google Drive.

## Возможности

- получение списка альбомов пользователя VK;
- сбор информации о фотографиях;
- формирование имен файлов;
- загрузка фотографий в Яндекс.Диск;
- загрузка фотографий в Google Drive;
- сохранение отчета в `report.json`.

## Установка

```bash
pip install requests google-auth google-auth-oauthlib google-api-python-client tqdm
```

## Подготовка

### VK

Для работы с VK необходимо сообщить ID своего приложения, получить ID пользователя, от которого будет получаться информация, и токен.  
Токен можно получить через ссылку авторизации:

```python
APP_ID = '51791067'
OAUTH_BASE_URL = 'https://oauth.vk.com/authorize'
params = {
    'client_id': APP_ID,
    'redirect_uri': 'https://oauth.vk.com/blank.html',
    'display': 'page',
    'scope': 'photos,offline',
    'response_type': 'token'
}
oauth_url = f'{OAUTH_BASE_URL}?{urlencode(params)}'
print(oauth_url)
```

В методе `give_me_folders_id` возвращаются номера всех папок пользователя.  
Метод `give_me_photos` собирает в словарь информацию для ее передачи в облако.  
В метод `send_photo_in_yandex` передается словарь из `give_me_photos` и название папки для размещения фотографий в ней.

### Google API

Для работы с Google API необходимо создать проект и использовать тестовые коды, представленные в документации Google Drive API [web:2][web:15].  
Подробно о создании проекта можно прочитать здесь:  
https://azzrael.ru/google-cloud-platform-create-app?ysclid=lp9cmnk4g4571770407

## Использование

```python
q = VK(TOKEN, VK_ID)
ya = YANDEX(authorization)

print(ya.send_photo_in_yandex('Animals', q.give_me_photos()))

f = GOOGLE(1)
f.give_me_token_google()
file_id = f.upload_file(
    q.give_me_photos(),
    f.give_me_folder_google('Animals', f.getFileList(10))
)

print(f'Files uploaded successfully with last ID: {file_id}')
```

## Структура классов

### `VK`

Класс `VK` предназначен для работы с VK API и получения информации о фотографиях пользователя [web:16][web:42].

Методы:

- `give_me_users_info()` — получает информацию о пользователе.
- `give_me_folders_id()` — возвращает номера всех папок пользователя.
- `give_me_photos()` — собирает в словарь информацию о фотографиях для передачи в облако.

### `YANDEX`

Класс `YANDEX` отвечает за загрузку фотографий в Яндекс.Диск через REST API [web:31][web:33].

Методы:

- `send_photo_in_yandex(folder_name, information)` — создает папку и загружает в нее фотографии.

### `GOOGLE`

Класс `GOOGLE` предназначен для работы с Google Drive API и загрузки файлов в Google Drive [web:2][web:15].

Методы:

- `give_me_token_google()` — выполняет авторизацию и сохраняет токен.
- `getFileList(N)` — получает список существующих файлов и папок.
- `give_me_folder_google(folder_name, existed_folders)` — создает папку, если она еще не существует.
- `upload_file(information, folder_id=None)` — загружает фотографии в Google Drive.

## Примечания

- Если у двух фотографий одинаковое число лайков, к имени добавляется дата загрузки.
- При необходимости можно включить сохранение фотографий на локальный диск.
- Для Яндекс.Диска используется REST API.
- Для Google Drive используется OAuth-аутентификация.

## Автор

Ваше имя или никнейм
