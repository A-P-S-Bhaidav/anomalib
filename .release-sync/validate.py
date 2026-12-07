from pathlib import Path
import json
import os
import subprocess
import xml.etree.ElementTree as ET

workspace = Path.cwd()
inputs = workspace / ".release-sync"
temp = Path(os.environ["RUNNER_TEMP"])
manifest = json.loads((inputs / "manifest.json").read_text())
upstream = manifest["upstream_sha"]
assert sorted(case["number"] for case in manifest["cases"]) == [3889, 3897, 3900, 3906, 3914, 3945]
failures = []

for record in manifest["cases"]:
    number = record["number"]
    tree = temp / f"anomalib-pr-{number}"
    subprocess.run(["git", "worktree", "add", "--detach", tree, upstream], check=True)
    subprocess.run(
        ["git", "-C", tree, "apply", "--index", "-"],
        input=record["patch"], text=True, check=True,
    )
    actual_tree = subprocess.check_output(["git", "-C", tree, "write-tree"], text=True).strip()
    assert actual_tree == record["tree_sha"], (number, actual_tree, record["tree_sha"])
    for file, expected in record["file_blobs"].items():
        actual = subprocess.check_output(
            ["git", "-C", tree, "rev-parse", f":{file}"], text=True
        ).strip()
        assert actual == expected, (number, file, expected, actual)

    environment = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(workspace / ".venv"), "PYTHONPATH": str(tree / "src")}
    junit = temp / f"anomalib-pr-{number}.xml"
    subprocess.run(["python", str(tree / ".github/scripts/check_pr_title.py"), record["title"]], check=True)
    print(f"PR {number} verified exact tree for {record['head_sha']}", flush=True)
    result = subprocess.run(
        ["uv", "run", "--no-sync", "pytest", "-q", "-m", "cpu and not network", f"--junitxml={junit}", *record["tests"]],
        cwd=tree,
        env=environment,
        check=False,
    )
    if junit.exists():
        suite = ET.parse(junit).find("testsuite")
        assert suite is not None
        counts = {k: int(suite.attrib[k]) for k in ("tests", "failures", "errors", "skipped")}
        passed = counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"]
        print(f"PR {number} CPU result: {passed} passed, {counts['failures']} failed, {counts['errors']} errors, {counts['skipped']} skipped", flush=True)
        assert passed > 0
    if result.returncode != 0:
        failures.append(number)

if failures:
    raise SystemExit(f"Linux CPU regression failures on PRs {failures}")
subprocess.run(
    ["uv", "build", "--wheel", "--no-sources", "--out-dir", temp / "anomalib-dist"],
    cwd=temp / "anomalib-pr-3900",
    check=True,
)
