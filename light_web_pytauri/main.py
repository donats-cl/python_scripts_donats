import argparse
import sys
from pathlib import Path

from anyio.from_thread import start_blocking_portal
from pytauri import AppHandle, Commands
from pytauri.webview import WebviewWindowBuilder
from pytauri_wheel.lib import builder_factory, context_factory

SRC_TAURI_DIR = Path(__file__).parent.absolute()


def normalize_url(url: str) -> str:
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    return url


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Открывает указанный сайт в окне PyTauri"
    )
    parser.add_argument("url", help="Ссылка на сайт (например, https://example.com)")
    parser.add_argument("--width", type=int, default=1200, help="Ширина окна")
    parser.add_argument("--height", type=int, default=800, help="Высота окна")
    parser.add_argument("--title", type=str, default=None, help="Заголовок окна")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    target_url = normalize_url(args.url)
    window_title = args.title or target_url

    commands = Commands()

    def setup(app_handle: AppHandle) -> None:
        WebviewWindowBuilder.from_config(
            app_handle,
            {
                "label": "main",
                "url": target_url,
                "title": window_title,
                "width": args.width,
                "height": args.height,
            },
        )

    with start_blocking_portal("asyncio") as portal:
        app = builder_factory().build(
            context=context_factory(SRC_TAURI_DIR),
            invoke_handler=commands.generate_handler(portal),
            setup=setup,
        )
        return app.run_return()


if __name__ == "__main__":
    sys.exit(main())
