package com.astrenclient.mize.core;

/**
 * Zero-allocation 64-frame ring buffer tracking real-time Average FPS, 1% Low FPS,
 * frame time (ms), and stability Perf Grade (S+ / S / A / B / C).
 */
public final class LivePerfTelemetry {
    private static final int WINDOW = 64;
    private final long[] frameNanos = new long[WINDOW];
    private int cursor = 0;
    private int samples = 0;
    private long lastTickNanos = 0L;

    public void recordFrameNanos(long dtNanos) {
        long clamped = Math.max(250_000L, Math.min(250_000_000L, dtNanos));
        frameNanos[cursor] = clamped;
        cursor = (cursor + 1) & (WINDOW - 1);
        if (samples < WINDOW) samples++;
    }

    public void markFrame() {
        long now = System.nanoTime();
        if (lastTickNanos != 0L) {
            recordFrameNanos(now - lastTickNanos);
        }
        lastTickNanos = now;
    }

    public int avgFps() {
        if (samples == 0) return 0;
        long sum = 0L;
        for (int i = 0; i < samples; i++) sum += frameNanos[i];
        double avgSec = (sum / (double) samples) / 1_000_000_000.0;
        return avgSec > 0.0 ? (int) Math.round(1.0 / avgSec) : 0;
    }

    /** Computes 1% Low FPS (worst frame in the 64-frame window) with zero heap allocation. */
    public int onePercentLowFps() {
        if (samples == 0) return 0;
        long worst = 0L;
        for (int i = 0; i < samples; i++) {
            if (frameNanos[i] > worst) worst = frameNanos[i];
        }
        double worstSec = worst / 1_000_000_000.0;
        return worstSec > 0.0 ? (int) Math.round(1.0 / worstSec) : 0;
    }

    public float avgFrameMs() {
        if (samples == 0) return 0.0f;
        long sum = 0L;
        for (int i = 0; i < samples; i++) sum += frameNanos[i];
        return (float) ((sum / (double) samples) / 1_000_000.0);
    }

    public String perfGrade() {
        int low = onePercentLowFps();
        if (low >= 120) return "S+";
        if (low >= 75) return "S";
        if (low >= 50) return "A";
        if (low >= 30) return "B";
        return "C";
    }
}
