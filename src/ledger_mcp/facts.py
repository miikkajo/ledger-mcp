from __future__ import annotations

import re

SYSTEM_FACTS = (
    "ansible_distribution", "ansible_distribution_version", "ansible_distribution_release", "ansible_os_family",
    "ansible_system", "ansible_kernel", "ansible_architecture",
    "ansible_hostname", "ansible_fqdn", "ansible_domain",
    "ansible_date_time", "ansible_uptime_seconds",
    "ansible_service_mgr", "ansible_pkg_mgr", "ansible_python_version", "ansible_selinux", "ansible_apparmor",
)
CPU_FACTS = (
    "ansible_processor", "ansible_processor_count", "ansible_processor_cores",
    "ansible_processor_threads_per_core", "ansible_processor_vcpus",
)
MEMORY_FACTS = ("ansible_memtotal_mb", "ansible_memfree_mb", "ansible_swaptotal_mb", "ansible_swapfree_mb")
PLATFORM_FACTS = (
    "ansible_system_vendor", "ansible_product_name", "ansible_product_serial", "ansible_bios_version",
    "ansible_form_factor", "ansible_virtualization_type", "ansible_virtualization_role",
)
HARDWARE_FACTS = PLATFORM_FACTS + CPU_FACTS + MEMORY_FACTS + ("ansible_devices", "ansible_mounts")
DEFAULT_ROUTE_FACTS = ("ansible_default_ipv4", "ansible_default_ipv6")
NETWORK_FACTS = DEFAULT_ROUTE_FACTS + ("ansible_dns", "ansible_ip_addresses", "ansible_interfaces")

DATE_TIME_FIELDS = ("date", "time", "tz", "tz_offset", "epoch", "iso8601")
DEFAULT_ROUTE_FIELDS = ("address", "gateway", "interface", "netmask", "prefix")
DEVICE_FIELDS = ("size", "model", "vendor", "serial", "rotational")
MOUNT_FIELDS = ("mount", "device", "fstype", "options", "size_total", "size_available")
INTERFACE_FIELDS = (
    "type", "active", "macaddress", "mtu", "speed", "ipv4", "ipv4_secondaries", "ipv6", "interfaces", "slaves",
)

INTEGER_FIELDS = {
    "uptime_seconds", "epoch", "processor_count", "processor_cores", "processor_threads_per_core", "processor_vcpus",
    "memtotal_mb", "memfree_mb", "swaptotal_mb", "swapfree_mb", "size_total", "size_available", "rotational", "mtu", "speed",
}


def current_rows(rows: list[dict]) -> list[dict]:
    """Drop rows left behind by earlier gathers.

    Ledger updates facts in place and never removes them, so a list that shrank keeps its old
    tail. One gather writes all rows of a fact with the same time.
    """
    newest: dict[str, int] = {}
    for row in rows:
        name = row["fact"].split(".", 1)[0]
        newest[name] = max(newest.get(name, 0), row["time"] or 0)
    return [row for row in rows if (row["time"] or 0) == newest[row["fact"].split(".", 1)[0]]]


def nest(rows: list[dict]) -> dict:
    """Rebuild the structure Ledger flattened into dotted names."""
    tree: dict = {}
    for row in rows:
        *parents, leaf = row["fact"].split(".")
        node = tree
        for part in parents:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                break
            node = child
        else:
            node.setdefault(leaf, row["data"])
    return {key: to_lists(value) for key, value in tree.items()}


def to_lists(value):
    if not isinstance(value, dict):
        return value
    if value and all(key.isdecimal() for key in value):
        return [to_lists(value[key]) for key in sorted(value, key=int)]
    return {key: to_lists(item) for key, item in value.items()}


def pick(source, fields: tuple[str, ...]) -> dict:
    """Keep the listed fields that have a value, without the ansible_ prefix."""
    result = {}
    if not isinstance(source, dict):
        return result
    for field in fields:
        value = source.get(field)
        if value in (None, "", "NA"):
            continue
        name = field.removeprefix("ansible_")
        result[name] = convert(name, value)
    return result


