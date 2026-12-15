"""Normalize kernel messages from the M1 read-only journal export."""
from datetime import datetime, timezone
from ipaddress import IPv4Address


def deny_rows(entries):
    for entry in entries:
        message = entry.get("MESSAGE", "")
        if entry.get("_TRANSPORT") != "kernel" or not message.startswith("fw PROD->BKUP DENY "):
            continue
        tokens = message.split()
        fields = dict(token.split("=", 1) for token in tokens if "=" in token)
        dst = str(IPv4Address(fields["DST"]))
        if "DPT" in fields:
            dst += ":" + fields["DPT"]
        protocol = fields["PROTO"]
        if protocol == "TCP" and "SYN" in tokens:
            protocol = "TCP_SYN"
        yield {
            "schema": "deny/1", "source": "fw", "card": "S4",
            "ts": datetime.now(timezone.utc).isoformat(),
            "src": str(IPv4Address(fields["SRC"])), "dst": dst,
            "action": protocol + "_PROD_TO_BKUP", "result": "DENIED",
            "detail": entry["__CURSOR"],
        }
