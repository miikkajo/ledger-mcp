from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Sequence

import mysql.connector

from . import facts

SENSITIVE_FACT = re.compile(
    r"^(ansible_)?(env|local)(\W|$)|passw|passphrase|secret|token|credential|private_?key|api_?key|access_?key",
    re.IGNORECASE,
)
WITHHELD = "[withheld: sensitive fact]"


def read_secret(name: str, default: str = "") -> str:
    file_name = os.getenv(f"{name}_FILE")
    if file_name:
        value = Path(file_name).read_text(encoding="utf-8").strip()
        if value:
            return value
    return os.getenv(name, default).strip()


def withhold_sensitive(rows: list[dict]) -> list[dict]:
    for row in rows:
        if SENSITIVE_FACT.search(row["fact"]):
            row["data"] = WITHHELD
    return rows


class LedgerRepository:
    def __init__(self) -> None:
        self.password = read_secret("LEDGER_DB_PASSWORD")
        self.config = {
            "host": os.getenv("LEDGER_DB_HOST", "db"),
            "port": int(os.getenv("LEDGER_DB_PORT", "3306")),
            "database": os.getenv("LEDGER_DB_NAME", "ledger"),
            "user": os.getenv("LEDGER_DB_USER", "ledger_mcp"),
            "password": self.password,
            "charset": "utf8mb4",
            "use_pure": True,
        }

    @contextmanager
    def connection(self) -> Iterator[mysql.connector.MySQLConnection]:
        connection = mysql.connector.connect(**self.config)
        try:
            yield connection
        finally:
            connection.close()

    def ping(self) -> bool:
        try:
            with self.connection() as connection:
                with connection.cursor(dictionary=True) as cursor:
                    cursor.execute("SELECT 1 AS ok")
                    cursor.fetchone()
            return True
        except mysql.connector.Error:
            return False

    def dashboard(self) -> dict:
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute("SELECT COUNT(*) AS hosts FROM hosts")
                hosts = cursor.fetchone()["hosts"]
                cursor.execute("SELECT COUNT(*) AS facts FROM facts")
                facts = cursor.fetchone()["facts"]
                cursor.execute("SELECT COUNT(*) AS changes FROM changes")
                changes = cursor.fetchone()["changes"]
                cursor.execute("SELECT COUNT(*) AS servers FROM servers")
                servers = cursor.fetchone()["servers"]
                cursor.execute("SELECT COUNT(*) AS reports FROM reports")
                reports = cursor.fetchone()["reports"]
                cursor.execute("SELECT COUNT(*) AS services FROM services")
                services = cursor.fetchone()["services"]
                cursor.execute("SELECT COUNT(*) AS packages FROM packages")
                packages = cursor.fetchone()["packages"]
        return {"hosts": hosts, "facts": facts, "changes": changes, "servers": servers, "reports": reports, "services": services, "packages": packages}

    def list_servers(self, limit: int = 100) -> list[dict]:
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute("SELECT id, name, uuid, ip, url, lastseen, auth_ok FROM servers ORDER BY name LIMIT %s", (limit,))
                return cursor.fetchall()

    def list_hosts(self, hostname: str = "", limit: int = 100) -> list[dict]:
        sql = "SELECT id, hostname, time FROM hosts"
        params: list[object] = []
        if hostname:
            sql += " WHERE hostname LIKE %s"
            params.append(f"%{hostname}%")
        sql += " ORDER BY hostname LIMIT %s"
        params.append(limit)
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()

    def query_facts(self, host: str = "", fact: str = "", limit: int = 100) -> list[dict]:
        sql = "SELECT h.hostname, f.fact, f.type, f.data, f.time FROM facts f JOIN hosts h ON h.id = f.host WHERE 1=1"
        params: list[object] = []
        if host:
            sql += " AND h.hostname LIKE %s"
            params.append(f"%{host}%")
        if fact:
            sql += " AND f.fact LIKE %s"
            params.append(f"%{fact}%")
        sql += " ORDER BY h.hostname, f.fact LIMIT %s"
        params.append(limit)
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(sql, params)
                rows = cursor.fetchall()
        return withhold_sensitive(rows)

    def system_facts(self, host: str = "", limit: int = 25) -> tuple[list[dict], bool]:
        return self._host_facts(host, limit, facts.SYSTEM_FACTS, facts.system_facts)

    def hardware_facts(self, host: str = "", limit: int = 25) -> tuple[list[dict], bool]:
        return self._host_facts(host, limit, facts.HARDWARE_FACTS, facts.hardware_facts)

    def network_facts(self, host: str = "", limit: int = 25) -> tuple[list[dict], bool]:
        return self._host_facts(host, limit, facts.NETWORK_FACTS, None)

    def _host_facts(self, host: str, limit: int, names: tuple[str, ...], shape: Callable[[list[dict]], dict] | None) -> tuple[list[dict], bool]:
        """Return shaped facts per host, and whether more hosts matched than the limit."""
        hosts = self.list_hosts(host, limit + 1)
        result = []
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                for item in hosts[:limit]:
                    rows = self._select_facts(cursor, item["id"], names)
                    if shape:
                        shaped = shape(rows)
                    else:
                        interfaces = [facts.interface_fact(name) for name in facts.interface_names(rows)]
                        shaped = facts.network_facts(rows, self._select_facts(cursor, item["id"], interfaces) if interfaces else [])
                    result.append({"hostname": item["hostname"], "time": min((row["time"] or 0 for row in rows), default=None), **shaped})
        return result, len(hosts) > limit

    @staticmethod
    def _select_facts(cursor, host_id: int, names: Sequence[str]) -> list[dict]:
        # "/" is the character after ".", so each range covers "name.*" and uses the (host, fact) key.
        conditions = " OR ".join(["f.fact = %s OR (f.fact >= %s AND f.fact < %s)"] * len(names))
        params: list[object] = [host_id]
        for name in names:
            params += [name, f"{name}.", f"{name}/"]
        cursor.execute(f"SELECT f.fact, f.data, f.time FROM facts f WHERE f.host = %s AND ({conditions}) ORDER BY f.fact", params)
        return facts.current_rows(withhold_sensitive(cursor.fetchall()))

    def query_changes(self, host: str = "", server: str = "", since: int = 0, limit: int = 100, include_results: bool = False) -> list[dict]:
        result_column = ", c.res" if include_results else ""
        sql = (
            "SELECT c.id, c.server, h.hostname, c.time, c.job, c.playbook, c.play, c.role, c.task, "
            f"c.task_action{result_column} FROM changes c JOIN hosts h ON h.id = c.host WHERE 1=1"
        )
        params: list[object] = []
        if host:
            sql += " AND h.hostname LIKE %s"
            params.append(f"%{host}%")
        if server:
            sql += " AND c.server LIKE %s"
            params.append(f"%{server}%")
        if since:
            sql += " AND c.time >= %s"
            params.append(since)
        sql += " ORDER BY c.time DESC, c.id DESC LIMIT %s"
        params.append(limit)
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()

    def list_services(self, host: str = "", name: str = "", state: str = "", status: str = "", source: str = "", limit: int = 100) -> list[dict]:
        sql = "SELECT h.hostname, s.name, s.state, s.status, s.source FROM services s JOIN hosts h ON h.id = s.host WHERE 1=1"
        params: list[object] = []
        if host:
            sql += " AND h.hostname LIKE %s"
            params.append(f"%{host}%")
        if name:
            sql += " AND s.name LIKE %s"
            params.append(f"%{name}%")
        if state:
            sql += " AND s.state LIKE %s"
            params.append(f"%{state}%")
        if status:
            sql += " AND s.status LIKE %s"
            params.append(f"%{status}%")
        if source:
            sql += " AND s.source LIKE %s"
            params.append(f"%{source}%")
        sql += " ORDER BY h.hostname, s.name LIMIT %s"
        params.append(limit)
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()

    def list_packages(self, host: str = "", name: str = "", arch: str = "", source: str = "", limit: int = 100) -> list[dict]:
        sql = "SELECT h.hostname, p.name, p.version, p.release, p.epoch, p.arch, p.source, p.check FROM packages p JOIN hosts h ON h.id = p.host WHERE 1=1"
        params: list[object] = []
        if host:
            sql += " AND h.hostname LIKE %s"
            params.append(f"%{host}%")
        if name:
            sql += " AND p.name LIKE %s"
            params.append(f"%{name}%")
        if arch:
            sql += " AND p.arch LIKE %s"
            params.append(f"%{arch}%")
        if source:
            sql += " AND p.source LIKE %s"
            params.append(f"%{source}%")
        sql += " ORDER BY h.hostname, p.name LIMIT %s"
        params.append(limit)
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()
