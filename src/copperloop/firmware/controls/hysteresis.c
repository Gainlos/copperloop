unsigned step(unsigned adc, unsigned state) {
    if (adc >= 710) return 1;
    if (adc <= 310) return 0;
    return state & 1u;
}
