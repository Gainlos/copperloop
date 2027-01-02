unsigned step(unsigned adc, unsigned state) {
    (void)state;
    return adc >= 512;
}
