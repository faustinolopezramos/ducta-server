"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

Source connectors: one interface for every system a project reads from (ADR 0003 §8,
docs/design/connections.md §8).

A connector is opened from a *connector type*: the kind it serves, a label, what it can
do (:data:`CAPABILITIES`) and a function that opens it from a configuration (secrets
included, held in memory only) and the workspace. The four databases CONNECT has always
read are built in; other packages add types through the entry point group
``ducta_server.connectors``, each entry point naming a :class:`ConnectorType`.

What every connector must keep, whoever wrote it: it only reads; it names schemas and
tables only from what the system itself lists; previews carry a limit; statements time
out; hosts go through Ducta's network guard
(:mod:`ducta.gate.gateway.netguard`). :func:`check_type` checks what can be
checked without a live system; the rest is the connector author's contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    Iterator,
    List,
    Optional,
    Protocol,
    cast,
    runtime_checkable,
)

from loguru import logger

from ducta_server.connect.errors import ConnectError

ENTRY_POINT_GROUP = "ducta_server.connectors"

#: What a connector may declare it can do.
CAPABILITIES = frozenset(
    {
        "browse",  # list schemas and tables
        "preview",  # the first rows of a table
        "describe",  # columns, types, declared keys and comments
        "import",  # read a whole table in batches (copied into the project)
        "sample",  # read at most N rows (explore before importing)
        "declared_keys",  # primary and foreign keys the system itself declares
    }
)


@runtime_checkable
class SourceConnector(Protocol):
    """Read-only access to one system, opened for one request and then closed."""

    kind: str

    def test(self) -> Dict[str, Any]: ...

    def list_schemas(self) -> List[str]: ...

    def list_tables(self, schema: Optional[str] = None) -> List[Dict[str, str]]: ...

    def describe(self, schema: Optional[str], table: str) -> Dict[str, Any]: ...

    def preview(self, schema: Optional[str], table: str, limit: int = 50) -> Dict[str, Any]: ...

    def read_batches(
        self,
        schema: Optional[str],
        table: str,
        batch_size: int = 50_000,
        limit: Optional[int] = None,
    ) -> Iterator[Any]: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class ConnectorType:
    """A kind of source and how to open a connector to it."""

    kind: str
    label: str
    capabilities: FrozenSet[str]
    #: ``open(config, workspace)``: *config* holds the stored configuration and the
    #: decrypted secrets; the result must be a :class:`SourceConnector`.
    open: Callable[[Dict[str, Any], Path], SourceConnector]
    #: Fields of *config* that are secrets: stored encrypted, never returned.
    secret_fields: FrozenSet[str] = field(default_factory=frozenset)
    #: The extra that installs its driver, when it needs one.
    extra: Optional[str] = None
    #: ``builtin`` or the distribution that registered it.
    origin: str = "builtin"


def check_type(item: Any) -> ConnectorType:
    """*item* as a valid :class:`ConnectorType`, or :class:`ConnectError` saying why not."""
    if not isinstance(item, ConnectorType):
        raise ConnectError(f"A connector entry point must name a ConnectorType, not {item!r}.")
    if not item.kind or not item.kind.replace("_", "").isalnum() or item.kind != item.kind.lower():
        raise ConnectError(f"Connector kind '{item.kind}' must be lower-case letters, digits, _.")
    unknown = set(item.capabilities) - CAPABILITIES
    if unknown:
        raise ConnectError(
            f"Connector '{item.kind}' declares unknown capabilities: {', '.join(sorted(unknown))}."
        )
    if not callable(item.open):
        raise ConnectError(f"Connector '{item.kind}' has no open function.")
    return item


# ── the built-in databases ──────────────────────────────────────────────────


def _open_database(kind: str) -> Callable[[Dict[str, Any], Path], SourceConnector]:
    def open_(config: Dict[str, Any], workspace: Path) -> SourceConnector:
        from ducta_server.connect.database import DatabaseConnector, DatabaseSpec, check_database

        known = set(DatabaseSpec.__dataclass_fields__) - {"address", "kind"}
        spec = DatabaseSpec(kind=kind, **{k: v for k, v in config.items() if k in known})
        return DatabaseConnector(check_database(spec, workspace))

    return open_


_DATABASE_CAPABILITIES = frozenset(
    {"browse", "preview", "describe", "import", "sample", "declared_keys"}
)

