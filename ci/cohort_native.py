"""Run the locked scorer locally and delegate only KiCad and ngspice to offline Docker."""

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="A local build of Dockerfile.kicad")
    parser.add_argument("--out", required=True, type=Path, help="New private output directory")
    parser.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        help="cohort score, budget score, adjudicate run or blind grade args",
    )
    opts = parser.parse_args()
    args = opts.args
    if args[:2] not in (
        ["cohort", "score"],
        ["blind", "grade"],
        ["budget", "score"],
        ["adjudicate", "run"],
    ) or any(a.startswith("--out") for a in args):
        parser.error(
            "expected cohort score, budget score, adjudicate run or blind grade arguments without --out"
        )
    out = opts.out.resolve()
    os.umask(0o077)
    out.parent.mkdir(exist_ok=True, parents=True)
    if out.exists():
        raise FileExistsError(out)
    docker = shutil.which("docker")
    if not docker or not Path(docker).is_absolute():
        parser.error("install Docker or specify an absolute PATH")
    # Mount only a new output directory. No private inputs, credentials or socket.
    with TemporaryDirectory(dir=out.parent) as tmp:
        base = Path(tmp)
        mount = base / "work"
        mount.mkdir()
        launch = [
            docker,
            "run",
            "--pull=never",
            "--rm",
            "-d",
            "--platform",
            "linux/amd64",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--network",
            "none",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "-e",
            "HOME=/tmp",
            "-e",
            "XDG_CONFIG_HOME=/tmp/config",
            "-e",
            "XDG_CACHE_HOME=/tmp/cache",
            "-e",
            "LC_ALL=C",
            "-v",
            f"{mount}:/work:rw",
            "-w",
            "/work",
            "--entrypoint",
            "sleep",
            opts.image,
            "infinity",
        ]
        cid = subprocess.check_output(launch, text=True).strip()
        try:
            for tool in ("kicad-cli", "ngspice"):
                # The SPICE subprocess deliberately has a scrubbed PATH and HOME.
                cli = shlex.join([docker, "exec", "-w"])
                cmd = shlex.join([cid, tool])
                path = base / tool
                path.write_text(
                    "#!/bin/sh\nset -eu\n"
                    f"export HOME={shlex.quote(str(Path.home()))}\n"
                    f"root={shlex.quote(str(mount))}\n"
                    'dir=/work\ncase "$PWD" in\n'
                    '  "$root"/*) dir="/work/${PWD#"$root"/}" ;;\n'
                    '  *) case "$*" in version|"-n --version") ;; *) exit 2 ;; esac ;;\n'
                    "esac\n"
                    f'exec {cli} "$dir" {cmd} "$@"\n'
                )
                path.chmod(0o700)
            env = dict(
                os.environ, TMPDIR=str(mount), PATH=os.pathsep.join([str(base), os.environ["PATH"]])
            )
            result = subprocess.run(
                [
                    str(Path(sys.executable).with_name("copperloop")),
                    *args,
                    "--out",
                    str(mount / "grades"),
                ],
                env=env,
                check=False,
            )
        finally:
            subprocess.run([docker, "rm", "-f", cid], stdout=subprocess.DEVNULL, check=True)
            if (mount / "grades").exists():
                (mount / "grades").rename(out)
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
