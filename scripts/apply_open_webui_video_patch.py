#!/usr/bin/env python3
"""Apply an Open WebUI patch that forwards video attachments as video_url parts."""

from __future__ import annotations

import argparse
import importlib.util
import py_compile
import shutil
import tempfile
from datetime import datetime
from pathlib import Path


def detect_package_root() -> Path:
    spec = importlib.util.find_spec("open_webui")
    if spec is None or spec.origin is None:
        raise SystemExit("Could not import open_webui. Run this with Open WebUI's Python or pass --package-root.")
    return Path(spec.origin).parent


def backup(path: Path, stamp: str, enabled: bool) -> None:
    if enabled:
        shutil.copy2(path, path.with_name(f"{path.name}.bak-{stamp}"))


def replace_once(path: Path, old: str, new: str, marker: str, stamp: str, backups: bool) -> bool:
    text = path.read_text()
    if marker in text:
        return False
    if old not in text:
        raise SystemExit(f"Patch anchor not found in {path}")
    backup(path, stamp, backups)
    path.write_text(text.replace(old, new, 1))
    return True


def patch_files_py(root: Path, stamp: str, backups: bool) -> bool:
    path = root / "utils" / "files.py"
    old = "\n\nasync def get_image_url_from_base64(request, base64_image_string, metadata, user):\n"
    helper = r'''

async def get_file_base64_from_url(url: str, allowed_content_prefixes: Optional[tuple[str, ...]] = None) -> Optional[str]:
    try:
        if url.startswith('http'):
            validate_url(url)
            session = await get_session()
            async with session.get(url, ssl=AIOHTTP_CLIENT_SESSION_SSL) as response:
                response.raise_for_status()
                file_data = await response.read()
                content_type = response.headers.get('Content-Type', 'application/octet-stream').split(';')[0]
        else:
            file = await Files.get_file_by_id(url)
            if not file:
                return None

            file_path = await asyncio.to_thread(Storage.get_file, file.path)
            file_path = Path(file_path)
            if not file_path.is_file():
                return None

            with open(file_path, 'rb') as file_obj:
                file_data = file_obj.read()
            content_type = mimetypes.guess_type(file_path.name)[0] or (file.meta or {}).get('content_type')

        if not content_type:
            return None
        if allowed_content_prefixes and not content_type.startswith(allowed_content_prefixes):
            return None

        encoded_string = base64.b64encode(file_data).decode('utf-8')
        return f'data:{content_type};base64,{encoded_string}'
    except Exception:
        return None
'''
    return replace_once(path, old, helper + old, "async def get_file_base64_from_url(", stamp, backups)


def patch_files_router(root: Path, stamp: str, backups: bool) -> bool:
    path = root / "routers" / "files.py"
    old = """                else:
                    raise Exception(f'File type {content_type} is not supported for processing')
"""
    new = """                elif content_type.startswith('video/'):
                    await Files.update_file_data_by_id(
                        file_item.id,
                        {'status': 'completed'},
                        db=db_session,
                    )
                else:
                    raise Exception(f'File type {content_type} is not supported for processing')
"""
    return replace_once(path, old, new, "elif content_type.startswith('video/'):", stamp, backups)


