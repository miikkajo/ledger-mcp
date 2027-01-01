import pytest

from ledger_mcp import facts, server
from ledger_mcp.database import WITHHELD, LedgerRepository
from test_redaction import repository


def rows(values, time=100):
    return [{"fact": fact, "data": data, "time": time} for fact, data in values.items()]


def test_nest_orders_lists_numerically():
    tree = facts.nest(rows({"a.10": "k", "a.2": "c", "b.x.y": "1"}))
    assert tree == {"a": ["c", "k"], "b": {"x": {"y": "1"}}}


def test_current_rows_drops_leftovers_of_the_same_fact_only():
    old = rows({"ansible_mounts.1.mount": "/gone", "ansible_kernel": "6.1"}, time=50)
    new = rows({"ansible_mounts.0.mount": "/"})
    assert [row["fact"] for row in facts.current_rows(old + new)] == ["ansible_kernel", "ansible_mounts.0.mount"]


def test_system_facts_keep_versions_as_text():
    result = facts.system_facts(rows({
        "ansible_distribution_version": "22",
        "ansible_uptime_seconds": "60",
        "ansible_domain": "",
        "ansible_date_time.epoch": "1769010645",
        "ansible_date_time.weekday": "Friday",
    }))
    assert result == {"distribution_version": "22", "uptime_seconds": 60, "date_time": {"epoch": 1769010645}}


def test_hardware_facts():
    result = facts.hardware_facts(rows({
        "ansible_processor.0": "0",
        "ansible_processor.1": "GenuineIntel",
        "ansible_processor.2": "Xeon",
        "ansible_processor.3": "1",
        "ansible_processor.4": "GenuineIntel",
        "ansible_processor.5": "Xeon",
        "ansible_memtotal_mb": "16384",
        "ansible_bios_version": "NA",
        "ansible_devices.sda.size": "100.00 GB",
        "ansible_devices.sda.links.ids.0": "ata-x",
        "ansible_devices.sda.partitions.sda1.size": "99.00 GB",
        "ansible_devices.loop0.size": "0.00 Bytes",
        "ansible_mounts.0.mount": "/",
        "ansible_mounts.0.size_total": "107374182400",
        "ansible_mounts.0.inode_used": "5",
    }))
    assert result == {
        "platform": {},
        "cpu": {"processor": ["GenuineIntel", "Xeon"]},
        "memory": {"memtotal_mb": 16384},
        "devices": {"sda": {"size": "100.00 GB", "partitions": {"sda1": "99.00 GB"}}},
        "mounts": [{"mount": "/", "size_total": 107374182400}],
    }


def test_network_facts_match_interfaces_to_their_details():
    base = rows({
        "ansible_default_ipv4.gateway": "192.168.1.1",
        "ansible_interfaces.0": "eth0",
        "ansible_interfaces.1": "eth0.10",
        "ansible_interfaces.2": "br-lan",
    }) + rows({"ansible_default_ipv6.gateway": "fe80::1"}, time=50)
    details = rows({
        "ansible_eth0.active": "true",
        "ansible_eth0.10.ipv4.address": "10.0.0.1",
        "ansible_br_lan.mtu": "1500",
        "ansible_br_lan.promisc": "false",
    })
    assert facts.network_facts(base, details) == {
        "default_ipv4": {"gateway": "192.168.1.1"},
        "interfaces": [
            {"device": "br-lan", "mtu": 1500},
            {"device": "eth0", "active": True},
            {"device": "eth0.10", "ipv4": {"address": "10.0.0.1"}},
        ],
    }


def test_network_facts_accept_windows_interfaces():
    result = facts.network_facts(rows({"ansible_interfaces.0.interface_name": "Ethernet"}), [])
    assert result == {"interfaces": [{"interface_name": "Ethernet"}]}


def test_select_facts_withholds_sensitive_values(monkeypatch):
    _, cursor = repository(monkeypatch, rows({"ansible_token0.mtu": "1500"}))
    assert LedgerRepository._select_facts(cursor, 1, ["ansible_token0"])[0]["data"] == WITHHELD


@pytest.mark.parametrize("tool", [server.ledger_system_facts, server.ledger_hardware_facts, server.ledger_network_facts])
def test_tools_report_truncation(monkeypatch, tool):
    repo, cursor = repository(monkeypatch, [])
    cursor.fetchall.side_effect = [[{"id": 1, "hostname": "a"}, {"id": 2, "hostname": "b"}], []]
    monkeypatch.setattr(server, "repo", repo)
    result = tool(limit=1)
    assert (result["count"], result["truncated"]) == (1, True)
    assert result["hosts"][0]["hostname"] == "a"
    assert result["hosts"][0]["time"] is None


def test_system_facts_keep_the_ledger_hostname(monkeypatch):
    repo, cursor = repository(monkeypatch, [])
    cursor.fetchall.side_effect = [[{"id": 1, "hostname": "web1.example.com"}], rows({"ansible_hostname": "web1"})]
    hosts, _ = repo.system_facts()
    assert hosts == [{"hostname": "web1.example.com", "time": 100, "ansible_hostname": "web1"}]
