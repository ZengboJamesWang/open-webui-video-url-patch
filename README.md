# Open WebUI Video URL Patch

Small compatibility patch for Open WebUI deployments where image uploads reach a multimodal OpenAI-compatible model, but MP4/video uploads are rejected or are never sent to the model as video input.

The patch makes Open WebUI pass uploaded `video/*` files to the model as OpenAI-style `video_url` content parts, encoded as `data:video/...;base64,...`.

## Who This Is For

This is useful when all of these are true:

- Open WebUI is connected to an OpenAI-compatible backend.
- The backend/model supports video input using `video_url` chat content parts.
- Image uploads already work.
- MP4 uploads fail with an error like:

```text
File type video/mp4 is not supported for processing
```

The original tested setup is:

- Open WebUI `0.9.2`
- vLLM OpenAI-compatible server
- Qwen3.6 video-capable model

## Is This Qwen3.6 Only?

No, not in principle.

This patch does not use Qwen-specific APIs. It adds a generic bridge from Open WebUI file attachments to OpenAI-compatible `video_url` message parts. It should also help other video-capable models and servers that accept this shape:

```json
{
  "type": "video_url",
  "video_url": {
    "url": "data:video/mp4;base64,..."
  }
}
```

It will not help models or providers that only support images, only support YouTube URLs, require a different video schema, or use a non-OpenAI-compatible endpoint.

## What It Changes

The script patches three Open WebUI Python files in the installed package:

- `open_webui/routers/files.py`
  - Marks `video/*` uploads as processed instead of failing generic file processing.
- `open_webui/utils/middleware.py`
  - Converts video attachments in user messages into `video_url` content parts.
  - Converts local video file IDs/URLs into base64 data URLs before sending the request upstream.
- `open_webui/utils/files.py`
  - Adds a helper for base64-encoding local or remote files with MIME type filtering.

Normal image upload handling is left intact.

## Caveats

- This patch inlines the whole video as base64. Large videos can create very large requests and may fail or slow down Open WebUI/vLLM.
- This is not video RAG, frame extraction, or transcription. It is pass-through video input for models that already understand video.
- If your Open WebUI configuration uses the Responses API path, review that path separately. Older Open WebUI code mapped only `image_url` to `input_image`.
- `video/webm` may be routed to speech-to-text first if Open WebUI STT MIME settings match it.
- Open WebUI upgrades may overwrite this patch. Re-run the script after upgrades.

## Install

Clone the project on the Open WebUI host:

```bash
git clone https://github.com/ZengboJamesWang/open-webui-video-url-patch.git
cd open-webui-video-url-patch
```

Run the script with the same Python environment that runs Open WebUI.

For a pipx install:

```bash
/home/jameszbw/.local/share/pipx/venvs/open-webui/bin/python scripts/apply_open_webui_video_patch.py
```

For another install:

```bash
python scripts/apply_open_webui_video_patch.py
```

Then restart Open WebUI:

```bash
systemctl restart open-webui
```

## Options

Patch an explicit installed package path:

```bash
python scripts/apply_open_webui_video_patch.py --package-root /path/to/site-packages/open_webui
```

Skip backups:

```bash
python scripts/apply_open_webui_video_patch.py --no-backup
```

## Validate

Check Open WebUI is running:

```bash
systemctl status open-webui --no-pager
curl -sS --max-time 10 http://127.0.0.1:8080/_app/version.json
```

Then upload a fresh MP4 in Open WebUI and ask a video-capable model about visible video content.

Old attachments that already failed may still show a failed status in old chats. Re-upload the MP4 for a clean test.

## Uninstall

The script creates timestamped `.bak-YYYYmmddHHMMSS` backups next to every file it changes unless `--no-backup` is used.

To revert manually, stop Open WebUI, restore the matching backup files, then restart Open WebUI.

## Status

This is a pragmatic local compatibility patch, not an upstream Open WebUI feature. Prefer an upstream Open WebUI fix if/when native video attachment support lands for OpenAI-compatible chat completions.
