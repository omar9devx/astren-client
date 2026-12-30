package com.astrenclient.mize.core;

/**
 * Ember Slate visual system for AstrenMize in-game screens (zero purple, zero blur overhead).
 */
public final class MizeTheme {
    private MizeTheme() {}

    // Core Ember Slate palette
    public static final int BG_VOID         = 0xFF0A0D12;
    public static final int BG_PANEL        = 0xE611161F;
    public static final int BG_CARD         = 0xCC161C27;
    public static final int BG_CARD_HOVER   = 0xE61E2634;
    public static final int BG_ELEVATED     = 0xFF1A2230;
    public static final int BORDER_SUBTLE   = 0x29FFFFFF;
    public static final int BORDER_STRONG   = 0x47FFFFFF;
    public static final int TOP_SPECULAR    = 0x1AFFFFFF;

    public static final int ACCENT_EMBER    = 0xFFF97316;
    public static final int ACCENT_GLOW     = 0xFFFB923C;
    public static final int ACCENT_EMERALD  = 0xFF10B981;
    public static final int ACCENT_SKY      = 0xFF38BDF8;
    public static final int ACCENT_GOLD     = 0xFFF59E0B;
    public static final int ACCENT_CRIMSON  = 0xFFEF4444;
    public static final int ACCENT_SHIFTER  = 0xFFC8F560;

    public static final int TEXT_PRIMARY    = 0xFFF8FAFC;
    public static final int TEXT_SECONDARY  = 0xFF94A3B8;
    public static final int TEXT_MUTED      = 0xFF64748B;

    public enum BackdropTheme {
        EMBER_NIGHT(
            "ember_night", "Ember Night",
            0xFF07090E, 0xFF131118, 0xFF28160F,
            ACCENT_EMBER, 0xFFFB923C,
            0xFF171319, 0xFF110E14, 0xFF0B090D,
            0xEEFB923C, true, -1.0f
        ),
        ARCTIC_FROST(
            "arctic_frost", "Arctic Frost",
            0xFF060C16, 0xFF0D1D30, 0xFF16324A,
            ACCENT_SKY, 0xFF7DD3FC,
            0xFF102438, 0xFF0B1A29, 0xFF07111C,
            0xCCBAE6FD, true, 1.0f
        ),
        CARBON_STEALTH(
            "carbon_stealth", "Carbon Stealth",
            0xFF07090C, 0xFF0E1419, 0xFF122320,
            ACCENT_EMERALD, 0xFF34D399,
            0xFF101C1B, 0xFF0B1415, 0xFF080E10,
            0xAA34D399, true, -0.45f
        ),
        VANILLA_CLEAN(
            "vanilla_clean", "Vanilla Clean",
            0xFF0C1524, 0xFF18283D, 0xFF243B55,
            ACCENT_EMBER, 0xFFFDE68A,
            0xFF1B2B25, 0xFF13201B, 0xFF0C1411,
            0x00000000, false, 0.0f
        );

        public final String id;
        public final String label;
        public final int topColor;
        public final int midColor;
        public final int bottomColor;
        public final int accentColor;
        public final int sunColor;
        public final int ridge1Color;
        public final int ridge2Color;
        public final int ridge3Color;
        public final int particleColor;
        public final boolean particlesEnabled;
        public final float particleDirY; // -1 rising embers, +1 falling snow

        BackdropTheme(String id, String label,
                      int topColor, int midColor, int bottomColor,
                      int accentColor, int sunColor,
                      int ridge1Color, int ridge2Color, int ridge3Color,
                      int particleColor, boolean particlesEnabled, float particleDirY) {
            this.id = id;
            this.label = label;
            this.topColor = topColor;
            this.midColor = midColor;
            this.bottomColor = bottomColor;
            this.accentColor = accentColor;
            this.sunColor = sunColor;
            this.ridge1Color = ridge1Color;
            this.ridge2Color = ridge2Color;
            this.ridge3Color = ridge3Color;
            this.particleColor = particleColor;
            this.particlesEnabled = particlesEnabled;
            this.particleDirY = particleDirY;
        }

        public static BackdropTheme byId(String id) {
            if (id == null) return EMBER_NIGHT;
            for (BackdropTheme t : values()) {
                if (t.id.equalsIgnoreCase(id.trim())) return t;
            }
            return EMBER_NIGHT;
        }

        public BackdropTheme next() {
            BackdropTheme[] all = values();
            return all[(this.ordinal() + 1) % all.length];
        }
    }

    public static float clamp01(float v) {
        return v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v);
    }

    public static int withAlpha(int argb, float alpha01) {
        int a = Math.round(clamp01(alpha01) * 255.0f) & 0xFF;
        return (a << 24) | (argb & 0x00FFFFFF);
    }

    public static int lerp(int c0, int c1, float t) {
        float k = clamp01(t);
        int a0 = (c0 >>> 24) & 0xFF, r0 = (c0 >>> 16) & 0xFF, g0 = (c0 >>> 8) & 0xFF, b0 = c0 & 0xFF;
        int a1 = (c1 >>> 24) & 0xFF, r1 = (c1 >>> 16) & 0xFF, g1 = (c1 >>> 8) & 0xFF, b1 = c1 & 0xFF;
        int a = Math.round(a0 + (a1 - a0) * k);
        int r = Math.round(r0 + (r1 - r0) * k);
        int g = Math.round(g0 + (g1 - g0) * k);
        int b = Math.round(b0 + (b1 - b0) * k);
        return (a << 24) | (r << 16) | (g << 8) | b;
    }
}
