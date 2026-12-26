"""Summarize a calibration run."""


def render(root, data):
    print(data["statistics"])
    print(f"Tasks: {root / 'tasks'}")
