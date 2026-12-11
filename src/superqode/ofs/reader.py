"""Bounded OFS reads. No commands, credentials, model calls or remote references."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
import os
from pathlib import Path, PurePosixPath
import stat

import yaml

MAX_FILE_BYTES = 256_000
MAX_TOTAL_BYTES = 4_000_000
MAX_ENTRIES = 2048
MAX_DEPTH = 32
DIRECTORIES = {
    "workers",
    "automations",
    "runners",
    "webhooks",
    "scorers",
    "benchmarks",
    "skills",
    "stages",
}


class InvalidTree(ValueError):
    def __init__(self, path, code, message):
        self.path, self.code, self.message = path, code, message
        super().__init__(message)


class UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str) or key in result:
            raise ValueError("YAML keys must be unique strings")
        result[key] = loader.construct_object(value_node, deep=True)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _bounded(value, ancestors=(), depth=0, budget=None):
    budget = [20_000] if budget is None else budget
    budget[0] -= 1
    if budget[0] < 0 or depth > MAX_DEPTH or id(value) in ancestors:
        raise ValueError("YAML structure exceeds limits or contains recursive aliases")
    if isinstance(value, (dict, list)):
        for child in value.values() if isinstance(value, dict) else value:
            _bounded(child, (*ancestors, id(value)), depth + 1, budget)
    elif value is not None and not isinstance(value, (str, int, float, bool)):
        raise ValueError("YAML values must be JSON compatible")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("YAML numbers must be finite")


def mapping(text, path, *, empty=False):
    try:
        data = yaml.load(text, Loader=UniqueLoader)
        if data is None and empty and not text.strip():
            data = {}
        # A comments-only frontmatter also denotes an empty mapping.
        if (
            data is None
            and empty
            and all(not line.strip() or line.lstrip().startswith("#") for line in text.splitlines())
        ):
            data = {}
        _bounded(data)
        if not isinstance(data, dict):
            raise ValueError("Expected a YAML mapping")
        return data
    except (yaml.YAMLError, ValueError, RecursionError, TypeError) as exc:
        # Parser exceptions include source snippets, which can contain secrets.
        raise InvalidTree(
            path, "yaml", "Invalid, duplicate-key, non-mapping or excessive YAML"
        ) from exc


def markdown(text, path):
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\n") != "---":
        raise InvalidTree(path, "frontmatter", "Markdown must start with a --- frontmatter fence")
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip("\n") == "---"), None)
    if end is None:
        raise InvalidTree(path, "frontmatter", "Markdown requires a closing --- frontmatter fence")
    return mapping("".join(lines[1:end]), path, empty=True), "".join(lines[end + 1 :])


@dataclass
class Resource:
    path: str
    kind: str
    identity: str
    data: dict
    body: str = ""


@dataclass
class Tree:
    resources: dict[str, dict[str, Resource]] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)

    def group(self, kind):
        return self.resources.get(kind, {})

    @property
    def factory(self):
        return self.group("factory")["factory"].data

    @property
    def digest(self):
        hasher = hashlib.sha256()
        for name, raw in sorted(self.files.items()):
            hasher.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
        return "sha256:" + hasher.hexdigest()


def classify(path):
    parts = PurePosixPath(path).parts
    if path == "factory.yaml":
        return "factory", "factory"
    if len(parts) == 3:
        group, identity, filename = parts
        expected = {
            "workers": ("worker.md", "worker"),
            "automations": ("automation.md", "automation"),
            "scorers": ("scorer.md", "scorer"),
            "benchmarks": ("suite.yaml", "benchmark-suite"),
        }
        if group in expected and filename == expected[group][0]:
            return expected[group][1], identity
    if len(parts) == 2 and parts[0] in {"runners", "webhooks"} and parts[1].endswith(".yaml"):
        return parts[0][:-1], parts[1][:-5]
    if (
        len(parts) == 4
        and parts[0] == "benchmarks"
        and parts[2] == "tasks"
        and parts[3].endswith(".yaml")
    ):
        return "benchmark-task", parts[1] + "/" + parts[3][:-5]
    if parts[-1] == "SKILL.md" and (
        parts[0] == "skills" or len(parts) > 3 and parts[0] == "workers" and parts[2] == "skills"
    ):
        return "skill", path
    return None


class Reader:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.tree = Tree()
        self.entries = set()
        self.total_bytes = 0

    def count(self, path):
        self.entries.add(path)
        if len(self.entries) > MAX_ENTRIES:
            raise InvalidTree(path, "limit", "Factory tree exceeds the entry limit")

    def _parts(self, path):
        parts = PurePosixPath(path).parts
        if (
            not parts
            or path.startswith("/")
            or ".." in parts
            or "\\" in path
            or "\0" in path
            or len(parts) > MAX_DEPTH
        ):
            raise InvalidTree(path, "path", "Path must stay inside the factory tree")
        return parts

    def _open(self, rootfd, path):
        parts = self._parts(path)
        fd = os.dup(rootfd)
        try:
            for part in parts[:-1]:
                nextfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = nextfd
            return os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except OSError as exc:
            raise InvalidTree(
                path, "read", "Cannot read resource without following symlinks"
            ) from exc
        finally:
            os.close(fd)

    def read(self, rootfd, path):
        if path in self.tree.files:
            return self.tree.files[path]
        self.count(path)
        fd = self._open(rootfd, path)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise InvalidTree(path, "file", "Factory inputs must be regular files")
            if info.st_size > MAX_FILE_BYTES:
                raise InvalidTree(path, "limit", "Factory input exceeds the file size limit")
            chunks, remaining = [], MAX_FILE_BYTES + 1
            while remaining:
                chunk = os.read(fd, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            raw = b"".join(chunks)
            if len(raw) > MAX_FILE_BYTES or self.total_bytes + len(raw) > MAX_TOTAL_BYTES:
                raise InvalidTree(path, "limit", "Factory inputs exceed the byte limit")
            self.total_bytes += len(raw)
            self.tree.files[path] = raw
            return raw
        finally:
            os.close(fd)

    def walk(self, rootfd, path, depth=0):
        if depth > MAX_DEPTH:
            raise InvalidTree(path, "limit", "Factory directory nesting exceeds the limit")
        fd = self._open(rootfd, path)
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                raise InvalidTree(path, "layout", "Resource collections must be directories")
            with os.scandir(fd) as iterator:
                # Bound inventory before sorting; never materialize an unbounded directory.
                names = []
                for entry in iterator:
                    self.count(path + "/" + entry.name)
                    names.append(entry.name)
            for name in sorted(names):
                relative = path + "/" + name
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    raise InvalidTree(relative, "symlink", "Factory tree symlinks are not followed")
                if stat.S_ISDIR(info.st_mode):
                    self.walk(rootfd, relative, depth + 1)
                else:
                    self.read(rootfd, relative)
        finally:
            os.close(fd)

    def text(self, path):
        try:
            return self.tree.files[path].decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError as exc:
            raise InvalidTree(path, "encoding", "Factory resource must be UTF-8") from exc

    def load(self):
        if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
            raise InvalidTree(
                "factory.yaml",
                "platform",
                "Safe OFS tree reading requires a POSIX host with no-follow directory reads",
            )
        try:
            with_root = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                self.read(with_root, "factory.yaml")
                for directory in sorted(DIRECTORIES):
                    try:
                        os.stat(directory, dir_fd=with_root, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    self.walk(with_root, directory)
                for path in sorted(self.tree.files):
                    kind = classify(path)
                    if kind is None:
                        if PurePosixPath(path).name in {
                            "worker.md",
                            "automation.md",
                            "scorer.md",
                            "suite.yaml",
                        }:
                            raise InvalidTree(
                                path, "layout", "Resource file must use its OFS directory layout"
                            )
                        continue
                    resource_type, identity = kind
                    if not identity.strip() or not PurePosixPath(identity).name.strip():
                        raise InvalidTree(
                            path, "identity", "Resource path must contain a non-empty identity"
                        )
                    if path.endswith(".md"):
                        data, body = markdown(self.text(path), path)
                    else:
                        data, body = mapping(self.text(path), path), ""
                    self.tree.resources.setdefault(resource_type, {})[identity] = Resource(
                        path, resource_type, identity, data, body
                    )

                # Leaf prompts may reference any regular UTF-8 file inside the root.
                def prompts(value):
                    if isinstance(value, dict):
                        prompt = value.get("prompt")
                        if isinstance(prompt, dict) and isinstance(prompt.get("file"), str):
                            filename = prompt["file"]
                            self.read(with_root, filename)
                            self.text(filename)
                        for key, child in value.items():
                            if not key.startswith("x-"):
                                prompts(child)
                    elif isinstance(value, list):
                        for child in value:
                            prompts(child)

                prompts(self.tree.factory.get("blueprint", {}))
                return self.tree
            finally:
                os.close(with_root)
        except OSError as exc:
            raise InvalidTree(
                "factory.yaml",
                "read",
                "Cannot read a regular factory tree without following resource symlinks",
            ) from exc
