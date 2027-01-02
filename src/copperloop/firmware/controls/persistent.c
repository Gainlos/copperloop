unsigned step(unsigned adc, unsigned state) {
    unsigned pressed = state & 1u;
    unsigned count = state >> 1;
    if (pressed ? adc > 310 : adc < 710) return pressed;
    if (count >= 2) return pressed ^ 1u;
    return state + 2u;
}
