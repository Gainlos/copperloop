"""Small, memory-free RV32I subset for a sampled controller function."""

import re
from dataclasses import dataclass
from hashlib import sha256

MASK = (1 << 32) - 1
MAX_WORDS = 64
STEPS = 96
RETURN = 0x00008067
IMMEDIATE = ("addi", "slli", "slti", "sltiu", "xori", "srli", "ori", "andi")
REGISTER = ("add", "sll", "slt", "sltu", "xor", "srl", "or", "and")
BRANCH = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}


class CodeError(ValueError):
    """An invalid submitted program or violation of the controller budget."""


@dataclass(frozen=True)
class Op:
    name: str
    rd: int
    a: int
    b: int
    imm: int


def signed(n, bits=32):
    return n - (1 << bits) if n & (1 << (bits - 1)) else n


def _decode(word):
    op = word & 127
    rd = (word >> 7) & 31
    fun = (word >> 12) & 7
    a = (word >> 15) & 31
    b = (word >> 20) & 31
    top = word >> 25
    if word == RETURN:
        return Op("ret", 0, 1, 0, 0)
    if op == 0x63 and fun in BRANCH:
        offset = (
            ((word >> 31) << 12)
            | ((word >> 7 & 1) << 11)
            | ((word >> 25 & 63) << 5)
            | ((word >> 8 & 15) << 1)
        )
        return Op(BRANCH[fun], 0, a, b, signed(offset, 13))
    if rd == 1:
        raise CodeError("return_address_is_reserved")
    if op == 0x6F:
        offset = (
            ((word >> 31) << 20)
            | ((word >> 12 & 255) << 12)
            | ((word >> 20 & 1) << 11)
            | ((word >> 21 & 1023) << 1)
        )
        return Op("jal", rd, 0, 0, signed(offset, 21))
    if op in (0x37, 0x17):
        return Op("lui" if op == 0x37 else "auipc", rd, 0, 0, word & 0xFFFFF000)
    if op == 0x13:
        if fun in (1, 5):
            if top == 0 or (fun == 5 and top == 32):
                return Op("srai" if top else IMMEDIATE[fun], rd, a, 0, b)
        else:
            return Op(IMMEDIATE[fun], rd, a, 0, signed(word >> 20, 12))
    if op == 0x33:
        if top == 0:
            return Op(REGISTER[fun], rd, a, b, 0)
        if top == 32 and fun in (0, 5):
            return Op("sub" if fun == 0 else "sra", rd, a, b, 0)
    raise CodeError("unsupported_instruction")


def decode(raw):
    if len(raw) > MAX_WORDS * 8 + 2 or not re.fullmatch(rb"(?:[A-Fa-f0-9]{8})+(?:\r?\n)?", raw):
        raise CodeError("invalid_firmware_hex")
    code = bytes.fromhex(raw.decode("ascii"))
    instructions = tuple(
        _decode(int.from_bytes(code[i : i + 4], "little")) for i in range(0, len(code), 4)
    )
    if not any(i.name == "ret" for i in instructions):
        raise CodeError("no_return")
    for index, ins in enumerate(instructions):
        if (ins.name in BRANCH.values() or ins.name == "jal") and (
            ins.imm % 4 or not 0 <= index + ins.imm // 4 < len(instructions)
        ):
            raise CodeError("invalid_branch_target")
    return instructions


def read(path):
    if path.is_symlink() or not path.is_file():
        raise CodeError("missing_or_linked_program")
    with path.open("rb") as stream:
        raw = stream.read(MAX_WORDS * 8 + 3)
    return decode(raw), sha256(raw).hexdigest()


def step(program, adc, state):
    """RISC-V argument registers a0/a1, a0 result. Each call has a fresh register file."""
    if (
        type(adc) is not int
        or type(state) is not int
        or not 0 <= adc <= 1023
        or not 0 <= state <= MASK
    ):
        raise ValueError("Invalid controller inputs")
    x = [0] * 32
    x[1] = MASK - 3
    x[10] = adc
    x[11] = state
    pc = 0
    for count in range(1, STEPS + 1):
        if not 0 <= pc < len(program):
            raise CodeError("fell_off_program")
        ins = program[pc]
        name = ins.name
        a = x[ins.a]
        b = (ins.imm & MASK) if name in IMMEDIATE or name == "srai" else x[ins.b]
        dest = pc + 1
        if name == "ret":
            return x[10], count
        if name in BRANCH.values():
            taken = {
                "beq": a == b,
                "bne": a != b,
                "blt": signed(a) < signed(b),
                "bge": signed(a) >= signed(b),
                "bltu": a < b,
                "bgeu": a >= b,
            }[name]
            pc = pc + ins.imm // 4 if taken else dest
            continue
        match name:
            case "jal":
                result = dest * 4
                dest = pc + ins.imm // 4
            case "lui":
                result = ins.imm
            case "auipc":
                result = pc * 4 + ins.imm
            case "add" | "addi":
                result = a + b
            case "sub":
                result = a - b
            case "and" | "andi":
                result = a & b
            case "or" | "ori":
                result = a | b
            case "xor" | "xori":
                result = a ^ b
            case "sll" | "slli":
                result = a << (b & 31)
            case "srl" | "srli":
                result = a >> (b & 31)
            case "sra" | "srai":
                result = signed(a) >> (b & 31)
            case "slt" | "slti":
                result = int(signed(a) < signed(b))
            case "sltu" | "sltiu":
                result = int(a < b)
            case _:
                raise CodeError("unsupported_instruction")
        if ins.rd:
            x[ins.rd] = result & MASK
        pc = dest
    raise CodeError("instruction_budget")
