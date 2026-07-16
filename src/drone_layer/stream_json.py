from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator, TextIO


class JsonStreamError(ValueError):
    pass


class _Cursor:
    """Small incremental JSON cursor; holds at most one decoded feature in memory."""

    def __init__(self, stream: TextIO, chunk_size: int = 64 * 1024) -> None:
        self.stream = stream
        self.chunk_size = chunk_size
        self.buffer = ""
        self.pos = 0
        self.eof = False
        self.decoder = json.JSONDecoder()

    def _compact(self) -> None:
        if self.pos > self.chunk_size:
            self.buffer = self.buffer[self.pos :]
            self.pos = 0

    def _fill(self) -> bool:
        if self.eof:
            return False
        self._compact()
        chunk = self.stream.read(self.chunk_size)
        if chunk:
            self.buffer += chunk
            return True
        self.eof = True
        return False

    def skip_ws(self) -> None:
        while True:
            while self.pos < len(self.buffer) and self.buffer[self.pos].isspace():
                self.pos += 1
            if self.pos < len(self.buffer) or not self._fill():
                return

    def peek(self) -> str:
        self.skip_ws()
        if self.pos >= len(self.buffer) and not self._fill():
            raise JsonStreamError("Unexpected end of JSON document")
        return self.buffer[self.pos]

    def expect(self, token: str) -> None:
        if self.peek() != token:
            raise JsonStreamError(f"Expected {token!r} at stream offset, got {self.peek()!r}")
        self.pos += 1

    def value(self) -> Any:
        self.skip_ws()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.pos)
                self.pos = end
                return value
            except json.JSONDecodeError as error:
                if not self._fill():
                    raise JsonStreamError(f"Invalid JSON: {error}") from error


class FeatureCollectionStream:
    """Streams GeoJSON features without constructing the collection DOM."""

    def __init__(self, path: str | Path, chunk_size: int = 64 * 1024) -> None:
        self.path = Path(path)
        self.chunk_size = chunk_size
        self.metadata: dict[str, Any] = {}

    def __iter__(self) -> Iterator[dict[str, Any]]:
        with self.path.open("r", encoding="utf-8") as stream:
            cursor = _Cursor(stream, self.chunk_size)
            cursor.expect("{")
            first_member = True
            found_features = False
            while cursor.peek() != "}":
                if not first_member:
                    cursor.expect(",")
                first_member = False
                key = cursor.value()
                if not isinstance(key, str):
                    raise JsonStreamError("FeatureCollection member name must be a string")
                cursor.expect(":")
                if key != "features":
                    self.metadata[key] = cursor.value()
                    continue

                found_features = True
                cursor.expect("[")
                first_feature = True
                while cursor.peek() != "]":
                    if not first_feature:
                        cursor.expect(",")
                    first_feature = False
                    feature = cursor.value()
                    if not isinstance(feature, dict):
                        raise JsonStreamError("Feature must be a JSON object")
                    yield feature
                cursor.expect("]")
            cursor.expect("}")
            if not found_features:
                raise JsonStreamError("GeoJSON FeatureCollection has no features member")
