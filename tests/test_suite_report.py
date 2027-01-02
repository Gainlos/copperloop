import json
from itertools import product

from copperloop.replacement import spec
from copperloop.suite import report


def test_embedded_archive_cannot_close_script():
    data = {"strings": ["</script><script>throw 1</script>", "<body>", '"', "&", "中文"]}
    html = report.page(data)
    assert "__BENCHMARK_DATA__" not in html
    assert "default-src 'none'" in html
    embedded = html.split('type="application/json">', 1)[1].split("</script>", 1)[0]
    assert "<" not in embedded
    assert json.loads(embedded) == data


def test_explorer_has_one_affordable_solution():
    d = report.explorer()
    options = d["options"]
    assert len(options) == 3 and all(len(values) == 32 for values in options.values())
    permitted = [[r for r in rows if all(r["gates"].values())] for rows in options.values()]
    successful = []
    for rows in product(*permitted):
        total = sum(spec.CATALOG[row["sku"]].cents * spec.LOT for row in rows)
        codes = [r["sku"] for r in rows]
        if total <= spec.BUDGET and all(
            codes.count(c) * spec.LOT <= spec.CATALOG[c].stock for c in codes
        ):
            successful.append(
                {key: [row["sku"], row["angle"]] for key, row in zip(options, rows, strict=True)}
            )
    assert successful == [d["controls"]["joint"]]
