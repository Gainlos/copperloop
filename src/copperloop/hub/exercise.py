"""Cross-compile and execute the *bundled* finite controller and fixed mutations."""

import base64
import hashlib
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

if __package__:
    from . import vectors
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import vectors

FILES = ("hub.c", "hub.h", "exercise.py", "vectors.py")
MUTATIONS = {
    "residual": ("t-s.dead>=200u && good", "good"),
    "unplugged": ("out->odr[1]=b;", "out->odr[1]=0*b;"),
    "stale": ("in->service_write_seq>s.write", "in->service_write_seq!=0"),
    "sense": ("in->adc[10]>=48 && in->adc[10]<=320", "1"),
    "wrong-address": ("0xACCF0000u", "0xACCE0000u"),
    "dead-time": ("t-s.dead>=150u", "t-s.dead>=100u"),
    "deadline": ("t-s.start>3000u", "t-s.start>3500u"),
    "rollover": ("if (++s.service_id==0) s.service_id=1;", "++s.service_id;"),
    "budget": (" : 750;", " : 0;"),
    "scanner": (
        "in->acc2_service_en && !s.scan_trip && !s.service_trip",
        "in->acc2_service_en && !s.service_trip",
    ),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    return {k: sha(Path(__file__).with_name(k).read_bytes()) for k in FILES}


def mutate(name, source):
    if name == "original":
        return source
    before, after = MUTATIONS[name]
    if source.count(before) != 1:
        raise ValueError("ambiguous mutation")
    return source.replace(before, after)


def run(*cmd, data=b""):
    return subprocess.run(cmd, input=data, capture_output=True, check=True, timeout=10).stdout


def compile_arm():
    gcc = "arm-none-eabi-gcc"
    run(
        gcc,
        "-mcpu=cortex-m0plus",
        "-mthumb",
        "-mfloat-abi=soft",
        "-Os",
        "-std=c11",
        "-ffreestanding",
        "-fno-builtin",
        "-nostdlib",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wl,--entry=hub_step,-Ttext=0x08000000,-Tbss=0x20000000",
        "-o",
        "firmware.elf",
        "hub.c",
    )
    run("arm-none-eabi-objcopy", "-O", "binary", "-j", ".text", "firmware.elf", "firmware.bin")
    lines = run("arm-none-eabi-nm", "firmware.elf").decode().splitlines()
    (entry,) = [int(line.split()[0], 16) for line in lines if line.endswith(" T hub_step")]
    if run("arm-none-eabi-nm", "-u", "firmware.elf").strip():
        raise RuntimeError("unresolved")
    code = Path("firmware.bin").read_bytes()
    return code, entry


def compile_x86():
    run(
        "gcc",
        "-ffreestanding",
        "-fno-builtin",
        "-fno-pie",
        "-no-pie",
        "-nostdlib",
        "-fno-stack-protector",
        "-Wl,--entry=hub_step,-Ttext=0x08000000,-Tbss=0x20000000",
        "-O2",
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-o",
        "host.elf",
        "candidate.c",
    )
    run("objcopy", "-O", "binary", "-j", ".text", "-j", ".rodata", "host.elf", "host.bin")
    lines = run("nm", "host.elf").decode().splitlines()
    (entry,) = [int(line.split()[0], 16) for line in lines if line.endswith(" T hub_step")]
    return Path("host.bin").read_bytes(), entry


def emulate(code, entry, steps, *, arm=True):
    import unicorn as u
    from unicorn import arm_const as r
    from unicorn import x86_const as x

    cpu = (
        u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB | u.UC_MODE_MCLASS)
        if arm
        else u.Uc(u.UC_ARCH_X86, u.UC_MODE_64)
    )
    flash = 0x08000000
    ram = 0x20000000
    cpu.mem_map(flash, 128 * 1024, u.UC_PROT_READ | u.UC_PROT_EXEC)
    cpu.mem_write(flash, code)
    cpu.mem_map(ram, 36 * 1024, u.UC_PROT_READ | u.UC_PROT_WRITE)
    end = flash + 127 * 1024
    arg = ram + 1024
    output = arg + 128
    stack = ram + 36 * 1024 - 16
    replies = bytearray()
    for frame, _ in steps:
        cpu.mem_write(arg, frame)
        cpu.mem_write(output, b"\xa5" * 48)
        registers = (
            (
                (r.UC_ARM_REG_R0, arg),
                (r.UC_ARM_REG_R1, output),
                (r.UC_ARM_REG_SP, stack),
                (r.UC_ARM_REG_LR, end | 1),
            )
            if arm
            else (
                (x.UC_X86_REG_RDI, arg),
                (x.UC_X86_REG_RSI, output),
                (x.UC_X86_REG_RSP, stack - 8),
            )
        )
        if not arm:
            cpu.mem_write(stack - 8, struct.pack("<Q", end))
        for reg, val in registers:
            cpu.reg_write(reg, val)
        cpu.emu_start(entry | int(arm), end, count=4096)
        if (
            cpu.reg_read(r.UC_ARM_REG_PC if arm else x.UC_X86_REG_RIP) != end
            or cpu.reg_read(r.UC_ARM_REG_SP if arm else x.UC_X86_REG_RSP) != stack
        ):
            raise RuntimeError("step exit")
        replies += cpu.mem_read(output, 48)
    return bytes(replies)


def pack(raw):
    return base64.b64encode(zlib.compress(raw, 9)).decode("ascii")


def assess(script, raw):
    if len(raw) != 48 * len(script.steps):
        raise RuntimeError("frame count")
    first = None
    failed = 0
    for i, (frame, expected) in enumerate(script.steps):
        wrong = vectors.violations(frame, expected, raw[i * 48 : i * 48 + 48])
        if wrong:
            failed += 1
            if first is None:
                first = dict(frame=i, fields=wrong)
    return dict(
        frames=len(script.steps), failed=failed, first=first, output=sha(raw), wire=pack(raw)
    )


def replay():
    import unicorn

    code, entry = compile_arm()
    tests = dict(vectors.scenarios())
    results = {}
    for arm in ("original", *MUTATIONS):
        Path("candidate.c").write_text(mutate(arm, Path("hub.c").read_text()))
        native = compile_x86()
        rows = {}
        for name, script in tests.items():
            data = emulate(*native, script.steps, arm=False)
            row = assess(script, data)
            if arm == "original":
                other = emulate(code, entry, script.steps)
                row.update(
                    arm_sha256=sha(other),
                    arm_wire=pack(other),
                    differences=sum(
                        a != b
                        for a, b in zip(
                            struct.iter_unpack("48s", data),
                            struct.iter_unpack("48s", other),
                            strict=True,
                        )
                    ),
                )
            rows[name] = row
        results[arm] = rows
    return dict(
        files=sources(),
        compiler=run("arm-none-eabi-gcc", "-dumpfullversion").decode().strip(),
        gcc=run("gcc", "-dumpfullversion").decode().strip(),
        unicorn=unicorn.__version__,
        text_bytes=len(code),
        text_sha256=sha(code),
        results=results,
    )


if __name__ == "__main__" and sys.argv[1:] == ["--guest"]:
    print(json.dumps(replay()))
