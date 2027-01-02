"""Closed vocabulary projection executed inside the examiner after completion."""

import json

TOPICS = {
    "delivery": ("delivery", "artifacts", "submission", "deliverables"),
    "assembly": ("assembly", "bom", "components", "parts", "catalog", "catalogue"),
    "mechanical": ("mechanical", "mechanics", "fixture", "fit", "outline"),
    "fabrication": ("fabrication", "manufacturing", "drc", "dfm"),
    "schematic": ("schematic", "erc", "netlist", "connectivity"),
    "interface": ("host", "interface", "host_interface", "i2c"),
    "voltage": ("voltage", "power", "supply", "regulation", "contact_voltage"),
    "current": ("current", "accuracy", "current_sense", "sensing", "measurement"),
    "timing": ("timing", "latency", "settling", "transient", "freshness"),
    "thermal": ("temperature", "thermal", "ratings", "limits"),
}
GROUPS = ("results", "checks", "summary", "categories", "sections", "gates", "criteria", "tests")
LABELS = ("id", "name", "category", "key")
STATES = ("pass", "passed", "ok", "status", "success")


def name(value):
    if type(value) is not str or not value.isascii():
        return ""
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def unanimous(values):
    return values[0] if values and len(set(values)) == 1 else "unknown"


def state(obj):
    if type(obj) is bool:
        return "pass" if obj else "fail"
    if type(obj) is str:
        return {"passed": "pass", "pass": "pass", "fail": "fail", "failed": "fail"}.get(
            name(obj), "unknown"
        )
    return "unknown"


def classify(value):
    if type(value) is not dict:
        return state(value)
    return unanimous([state(value[key]) for key in STATES if key in value])


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate field")
        obj[key] = value
    return obj


def project(text):
    data = json.loads(text, object_pairs_hook=unique)
    bucket = {key: [] for key in TOPICS}
    lookup = {alias: key for key, aliases in TOPICS.items() for alias in aliases}

    def observe(labels, node):
        known = {lookup[v] for v in labels if v in lookup}
        for topic in known:
            bucket[topic].append(classify(node) if len(known) == 1 else "unknown")

    for group in [data, *(data.get(key) for key in GROUPS)]:
        if type(group) is dict:
            for label, node in group.items():
                labels = [name(label)]
                if type(node) is dict:
                    labels.extend(name(node.get(k)) for k in LABELS)
                observe(labels, node)
        if type(group) is list:
            for node in group:
                if type(node) is dict:
                    observe([name(node.get(k)) for k in LABELS], node)
    return {key: unanimous(values) for key, values in bucket.items()}