BUILTIN: Dict[str, ConnectorType] = {
    t.kind: t
    for t in (
        ConnectorType("postgresql", "PostgreSQL", _DATABASE_CAPABILITIES,
                      _open_database("postgresql"), frozenset({"password"})),
        ConnectorType("sqlite", "SQLite", _DATABASE_CAPABILITIES, _open_database("sqlite")),
        ConnectorType("mysql", "MySQL", _DATABASE_CAPABILITIES, _open_database("mysql"),
                      frozenset({"password"}), extra="mysql"),
        ConnectorType("sqlserver", "SQL Server", _DATABASE_CAPABILITIES,
                      _open_database("sqlserver"), frozenset({"password"}), extra="sqlserver"),
        ConnectorType("databricks", "Databricks (Unity Catalog)", _DATABASE_CAPABILITIES,
                      _open_database("databricks"), frozenset({"password"}), extra="databricks-sql"),
    )
}  # fmt: skip


# ── files in storage: folders, S3, GCS, ADLS (Ducta's ``ducta_server.connect.land.storage``) ──


def _open_storage(kind: str) -> Callable[[Dict[str, Any], Path], SourceConnector]:
    def open_(config: Dict[str, Any], workspace: Path) -> SourceConnector:
        from ducta_server.connect.land.storage import StorageConnector, StorageSpec, check_storage

        known = set(StorageSpec.__dataclass_fields__) - {"kind"}
        spec = StorageSpec(kind=kind, **{k: v for k, v in config.items() if k in known})
        return cast(SourceConnector, StorageConnector(check_storage(spec, workspace)))

    return open_


_STORAGE_CAPABILITIES = frozenset({"browse", "preview", "describe", "import", "sample"})

for _t in (
    ConnectorType("folder", "Folder in the workspace", _STORAGE_CAPABILITIES, _open_storage("folder")),
    ConnectorType("s3", "Amazon S3", _STORAGE_CAPABILITIES, _open_storage("s3"),
                  frozenset({"access_key", "secret_key", "session_token"})),
    ConnectorType("gcs", "Google Cloud Storage", _STORAGE_CAPABILITIES, _open_storage("gcs"),
                  frozenset({"access_token"})),
    ConnectorType("adls", "Azure Data Lake / Blob Storage", _STORAGE_CAPABILITIES, _open_storage("adls"),
                  frozenset({"account_key", "sas_token"})),
):  # fmt: skip
    BUILTIN[_t.kind] = _t


# ── the registry ────────────────────────────────────────────────────────────

_registry: Optional[Dict[str, ConnectorType]] = None


def _from_entry_points() -> Dict[str, ConnectorType]:
    from importlib.metadata import entry_points

    found: Dict[str, ConnectorType] = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            item = check_type(ep.load())
        except Exception as e:  # noqa: BLE001 — a broken plug-in must not stop the server
            logger.warning("Connector entry point '{}' was not loaded: {}", ep.name, e)
            continue
        if item.kind in BUILTIN:
            logger.warning("Connector '{}' cannot replace a built-in connector", item.kind)
            continue
        dist = getattr(getattr(ep, "dist", None), "name", None) or ep.value
        found[item.kind] = ConnectorType(**{**vars(item), "origin": str(dist)})
    return found


def registry(reload: bool = False) -> Dict[str, ConnectorType]:
    """Every connector type: the built-in ones, then those of installed packages."""
    global _registry
    if _registry is None or reload:
        _registry = {**_from_entry_points(), **BUILTIN}
    return dict(_registry)


def get(kind: str) -> ConnectorType:
    types = registry()
    if kind not in types:
        raise ConnectError(f"No connector for '{kind}': choose {', '.join(sorted(types))}.")
    return types[kind]


def open_connector(kind: str, config: Dict[str, Any], workspace: Path) -> SourceConnector:
    """A connector of *kind* for *config* (secrets included), checked before it connects."""
    return get(kind).open(config, Path(workspace))


def describe_types() -> List[Dict[str, Any]]:
    """What the interface lists: kind, label, capabilities, origin, driver extra."""
    return [
        {
            "kind": t.kind,
            "label": t.label,
            "capabilities": sorted(t.capabilities),
            "secret_fields": sorted(t.secret_fields),
            "extra": t.extra,
            "origin": t.origin,
        }
        for t in sorted(registry().values(), key=lambda t: (t.origin != "builtin", t.label))
    ]
