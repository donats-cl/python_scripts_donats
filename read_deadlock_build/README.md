# read_deadlock_build

Декодер/энкодер Steam-билдов Deadlock: base64 + zstd + protobuf (`CMsgHeroBuild`) ↔ JSON.

## Установка

```
pip install grpc-tools zstandard protobuf
```

Конвертеры `_4json2token.py` / `_4token2json.py` дополнительно импортируют `boon`.

## Запуск

```
python main.py            # декодирует захардкоженные билды, обрабатывает convert/*.json -> *_token.txt
python _4json2token.py    # ./input.json -> ./res.txt
python _4token2json.py    # встроенный BUILD -> ./res.json
```

## Примечания

- При первом запуске `.proto`-файлы скачиваются с GitHub и генерируются через `grpc_tools.protoc`
  в `_deadlock_protos/gen` — нужен доступ в сеть.
- `input.json` — билд с `details.mod_categories` / `ability_order`; `convert/` — папка для пакетной конвертации.
- `_deadlock_protos/` в `.gitignore`.
