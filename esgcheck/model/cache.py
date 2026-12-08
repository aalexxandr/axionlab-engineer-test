"""Disk cache of model answers, keyed by the content of the request."""

import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path


class DiskCache:
    """One JSON file per answer: `<directory>/<key>.json` with `model`, `prompt_version`, `text`."""

    def __init__(self, directory: Path, logger: logging.Logger) -> None:
        self._directory = directory
        self._logger = logger

    @staticmethod
    def key(
        model: str,
        prompt_version: str,
        prompt_text: str,
        data: bytes,
        schema: bytes | None = None,
        shared: bytes = b"",
    ) -> str:
        """SHA-256 over the model ID, the prompt version, the prompt text and the input bytes
        (and the answer schema and shared part of a request that has them), each preceded by
        its length.

        The prompt text is part of the key so that an edited prompt that kept its version
        still misses the cache. File names and modification times are never part of it.
        """
        digest = hashlib.sha256()
        parts = [model.encode(), prompt_version.encode(), prompt_text.encode(), data]
        if schema is not None:  # an image request has no schema, so its keys stay as they were
            parts.append(schema)
        if shared:  # likewise, a request without a shared part keeps its key
            parts += [b"shared", shared]
        for part in parts:
            digest.update(len(part).to_bytes(8, "big"))  # length first: parts cannot shift
            digest.update(part)
        return digest.hexdigest()

    def get(self, key: str) -> str | None:
        path = self._directory / f"{key}.json"
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError):
            self._warn_damaged(path)
            return None
        try:
            entry = json.loads(raw)
        except (ValueError, RecursionError):  # not JSON, or nested deeper than Python can read
            self._warn_damaged(path)
            return None
        text = entry.get("text") if isinstance(entry, dict) else None
        if not isinstance(text, str) or not text.strip():
            self._warn_damaged(path)
            return None
        return text

    def put(self, key: str, model: str, prompt_version: str, text: str) -> None:
        """Store an answer; an empty answer is never stored. A write failure is only logged."""
        if not text.strip():
            return
        entry = {"model": model, "prompt_version": prompt_version, "text": text}
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                    json.dump(entry, stream, ensure_ascii=False)
                os.replace(temporary, self._directory / f"{key}.json")
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
        except OSError as error:
            self._logger.warning("cache entry could not be written (%s)", type(error).__name__)

    def _warn_damaged(self, path: Path) -> None:
        self._logger.warning("cache entry %s is damaged and will be replaced", path.name)
