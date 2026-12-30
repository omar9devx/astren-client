package com.astrenclient.mize.core;

/**
 * Zero-allocation 4096-entry sine/cosine lookup table for AstrenMize particle & entity math.
 */
public final class FastMathLut {
    private static final int SIZE = 4096;
    private static final int MASK = SIZE - 1;
    private static final float RAD_TO_INDEX = (float) (SIZE / (Math.PI * 2.0));
    private static final float[] SIN_TABLE = new float[SIZE];

    static {
        for (int i = 0; i < SIZE; i++) {
            SIN_TABLE[i] = (float) Math.sin((i * Math.PI * 2.0) / SIZE);
        }
    }

    private FastMathLut() {}

    public static float sin(float radians) {
        return SIN_TABLE[(int) (radians * RAD_TO_INDEX) & MASK];
    }

    public static float cos(float radians) {
        return SIN_TABLE[((int) (radians * RAD_TO_INDEX) + (SIZE >> 2)) & MASK];
    }
}