def convert(name: str, value):
    if value in ("true", "false"):
        return value == "true"
    if name in INTEGER_FIELDS and isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value):
        return int(value)
    return value


def system_facts(rows: list[dict]) -> dict:
    tree = nest(rows)
    result = pick(tree, SYSTEM_FACTS)
    if "hostname" in result:
        # "hostname" is the name Ledger knows the host by, which can differ.
        result["ansible_hostname"] = result.pop("hostname")
    if "date_time" in result:
        result["date_time"] = pick(result["date_time"], DATE_TIME_FIELDS)
    return result


def hardware_facts(rows: list[dict]) -> dict:
    tree = nest(rows)
    cpu = pick(tree, CPU_FACTS)
    if isinstance(cpu.get("processor"), list):
        # Linux reports index, vendor and model for every thread.
        models = [item for item in cpu.pop("processor") if isinstance(item, str) and not item.isdecimal()]
        if models:
            cpu["processor"] = list(dict.fromkeys(models))
    return {
        "platform": pick(tree, PLATFORM_FACTS),
        "cpu": cpu,
        "memory": pick(tree, MEMORY_FACTS),
        "devices": devices(tree.get("ansible_devices")),
        "mounts": [pick(mount, MOUNT_FIELDS) for mount in as_list(tree.get("ansible_mounts"))],
    }


def devices(source) -> dict:
    result = {}
    if not isinstance(source, dict):
        return result
    for name, device in source.items():
        entry = pick(device, DEVICE_FIELDS)
        if str(entry.get("size", "")).startswith("0.00 "):
            continue
        partitions = device.get("partitions") if isinstance(device, dict) else None
        if isinstance(partitions, dict):
            entry["partitions"] = {key: value.get("size") for key, value in partitions.items() if isinstance(value, dict)}
        result[name] = entry
    return result


def as_list(value) -> list:
    return value if isinstance(value, list) else []


def interface_fact(name: str) -> str:
    """Name of the fact holding an interface's details, as Ansible and Ledger spell it."""
    return "ansible_" + re.sub(r"[^A-Za-z0-9_.]", "", re.sub(r"[-:]", "_", name))


def interface_names(rows: list[dict]) -> list[str]:
    return [row["data"] for row in rows if re.fullmatch(r"ansible_interfaces\.[0-9]+", row["fact"]) and row["data"]]


def network_facts(rows: list[dict], interface_rows: list[dict]) -> dict:
    # Default routes are gathered with the interfaces; an older one no longer exists.
    gathered = max((row["time"] or 0 for row in rows if row["fact"].startswith("ansible_interfaces.")), default=0)
    rows = [row for row in rows if not row["fact"].startswith("ansible_default_ipv") or (row["time"] or 0) >= gathered]
    tree = nest(rows)
    result = {}
    for field in DEFAULT_ROUTE_FACTS:
        route = pick(tree.get(field), DEFAULT_ROUTE_FIELDS)
        if route:
            result[field.removeprefix("ansible_")] = route
    result.update(pick(tree, ("ansible_dns", "ansible_ip_addresses")))

    names = interface_names(rows)
    if not names:
        # Windows lists the details directly in ansible_interfaces.
        result["interfaces"] = as_list(tree.get("ansible_interfaces"))
        return result

    # Longest first, so that eth0.10 is not read as part of eth0.
    prefixes = sorted({interface_fact(name) + "." for name in names}, key=len, reverse=True)
    grouped: dict[str, list[dict]] = {}
    for row in interface_rows:
        prefix = next((item for item in prefixes if row["fact"].startswith(item)), None)
        if prefix:
            grouped.setdefault(prefix, []).append({**row, "fact": row["fact"][len(prefix):]})
    result["interfaces"] = [
        {"device": name, **pick(nest(grouped.get(interface_fact(name) + ".", [])), INTERFACE_FIELDS)}
        for name in sorted(names)
    ]
    return result
