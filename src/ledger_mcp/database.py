from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import mysql.connector


def read_secret(name: str, default: str = "") -> str:
    file_name = os.getenv(f"{name}_FILE")
    if file_name:
        value = Path(file_name).read_text(encoding="utf-8").strip()
        if value:
            return value
    return os.getenv(name, default).strip()


class LedgerRepository:
    def __init__(self) -> None:
        self.password = read_secret("LEDGER_DB_PASSWORD")
        self.config = {
            "host": os.getenv("LEDGER_DB_HOST", "db"),
            "port": int(os.getenv("LEDGER_DB_PORT", "3306")),
            "database": os.getenv("LEDGER_DB_NAME", "ledger"),
            "user": os.getenv("LEDGER_DB_USER", "ledger"),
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
                return cursor.fetchall()

    def query_changes(self, host: str = "", server: str = "", since: int = 0, limit: int = 100) -> list[dict]:
        sql = (
            "SELECT c.id, c.server, h.hostname, c.time, c.job, c.playbook, c.play, c.role, c.task, "
            "c.task_action, c.res FROM changes c JOIN hosts h ON h.id = c.host WHERE 1=1"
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

    def list_jobs(self, hostname: str = "", limit: int = 100) -> list[dict]:
        sql = "SELECT id, job, server, job_template_id, timestamp, host, name, job_type, inventory, project, actor, `limit` FROM jobs WHERE 1=1"
        params: list[object] = []
        if hostname:
            sql += " AND host LIKE %s"
            params.append(f"%{hostname}%")
        sql += " ORDER BY id DESC LIMIT %s"
        params.append(limit)
        with self.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()