def patch_middleware(root: Path, stamp: str, backups: bool) -> bool:
    path = root / "utils" / "middleware.py"
    changed = False

    changed |= replace_once(
        path,
        """from open_webui.utils.files import (
    convert_markdown_base64_images,
    get_file_url_from_base64,
    get_image_base64_from_url,
    get_image_url_from_base64,
)
""",
        """from open_webui.utils.files import (
    convert_markdown_base64_images,
    get_file_base64_from_url,
    get_file_url_from_base64,
    get_image_base64_from_url,
    get_image_url_from_base64,
)
""",
        "get_file_base64_from_url",
        stamp,
        backups,
    )

    changed |= replace_once(
        path,
        """async def convert_url_images_to_base64(form_data):
    messages = form_data.get('messages', [])

    for message in messages:
        content = message.get('content')
        if not isinstance(content, list):
            continue

        new_content = []

        for item in content:
            if not isinstance(item, dict) or item.get('type') != 'image_url':
                new_content.append(item)
                continue

            image_url = item.get('image_url', {}).get('url', '')
            if image_url.startswith('data:image/'):
                new_content.append(item)
                continue

            try:
                base64_data = await get_image_base64_from_url(image_url)
                if base64_data:
                    new_content.append(
                        {
                            'type': 'image_url',
                            'image_url': {'url': base64_data},
                        }
                    )
                else:
                    new_content.append(item)
            except Exception as e:
                log.debug(f'Error converting image URL to base64: {e}')
                new_content.append(item)

        message['content'] = new_content

    return form_data
""",
        """async def convert_url_images_to_base64(form_data):
    messages = form_data.get('messages', [])

    for message in messages:
        content = message.get('content')
        if not isinstance(content, list):
            continue

        new_content = []

        for item in content:
            if not isinstance(item, dict) or item.get('type') not in ('image_url', 'video_url'):
                new_content.append(item)
                continue

            try:
                if item.get('type') == 'image_url':
                    image_url = item.get('image_url', {}).get('url', '')
                    if image_url.startswith('data:image/'):
                        new_content.append(item)
                        continue

                    base64_data = await get_image_base64_from_url(image_url)
                    if base64_data:
                        new_content.append(
                            {
                                'type': 'image_url',
                                'image_url': {'url': base64_data},
                            }
                        )
                    else:
                        new_content.append(item)
                elif item.get('type') == 'video_url':
                    video_url = item.get('video_url', {}).get('url', '')
                    if video_url.startswith('data:video/'):
                        new_content.append(item)
                        continue

                    base64_data = await get_file_base64_from_url(video_url, ('video/',))
                    if base64_data:
                        new_content.append(
                            {
                                'type': 'video_url',
                                'video_url': {'url': base64_data},
                            }
                        )
                    else:
                        new_content.append(item)
                else:
                    new_content.append(item)
            except Exception as e:
                log.debug(f'Error converting media URL to base64: {e}')
                new_content.append(item)

        message['content'] = new_content

    return form_data
""",
        "item.get('type') not in ('image_url', 'video_url')",
        stamp,
        backups,
    )

    changed |= replace_once(
        path,
        """            # Inject image files into content as image_url parts (mirrors frontend logic)
            for message in form_data['messages']:
                image_files = [
                    f
                    for f in message.get('files', [])
                    if f.get('type') == 'image' or (f.get('content_type') or '').startswith('image/')
                ]
                if message.get('role') == 'user' and image_files:
                    text_content = message.get('content', '')
                    if isinstance(text_content, str):
                        message['content'] = [
                            {'type': 'text', 'text': text_content},
                            *[
                                {
                                    'type': 'image_url',
                                    'image_url': {'url': f['url']},
                                }
                                for f in image_files
                                if f.get('url')
                            ],
                        ]
""",
        """            # Inject local media files into OpenAI-compatible multimodal content.
            for message in form_data['messages']:
                image_files = [
                    f
                    for f in message.get('files', [])
                    if f.get('type') == 'image' or (f.get('content_type') or '').startswith('image/')
                ]
                video_files = [
                    f
                    for f in message.get('files', [])
                    if f.get('type') == 'video' or (f.get('content_type') or '').startswith('video/')
                ]
                if message.get('role') == 'user' and (image_files or video_files):
                    text_content = message.get('content', '')
                    if isinstance(text_content, str):
                        message['content'] = [
                            {'type': 'text', 'text': text_content},
                            *[
                                {
                                    'type': 'image_url',
                                    'image_url': {'url': f['url']},
                                }
                                for f in image_files
                                if f.get('url')
                            ],
                            *[
                                {
                                    'type': 'video_url',
                                    'video_url': {'url': f['url']},
                                }
                                for f in video_files
                                if f.get('url')
                            ],
                        ]
""",
        "video_files = [",
        stamp,
        backups,
    )
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, help="Path to installed open_webui package directory.")
    parser.add_argument("--no-backup", action="store_true", help="Do not create .bak timestamp backups.")
    args = parser.parse_args()

    root = args.package_root or detect_package_root()
    if not (root / "utils" / "middleware.py").exists():
        raise SystemExit(f"{root} does not look like an open_webui package directory")

    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    backups = not args.no_backup
    changed = [
        patch_files_py(root, stamp, backups),
        patch_files_router(root, stamp, backups),
        patch_middleware(root, stamp, backups),
    ]

    targets = [
        root / "utils" / "files.py",
        root / "routers" / "files.py",
        root / "utils" / "middleware.py",
    ]
    with tempfile.TemporaryDirectory(prefix="open-webui-video-patch-pyc-") as tmpdir:
        for target in targets:
            cfile = Path(tmpdir) / f"{target.name}.pyc"
            py_compile.compile(str(target), cfile=str(cfile), doraise=True)

    if any(changed):
        print(f"Patched Open WebUI at {root}")
        if backups:
            print(f"Backups created with suffix .bak-{stamp}")
    else:
        print(f"Patch already present at {root}")
    print("Restart Open WebUI before testing.")


if __name__ == "__main__":
    main()
