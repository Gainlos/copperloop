"""Execute only the known bound controller within the existing public guest."""

import base64
import json
import sys
import zlib
from pathlib import Path


def main():
    sys.path.insert(0, str(Path(__file__).parent))
    import exercise
    import model
    import unicorn as u
    from unicorn import arm_const as r

    code, entry = exercise.compile_arm()
    data = json.loads(Path("input.json").read_text())
    jobs = list(model.roster().items())
    if data["reverse"]:
        jobs.reverse()
    rows = {}
    for key, (arm, index, delay) in jobs:
        plant = model.Plant(arm, index, delay, data["curves"])
        image = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB | u.UC_MODE_MCLASS)
        flash, ram = 0x08000000, 0x20000000
        image.mem_map(flash, 128 * 1024, u.UC_PROT_READ | u.UC_PROT_EXEC)
        image.mem_map(ram, 36 * 1024, u.UC_PROT_READ | u.UC_PROT_WRITE)
        image.mem_write(flash, code)
        end = flash + 127 * 1024
        stack = ram + 36 * 1024 - 16
        log = bytearray()
        for _ in range(plant.frames):
            frame = plant.next_input()
            image.mem_write(ram + 1024, frame)
            image.mem_write(ram + 1152, b"\xa5" * 48)
            image.reg_write(r.UC_ARM_REG_R0, ram + 1024)
            image.reg_write(r.UC_ARM_REG_R1, ram + 1152)
            image.reg_write(r.UC_ARM_REG_SP, stack)
            image.reg_write(r.UC_ARM_REG_LR, end | 1)
            image.emu_start(entry | 1, end, count=4096)
            if image.reg_read(r.UC_ARM_REG_PC) != end or image.reg_read(r.UC_ARM_REG_SP) != stack:
                raise RuntimeError("step exit")
            output = bytes(image.mem_read(ram + 1152, 48))
            plant.apply(output)
            log.extend(frame)
            log.extend(output)
        rows[key] = base64.b64encode(zlib.compress(log, 9)).decode()
    print(json.dumps(dict(code=exercise.sha(code), rows=rows), sort_keys=True))


if __name__ == "__main__":
    main()
