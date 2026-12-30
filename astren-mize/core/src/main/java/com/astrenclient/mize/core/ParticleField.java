package com.astrenclient.mize.core;

/**
 * Zero-allocation primitive particle field for AstrenTitleScreen (rising embers or falling snow).
 */
public final class ParticleField {
    public static final int COUNT = 48;

    private final float[] px = new float[COUNT];
    private final float[] py = new float[COUNT];
    private final float[] speed = new float[COUNT];
    private final float[] drift = new float[COUNT];
    private final float[] phase = new float[COUNT];
    private final int[] size = new int[COUNT];
    private final float[] alpha = new float[COUNT];
    private float time = 0.0f;

    public ParticleField() {
        int seed = 0x5A3C9E17;
        for (int i = 0; i < COUNT; i++) {
            seed = nextRand(seed);
            px[i] = ((seed >>> 8) & 0xFFFF) / 65535.0f;
            seed = nextRand(seed);
            py[i] = ((seed >>> 8) & 0xFFFF) / 65535.0f;
            seed = nextRand(seed);
            speed[i] = 0.025f + (((seed >>> 8) & 0xFFFF) / 65535.0f) * 0.065f;
            seed = nextRand(seed);
            drift[i] = 0.008f + (((seed >>> 8) & 0xFFFF) / 65535.0f) * 0.018f;
            seed = nextRand(seed);
            phase[i] = (((seed >>> 8) & 0xFFFF) / 65535.0f) * 6.2831853f;
            size[i] = (i % 5 == 0) ? 3 : ((i % 2 == 0) ? 2 : 1);
            alpha[i] = 0.25f + (i % 7) * 0.09f;
        }
    }

    private static int nextRand(int s) {
        s ^= (s << 13);
        s ^= (s >>> 17);
        s ^= (s << 5);
        return s;
    }

    public void step(float dtSec, float dirY) {
        float dt = Math.max(0.0f, Math.min(0.05f, dtSec));
        time += dt;
        for (int i = 0; i < COUNT; i++) {
            py[i] += dirY * speed[i] * dt;
            px[i] += FastMathLut.sin(time * 1.1f + phase[i]) * drift[i] * dt;
            if (py[i] < -0.02f) py[i] = 1.02f;
            if (py[i] > 1.02f) py[i] = -0.02f;
            if (px[i] < -0.02f) px[i] = 1.02f;
            if (px[i] > 1.02f) px[i] = -0.02f;
        }
    }

    public float x(int i) { return px[i]; }
    public float y(int i) { return py[i]; }
    public int size(int i) { return size[i]; }
    public float alpha(int i) { return alpha[i]; }
}
