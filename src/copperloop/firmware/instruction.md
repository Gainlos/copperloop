# W01 · Debounce an instrument input

Deliver two files, `design.json` and `firmware.hex`. The circuit must pass the D02 front-end specification. The downstream controller must reject disturbances in both directions and follow real presses and releases with bounded latency. The starter has an empty board and a program returning zero. Only these two files are collected.

### Signals and timing

Read `requirements.json`. Every independent stimulus begins at 0 V. At each entry in transitions_us, VIN alternates between 0 and 3.3 V with a linear 1 µs edge. The OUT load remains fixed during each trace. The ADC samples OUT every 250 µs starting at the specified phase until stop_us, excluding the end. Saturate the voltage ratio OUT/3.3 to [0, 1], multiply by 1023 and round half up. Test every combination of load, phase, nominal parts and all independent tolerance endpoints. Every test starts in state zero.

The controller must toggle its output exactly once per valid_edges_us entry, starting with a low-to-high transition. Each output transition must occur between 1,000 and 2,600 µs after its input event, including endpoints. No additional output transitions are allowed. No episode index, timestamp or test labels are available to the controller.

### Controller interface

Submit the raw little-endian bytes of one function as a single ASCII hexadecimal line. An optional final newline is allowed. A sample calls `unsigned step(unsigned adc, unsigned state)`. The previous 32-bit return value is the new state input. Its least significant bit drives the output. Read adc from a0 (x10) and state from a1 (x11). Return the next state in a0. The program counter starts at byte zero. x0 is always zero. The return address x1 is reserved and initialized to 0xfffffffc. All other registers start at zero on every call. Arithmetic wraps to 32 bits.

A call can execute at most 96 instructions including the final return. A program can contain at most 64 words. Only these RV32I instructions are supported.

- Integer register operations add, sub, and, or, xor, slt, sltu, sll, srl and sra, and the corresponding standard immediate forms.
- Branches beq, bne, blt, bge, bltu and bgeu, plus jal, lui and auipc.
- The exact return instruction `jalr x0, 0(x1)`, encoded as the bytes `67800000`. All branch targets must be aligned and within the function. No memory, compressed instructions, system calls, external symbols or other jumps.

Use a byte encoder or an RV32I assembler. The grader interprets only these bytes. The function cannot access the file system, load addresses or write controller state outside the returned word. The controller environment does not model an actual microcontroller's peripherals, oscillator tolerances or execution time.
