package com.astrenclient.mize.core;

import java.util.concurrent.ThreadLocalRandom;

/**
 * Curated pool of funny Minecraft-style yellow bouncing splash texts for AstrenTitleScreen.
 * Uses the exact vanilla Minecraft sinusoidal bounce formula and -20 deg tilt.
 */
public final class MizeSplashes {
    private MizeSplashes() {}

    public static final String[] SPLASHES = {
        "Yaaay!",
        "0% paywalls, 100% FPS!",
        "98\u00B0C? Not anymore!",
        "FPS go brrrrr!",
        "Right Shift for HUD!",
        "Powered by Ember!",
        "Free LAN with e4mc!",
        "26.4 Ready!",
        "No server lock-in!",
        "Also try Terraria!",
        "Certified Creeper-Free!",
        "Touch grass... in Minecraft!",
        "Now with 22 optimizations!",
        "Zero blur, maximum chill!",
        "May contain traces of Redstone!",
        "Built for Fedora & Windows!",
        "Clean-room MIT!",
        "My fans finally stopped screaming!",
        "Chunks loaded at warp speed!",
        "Click me for another splash!",
        "No coins, no store, just craft!",
        "Ember Slate > Purple Slop!",
        "100% organic pixels!",
        "Now with 100% more blocks!",
        "Don't dig straight down!",
        "Herobrine was NOT invited!",
        "Smooth as butter!",
        "GC pauses? Never heard of them!",
        "RAM trimmed to perfection!",
        "Your CPU says thank you!",
        "Crafted with AstrenMize!",
        "Zero telemetry, zero drama!",
        "Press F3 to flex your FPS!",
        "More frames than your monitor!",
        "Villager approved! Hmm!",
        "Diamonds are at Y=-59!",
        "Sleep in the Nether! (Don't)",
        "Water bucket clutch ready!",
        "Keep calm and punch trees!",
        "No microtransactions inside!",
        "Asymmetric & proud!",
        "Smoother than a freshly mined chunk!",
        "10/10 would mine again!",
        "Now with funny yellow text!",
        "Hello from Cairo!",
        "Endermen hate this one trick!",
        "Warden-proof frame pacing!",
        "FastMath LUT engaged!",
        "Open-source forever!",
        "GG EZ!"
    };

    public static int count() {
        return SPLASHES.length;
    }

    public static String pickRandom() {
        return SPLASHES[ThreadLocalRandom.current().nextInt(SPLASHES.length)];
    }

    public static String pickByIndex(int index) {
        int len = SPLASHES.length;
        int safe = ((index % len) + len) % len;
        return SPLASHES[safe];
    }

    public static String cycleNext(String current) {
        if (current == null || current.isEmpty()) {
            return SPLASHES[0];
        }
        for (int i = 0; i < SPLASHES.length; i++) {
            if (SPLASHES[i].equals(current)) {
                return SPLASHES[(i + 1) % SPLASHES.length];
            }
        }
        return pickRandom();
    }

    /**
     * Exact vanilla Minecraft TitleScreen splash bounce scale formula.
     *
     * @param timeMillis current monotonic or wall-clock time in milliseconds
     * @param textWidth  pixel width of the splash string in the current font
     * @return scale factor for rendering the tilted yellow splash text
     */
    public static float pulseScale(long timeMillis, int textWidth) {
        float safeWidth = Math.max(24.0f, (float) textWidth);
        float fitted = Math.max(0.76f, Math.min(1.32f, 1.55f * 100.0f / (safeWidth + 32.0f)));
        double phase = (double) (Math.abs(timeMillis) % 1000L) / 1000.0 * (Math.PI * 2.0);
        float bounce = 1.0f - Math.abs((float) Math.sin(phase)) * 0.08f;
        return fitted * bounce;
    }
}
