package com.astrenclient.mize.render;

import com.astrenclient.mize.core.CapePreset;
import com.astrenclient.mize.core.FastMathLut;
import com.astrenclient.mize.core.MizeLogoSprite;
import com.astrenclient.mize.core.MizeSplashes;
import com.astrenclient.mize.core.MizeTheme;
import com.astrenclient.mize.core.ParticleField;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;

/**
 * Pro-Player Flagship Ember Slate renderer for AstrenMize on Minecraft 26.4+ (GuiGraphicsExtractor).
 * Features:
 * - Living 3-layer parallax Voxel Twilight Panorama (Milky Way stars, shooting star, sunset bloom,
 *   3D-shaded drifting clouds, snow-tipped far peaks, glowing Beacon beam, animated waterfall,
 *   Minecraft Citadel with waving Ember banner, twilight mirror lake with sun ripples, spruce trees,
 *   flickering campfire with rising smoke, and embers/snow particles)
 * - Official Minecraft 3D cracked-stone ASTREN / CLIENT logo with Creeper cutout in 'A'
 * - Sculpted gradient primary CTA, twin suite cards, 7x7 pixel icons, and compact utility dock
 */
public final class MizeDraw {
    private MizeDraw() {}

    // Precomputed deterministic starfield + faint diagonal Milky Way dust band
    private static final int STAR_COUNT = 64;
    private static final float[] STAR_X = new float[STAR_COUNT];
    private static final float[] STAR_Y = new float[STAR_COUNT];
    private static final float[] STAR_PHASE = new float[STAR_COUNT];
    private static final float[] STAR_BRIGHT = new float[STAR_COUNT];
    private static final boolean[] STAR_BIG = new boolean[STAR_COUNT];

    // Layered 3D-shaded drifting Minecraft clouds: {x, y, w, h, speed, depth}
    private static final float[][] CLOUDS = {
        { 0.42f, 0.13f, 62f,  9f, 0.0030f, 0.5f },
        { 0.74f, 0.09f, 78f, 11f, 0.0024f, 0.4f },
        { 0.58f, 0.24f, 48f,  7f, 0.0042f, 0.8f },
        { 0.88f, 0.19f, 56f,  9f, 0.0035f, 0.7f },
        { 0.32f, 0.21f, 42f,  6f, 0.0038f, 0.6f },
        { 0.66f, 0.31f, 36f,  5f, 0.0052f, 1.0f }
    };

    private static final int[] FAR_H = {
        16,22,30,26,42,56,48,34,24,30,44,62,76,66,46,36,54,70,60,42,28,38,52,42,30,24
    };
    private static final int[] MID_H = {
        32,40,28,20,18,26,38,32,20,14,22,36,44,32,20,28,44,56,50,38,24,32,46,52,44,36
    };
    private static final int[] FG_H = {
        22,16,12,8,6,4,0,0,0,0,0,0,0,6,12,18,28,36,38,34,30,36,44,50,46,42
    };

    // Crisp 7x7 vector pixel icons
    public static final String[] ICON_PLAY    = {"100000","110000","111100","111111","111100","110000","100000"};
    public static final String[] ICON_GLOBE   = {"011110","101101","111111","101101","111111","101101","011110"};
    public static final String[] ICON_LAN     = {"0011100","0100010","1001001","0010100","0001000","0001000","0011100"};
    public static final String[] ICON_BOLT    = {"001110","011100","111110","001110","001100","011000","110000"};
    public static final String[] ICON_SLIDERS = {"1111111","0100000","1111111","0000100","1111111","0010000","0000000"};
    public static final String[] ICON_PACK    = {"0111110","1000001","1111111","1001001","1001001","1000001","0111110"};
    public static final String[] ICON_LANG    = {"0011100","0101010","1111111","1001001","1111111","0101010","0011100"};
    public static final String[] ICON_GEAR    = {"0010100","0111110","1101011","0110110","1101011","0111110","0010100"};
    public static final String[] ICON_POWER   = {"0001000","0101010","1001001","1001001","1000001","0100010","0011100"};
    public static final String[] ICON_CHEVRON = {"100","110","011","110","100"};

    private static final String[] PLAYER_HEAD_MAP = {
        "HHHHHHHH",
        "HHHHHHHH",
        "HHSSSSHH",
        "HSSSSSSH",
        "SWAWWAWS",
        "SSSSSSSS",
        "SSBBBBSS",
        "SSSMMMSS"
    };

    static {
        for (int i = 0; i < STAR_COUNT; i++) {
            boolean inBand = i >= 42;
            float bandT = (i - 42) / 22.0f;
            STAR_X[i] = inBand
                ? (0.38f + bandT * 0.60f + (float) Math.sin(i * 3.7) * 0.04f)
                : ((i * 0.6180339887f) % 1.0f);
            STAR_Y[i] = inBand
                ? (0.04f + bandT * 0.26f + (float) Math.cos(i * 5.1) * 0.035f)
                : (0.02f + ((i * 0.2931f) % 0.44f));
            STAR_PHASE[i] = i * 1.73f;
            STAR_BRIGHT[i] = inBand ? (0.18f + (i % 4) * 0.10f) : (0.28f + (i % 5) * 0.15f);
            STAR_BIG[i] = !inBand && (i % 8 == 0);
        }
    }

    public static void drawCenteredText(GuiGraphicsExtractor g, Font font, String text, int cx, int y, int color, boolean shadow) {
        if (text == null || text.isEmpty()) return;
        int tw = font.width(text);
        g.text(font, text, cx - tw / 2, y, color, shadow);
    }

    public static void drawIcon(GuiGraphicsExtractor g, String[] icon, int x, int y, int argb) {
        if (icon == null || (argb >>> 24) == 0) return;
        for (int r = 0; r < icon.length; r++) {
            String row = icon[r];
            for (int c = 0; c < row.length(); c++) {
                if (row.charAt(c) == '1') {
                    g.fill(x + c, y + r, x + c + 1, y + r + 1, argb);
                }
            }
        }
    }

    public static void drawPlayerHead(GuiGraphicsExtractor g, int x, int y, int pxSize, int accent) {
        for (int r = 0; r < 8; r++) {
            String row = PLAYER_HEAD_MAP[r];
            for (int c = 0; c < 8; c++) {
                int col = switch (row.charAt(c)) {
                    case 'H' -> 0xFF2B1D14;
                    case 'S' -> 0xFFD9A077;
                    case 'W' -> 0xFFFFFFFF;
                    case 'A' -> accent;
                    case 'B' -> 0xFF8C5A3C;
                    default  -> 0xFF6B3E26;
                };
                int rx = x + c * pxSize;
                int ry = y + r * pxSize;
                g.fill(rx, ry, rx + pxSize, ry + pxSize, col);
            }
        }
    }

    public static void drawGrassBlockIcon(GuiGraphicsExtractor g, int x, int y) {
        g.fill(x, y, x + 10, y + 3, 0xFF4ADE80);
        g.fill(x, y + 3, x + 10, y + 10, 0xFF855533);
        g.fill(x, y + 3, x + 3, y + 5, 0xFF22C55E);
        g.fill(x + 5, y + 3, x + 8, y + 4, 0xFF22C55E);
        g.fill(x + 2, y + 6, x + 4, y + 8, 0xFF6E4326);
        g.fill(x + 6, y + 7, x + 9, y + 9, 0xFF6E4326);
        g.fill(x, y, x + 10, y + 1, 0xFF86EFAC);
    }

    public static void roundedRect(GuiGraphicsExtractor g, int x, int y, int w, int h, int color) {
        if (w <= 0 || h <= 0 || (color >>> 24) == 0) return;
        if (w <= 2 || h <= 2) {
            g.fill(x, y, x + w, y + h, color);
            return;
        }
        g.fill(x + 1, y, x + w - 1, y + 1, color);
        g.fill(x, y + 1, x + w, y + h - 1, color);
        g.fill(x + 1, y + h - 1, x + w - 1, y + h, color);
    }

    public static void panel(GuiGraphicsExtractor g, int x, int y, int w, int h, int bg, int border, boolean specular) {
        roundedRect(g, x, y, w, h, bg);
        if ((border >>> 24) != 0 && w > 2 && h > 2) {
            g.fill(x + 1, y, x + w - 1, y + 1, border);
            g.fill(x + 1, y + h - 1, x + w - 1, y + h, border);
            g.fill(x, y + 1, x + 1, y + h - 1, border);
            g.fill(x + w - 1, y + 1, x + w, y + h - 1, border);
        }
        if (specular && w > 6 && h > 3) {
            g.fill(x + 2, y + 1, x + w - 2, y + 2, MizeTheme.TOP_SPECULAR);
        }
    }

    public static void progressBar(GuiGraphicsExtractor g, int x, int y, int w, int h, float ratio01, int fillCol) {
        float clamped = MizeTheme.clamp01(ratio01);
        roundedRect(g, x, y, w, h, 0x990A0D12);
        int fillW = Math.round((w - 2) * clamped);
        if (fillW > 0 && h > 2) {
            g.fill(x + 1, y + 1, x + 1 + fillW, y + h - 1, fillCol);
        }
    }

    public static void verticalGradient(GuiGraphicsExtractor g, int x, int y, int w, int h, int topColor, int bottomColor, int steps) {
        if (w <= 0 || h <= 0 || steps <= 0) return;
        for (int i = 0; i < steps; i++) {
            int y0 = y + (h * i) / steps;
            int y1 = y + (h * (i + 1)) / steps;
            if (y1 <= y0) continue;
            float t = (i + 0.5f) / (float) steps;
            g.fill(x, y0, x + w, y1, MizeTheme.lerp(topColor, bottomColor, t));
        }
    }

    /** Backwards-compatible 5-arg overload used by AstrenMizeScreen & AstrenWardrobeScreen. */
    public static void backdrop(GuiGraphicsExtractor g, int w, int h, MizeTheme.BackdropTheme theme, ParticleField pf) {
        backdrop(g, w, h, theme, pf, 0.0f, 0.0f, System.currentTimeMillis());
    }

    private static void drawVoxelRange(GuiGraphicsExtractor g, int h, float baseY, int[] heights, int stepW,
                                       int mainCol, int shadeCol, float shiftX, float shiftY,
                                       int rimCol, int sunCol, boolean snowTips) {
        for (int i = 0; i < heights.length; i++) {
            int x0 = (int) Math.floor(i * stepW - shiftX) - 18;
            int x1 = x0 + stepW + 1;
            int topY = (int) Math.floor(baseY - heights[i] - shiftY);
            g.fill(x0, topY, x1, h, mainCol);
            int nextH = (i + 1 < heights.length) ? heights[i + 1] : heights[i];
            if (nextH < heights[i]) {
                int drop = Math.min(26, (heights[i] - nextH) + 6);
                g.fill(x1 - Math.max(3, (int) (stepW * 0.28f)), topY, x1, topY + drop, shadeCol);
            }
            if (heights[i] > 28) {
                g.fill(x0, topY + 12, x1, topY + 13, MizeTheme.withAlpha(shadeCol, 0.45f));
            }
            if ((rimCol >>> 24) != 0) {
                g.fill(x0, topY, x1, topY + 2, rimCol);
            }
            if (snowTips && heights[i] >= 56) {
                g.fill(x0 + 1, topY, x1 - 1, topY + 4, MizeTheme.withAlpha(0xFFE2E8F0, 0.16f));
                g.fill(x0 + 2, topY, x1 - 2, topY + 2, MizeTheme.withAlpha(sunCol, 0.30f));
            }
        }
    }

    private static void drawSpruce(GuiGraphicsExtractor g, int tx, int ty, float s, int col, int sunCol) {
        g.fill(tx - 1, ty - Math.round(4 * s), tx + 2, ty + 2, col);
        g.fill(tx - Math.round(5 * s), ty - Math.round(7 * s), tx + Math.round(6 * s), ty - Math.round(4 * s), col);
        g.fill(tx - Math.round(4 * s), ty - Math.round(11 * s), tx + Math.round(5 * s), ty - Math.round(7 * s), col);
        g.fill(tx - Math.round(2 * s), ty - Math.round(15 * s), tx + Math.round(3 * s), ty - Math.round(11 * s), col);
        g.fill(tx - 1, ty - Math.round(17 * s), tx + 2, ty - Math.round(15 * s), col);
        g.fill(tx - Math.round(2 * s), ty - Math.round(15 * s), tx - Math.round(2 * s) + 1, ty - Math.round(11 * s), MizeTheme.withAlpha(sunCol, 0.20f));
        g.fill(tx - Math.round(4 * s), ty - Math.round(11 * s), tx - Math.round(4 * s) + 1, ty - Math.round(7 * s), MizeTheme.withAlpha(sunCol, 0.16f));
    }

    /** Cinematic 3-layer parallax Voxel Twilight Panorama (100% pure fill quads, zero blur shaders). */
    public static void backdrop(GuiGraphicsExtractor g, int w, int h, MizeTheme.BackdropTheme theme,
                                ParticleField pf, float px, float py, long nowMs) {
        // 1. 24-band twilight sky gradient
        int midY = (int) (h * 0.52f);
        verticalGradient(g, 0, 0, w, midY, theme.topColor, theme.midColor, 14);
        verticalGradient(g, 0, midY, w, h - midY, theme.midColor, theme.bottomColor, 12);

        float tSec = nowMs * 0.001f;

        // 2. Twinkling starfield + subtle cross-glint
        for (int i = 0; i < STAR_COUNT; i++) {
            float tw = 0.38f + 0.62f * FastMathLut.sin(nowMs * 0.0022f + STAR_PHASE[i]);
            int sx = (int) (STAR_X[i] * w - px * 1.8f);
            int sy = (int) (STAR_Y[i] * h - py * 0.9f);
            float a = STAR_BRIGHT[i] * tw;
            g.fill(sx, sy, sx + 1, sy + 1, MizeTheme.withAlpha(0xFFE2E8F0, a));
            if (STAR_BIG[i] && tw > 0.74f) {
                int halo = MizeTheme.withAlpha(0xFFE2E8F0, a * 0.34f);
                g.fill(sx - 1, sy, sx + 2, sy + 1, halo);
                g.fill(sx, sy - 1, sx + 1, sy + 2, halo);
            }
        }

        // 3. Occasional shooting star
        float shootCycle = (nowMs % 7200L) / 7200.0f;
        if (shootCycle < 0.085f) {
            float st = shootCycle / 0.085f;
            int sx = (int) (w * (0.90f - st * 0.24f));
            int sy = (int) (h * (0.07f + st * 0.13f));
            g.fill(sx, sy, sx + 2, sy + 2, MizeTheme.withAlpha(0xFFFFFFFF, (1.0f - st) * 0.92f));
            g.fill(sx + 2, sy - 1, sx + 8, sy, MizeTheme.withAlpha(theme.sunColor, (1.0f - st) * 0.55f));
            g.fill(sx + 8, sy - 2, sx + 15, sy - 1, MizeTheme.withAlpha(theme.accentColor, (1.0f - st) * 0.22f));
        }

        // 4. Wide Sunset Atmospheric Bloom + Crepuscular Rays + Blocky Minecraft Sun
        int sunX = (int) (w * 0.72f - px * 2.8f);
        int sunY = (int) (h * 0.38f - py * 1.8f);
        for (int r = 0; r < 6; r++) {
            int rw = 130 - r * 17;
            int rh = 58 - r * 8;
            g.fill(sunX - rw, sunY - rh, sunX + rw, sunY + rh, MizeTheme.withAlpha(theme.accentColor, 0.022f + r * 0.008f));
        }
        int rayEnd = (int) (h * 0.78f);
        for (int i = -2; i <= 2; i++) {
            int rx = sunX + i * 26;
            g.fill(rx - 7, sunY - 12, rx + 7, rayEnd, MizeTheme.withAlpha(theme.sunColor, 0.018f));
        }
        g.fill(sunX - 18, sunY - 18, sunX + 18, sunY + 18, MizeTheme.withAlpha(theme.sunColor, 0.18f));
        g.fill(sunX - 12, sunY - 12, sunX + 12, sunY + 12, MizeTheme.withAlpha(theme.sunColor, 0.85f));
        g.fill(sunX - 9, sunY - 9, sunX + 9, sunY + 9, 0xFFFFFBEB);

        // 5. Layered 3D-Shaded Minecraft Clouds
        for (float[] cl : CLOUDS) {
            float wrapped = ((cl[0] + tSec * cl[4]) % 1.28f) - 0.14f;
            int cx = (int) (wrapped * w - px * (2.5f + cl[5] * 2.5f));
            int cy = (int) (cl[1] * h - py * (1.0f + cl[5]));
            int cw = (int) cl[2];
            int ch = (int) cl[3];
            g.fill(cx + 8, cy - 3, cx + cw - 10, cy, MizeTheme.withAlpha(0xFFE2E8F0, 0.09f + cl[5] * 0.04f));
            g.fill(cx, cy, cx + cw, cy + ch, MizeTheme.withAlpha(0xFFCBD5E1, 0.10f + cl[5] * 0.05f));
            g.fill(cx + 2, cy + ch - 3, cx + cw - 2, cy + ch - 1, MizeTheme.withAlpha(theme.midColor, 0.25f));
            g.fill(cx + 1, cy + ch - 1, cx + cw - 1, cy + ch + 1, MizeTheme.withAlpha(theme.sunColor, 0.16f + cl[5] * 0.08f));
        }

        // 6. Far Mountain Range + Valley Mist
        int farStep = (int) Math.ceil((w + 48.0) / FAR_H.length);
        drawVoxelRange(g, h, h * 0.72f, FAR_H, farStep, theme.ridge1Color, theme.ridge2Color,
            px * 3.8f, py * 1.4f, MizeTheme.withAlpha(theme.sunColor, 0.18f), theme.sunColor, true);
        g.fill(0, (int) (h * 0.58f), w, (int) (h * 0.74f), MizeTheme.withAlpha(theme.accentColor, 0.045f));
        g.fill(0, (int) (h * 0.64f), w, (int) (h * 0.76f), MizeTheme.withAlpha(theme.bottomColor, 0.22f));

        // 7. Distant Glowing Minecraft Beacon Beam
        int bcnX = (int) (w * 0.56f - px * 5.2f);
        int bcnBot = (int) (h * 0.76f);
        float bcnPulse = 0.75f + 0.25f * FastMathLut.sin(nowMs * 0.004f);
        g.fill(bcnX - 3, 0, bcnX + 4, bcnBot, MizeTheme.withAlpha(theme.accentColor, 0.04f * bcnPulse));
        g.fill(bcnX - 1, 0, bcnX + 2, bcnBot, MizeTheme.withAlpha(theme.sunColor, 0.14f * bcnPulse));
        g.fill(bcnX, 0, bcnX + 1, bcnBot, MizeTheme.withAlpha(0xFFFFFBEB, 0.30f * bcnPulse));

        // 8. Mid Canyon Range + Animated Pixel Waterfall + Minecraft Citadel
        int midStep = (int) Math.ceil((w + 48.0) / MID_H.length);
        drawVoxelRange(g, h, h * 0.80f, MID_H, midStep, theme.ridge2Color, theme.ridge3Color,
            px * 6.8f, py * 2.2f, MizeTheme.withAlpha(theme.accentColor, 0.22f), theme.sunColor, false);

        int wfX = (int) Math.floor(13 * midStep - px * 6.8f) - 10;
        int wfTop = (int) Math.floor(h * 0.80f - 32 - py * 2.2f) + 2;
        int wfBot = (int) Math.floor(h * 0.86f - py * 2.5f);
        g.fill(wfX, wfTop, wfX + 4, wfBot, MizeTheme.withAlpha(MizeTheme.ACCENT_SKY, 0.28f));
        g.fill(wfX + 1, wfTop, wfX + 3, wfBot, MizeTheme.withAlpha(0xFFE0F2FE, 0.36f));
        int wfSpan = Math.max(8, wfBot - wfTop);
        for (int drop = 0; drop < 5; drop++) {
            int dy = wfTop + ((int) (nowMs * 0.032f + drop * 11) % wfSpan);
            g.fill(wfX + (drop & 1) + 1, dy, wfX + (drop & 1) + 2, dy + 3, 0xCCFFFFFF);
        }

        // Voxel Citadel (Keep + Bridge + Side Turret + Waving Ember Flag + Flickering Torch Windows)
        int twX = (int) Math.floor(17 * midStep - px * 6.8f) - 14;
        int twBaseY = (int) Math.floor(h * 0.80f - 56 - py * 2.2f);
        int twCol = theme.ridge2Color;
        g.fill(twX, twBaseY - 26, twX + 18, twBaseY + 6, twCol);
        g.fill(twX - 2, twBaseY - 30, twX + 20, twBaseY - 25, twCol);
        for (int b = 0; b < 3; b++) {
            g.fill(twX - 2 + b * 9, twBaseY - 33, twX + 2 + b * 9, twBaseY - 30, twCol);
            g.fill(twX - 2 + b * 9, twBaseY - 33, twX + 2 + b * 9, twBaseY - 32, MizeTheme.withAlpha(theme.sunColor, 0.30f));
        }
        g.fill(twX + 18, twBaseY - 13, twX + 28, twBaseY - 9, twCol);
        g.fill(twX + 28, twBaseY - 20, twX + 38, twBaseY + 8, twCol);
        g.fill(twX + 27, twBaseY - 23, twX + 39, twBaseY - 19, twCol);
        g.fill(twX + 27, twBaseY - 23, twX + 39, twBaseY - 22, MizeTheme.withAlpha(theme.sunColor, 0.26f));
        int wave = Math.round(FastMathLut.sin(nowMs * 0.006f));
        g.fill(twX + 32, twBaseY - 32, twX + 33, twBaseY - 23, 0xFF94A3B8);
        g.fill(twX + 33, twBaseY - 32, twX + 38, twBaseY - 29, theme.accentColor);
        g.fill(twX + 38, twBaseY - 32 + wave, twX + 41, twBaseY - 29 + wave, MizeTheme.withAlpha(theme.sunColor, 0.85f));
        float twFlick = 0.76f + 0.24f * FastMathLut.sin(nowMs * 0.0085f + 1.2f);
        g.fill(twX + 4, twBaseY - 20, twX + 6, twBaseY - 16, MizeTheme.withAlpha(theme.sunColor, twFlick));
        g.fill(twX + 12, twBaseY - 20, twX + 14, twBaseY - 16, MizeTheme.withAlpha(theme.sunColor, twFlick));
        g.fill(twX + 32, twBaseY - 15, twX + 34, twBaseY - 12, MizeTheme.withAlpha(theme.sunColor, twFlick));
        g.fill(twX + 2, twBaseY - 22, twX + 16, twBaseY - 14, MizeTheme.withAlpha(theme.accentColor, 0.16f * twFlick));

        // 9. Twilight Mirror Lake with Animated Sun Reflections
        int lakeY = (int) Math.floor(h * 0.84f - py * 2.8f);
        verticalGradient(g, 0, lakeY, w, h - lakeY, MizeTheme.lerp(theme.bottomColor, 0xFF06080D, 0.45f), 0xFF05070B, 6);
        g.fill(0, lakeY, w, lakeY + 1, MizeTheme.withAlpha(theme.sunColor, 0.18f));
        for (int row = 0; row < 10; row++) {
            int ry = lakeY + 2 + row * 4;
            if (ry >= h) break;
            int rw = Math.max(8, 36 - row * 2 + Math.round(FastMathLut.sin(nowMs * 0.004f + row * 1.4f) * 6.0f));
            int rx = sunX + Math.round(FastMathLut.cos(nowMs * 0.003f + row) * 3.0f);
            g.fill(rx - rw, ry, rx + rw, ry + 2, MizeTheme.withAlpha(theme.sunColor, Math.max(0.04f, 0.24f - row * 0.02f)));
            if (row < 5) {
                int iw = (int) (rw * 0.4f);
                g.fill(rx - iw, ry, rx + iw, ry + 1, MizeTheme.withAlpha(0xFFFFFBEB, 0.22f - row * 0.03f));
            }
        }

        // 10. Foreground Cliffs + Spruce Pines + Campfire Beacon
        int fgStep = (int) Math.ceil((w + 48.0) / FG_H.length);
        for (int i = 0; i < FG_H.length; i++) {
            if (FG_H[i] <= 0) continue;
            int x0 = (int) Math.floor(i * fgStep - px * 11.0f) - 18;
            int x1 = x0 + fgStep + 1;
            int topY = (int) Math.floor(h * 0.96f - FG_H[i] - py * 3.5f);
            g.fill(x0, topY, x1, h, theme.ridge3Color);
            g.fill(x0, topY, x1, topY + 1, MizeTheme.withAlpha(theme.accentColor, 0.24f));
        }

        drawSpruce(g, (int) (w * 0.62f - px * 11.0f), (int) (h * 0.96f - 18 - py * 3.5f), 1.0f, theme.ridge3Color, theme.sunColor);
        drawSpruce(g, (int) (w * 0.66f - px * 11.0f), (int) (h * 0.96f - 28 - py * 3.5f), 1.35f, theme.ridge3Color, theme.sunColor);
        drawSpruce(g, (int) (w * 0.90f - px * 11.0f), (int) (h * 0.96f - 46 - py * 3.5f), 1.25f, theme.ridge3Color, theme.sunColor);

        // Campfire + stone ring + rising smoke
        int fireX = (int) (w * 0.75f - px * 11.0f);
        int fireY = (int) (h * 0.96f - 38 - py * 3.5f) - 3;
        float flick = 0.72f + 0.28f * FastMathLut.sin(nowMs * 0.011f);
        g.fill(fireX - 13, fireY - 10, fireX + 15, fireY + 11, MizeTheme.withAlpha(theme.accentColor, 0.15f * flick));
        g.fill(fireX - 6, fireY - 5, fireX + 8, fireY + 6, MizeTheme.withAlpha(theme.sunColor, 0.30f * flick));
        g.fill(fireX - 2, fireY + 2, fireX + 4, fireY + 4, 0xFF334155);
        g.fill(fireX, fireY, fireX + 2, fireY + 3, theme.accentColor);
        g.fill(fireX, fireY - 1, fireX + 2, fireY + 1, 0xFFFFFBEB);
        for (int sm = 0; sm < 3; sm++) {
            float sp = ((nowMs * 0.00042f + sm * 0.33f) % 1.0f);
            int smX = fireX + Math.round(FastMathLut.sin(sp * 5.0f + sm) * 2.5f);
            int smY = (int) (fireY - 4 - sp * 22.0f);
            g.fill(smX, smY, smX + 2, smY + 2, MizeTheme.withAlpha(0xFFCBD5E1, (1.0f - sp) * 0.26f));
        }

        // 11. Rising Embers / Snow Particles
        if (theme.particlesEnabled && pf != null) {
            for (int i = 0; i < ParticleField.COUNT; i++) {
                int ex = (int) (pf.x(i) * w - px * 6.0f);
                int ey = (int) (pf.y(i) * h - py * 3.0f);
                int sz = Math.min(2, pf.size(i));
                if (sz == 2) {
                    g.fill(ex - 1, ey - 1, ex + 3, ey + 3, MizeTheme.withAlpha(theme.accentColor, pf.alpha(i) * 0.22f));
                }
                g.fill(ex, ey, ex + sz, ey + sz, MizeTheme.withAlpha(theme.particleColor, pf.alpha(i) * 0.88f));
            }
        }
    }

    private static void drawRleSprite(GuiGraphicsExtractor g, MizeLogoSprite.RleSprite sprite, int x, int y) {
        int[] s = sprite.spans;
        for (int i = 0; i < s.length; i += 4) {
            g.fill(x + s[i], y + s[i + 1], x + s[i + 2], y + s[i + 1] + 1, s[i + 3]);
        }
    }

    /** Official Minecraft 3D Cracked-Stone ASTREN + CLIENT Logo with periodic sheen & v1.0 pill. */
    public static void heroLogoLeft(GuiGraphicsExtractor g, Font font, int x, int topY, int accent, long nowMs) {
        MizeLogoSprite.RleSprite astren = MizeLogoSprite.ASTREN;
        MizeLogoSprite.RleSprite client = MizeLogoSprite.CLIENT;

        g.fill(x + 6, topY + 8, x + astren.width - 6, topY + astren.height + 6, MizeTheme.withAlpha(accent, 0.13f));
        drawRleSprite(g, astren, x, topY);

        float sheenCycle = (nowMs % 5200L) / 5200.0f;
        if (sheenCycle < 0.14f) {
            int sx = x + (int) ((sheenCycle / 0.14f) * (astren.width - 14));
            g.fill(sx, topY + 6, sx + 10, topY + astren.height - 12, 0x1AFFFFFF);
        }

        int cy = topY + astren.height - 5;
        drawRleSprite(g, client, x + 2, cy);

        int tagX = x + client.width + 6;
        int tagY = cy + 6;
        String tagTxt = "v1.0";
        int tagW = font.width(tagTxt) + 10;
        panel(g, tagX, tagY, tagW, 13, MizeTheme.withAlpha(accent, 0.18f), MizeTheme.withAlpha(accent, 0.65f), false);
        g.text(font, tagTxt, tagX + 5, tagY + 3, accent, false);
    }

    /** Tilted (-16 deg) bouncing yellow Minecraft splash text. */
    public static void drawSplash(GuiGraphicsExtractor g, Font font, String splash, int anchorX, int anchorY, long timeMillis, boolean hovered) {
        if (splash == null || splash.isEmpty()) return;
        int tw = font.width(splash);
        float scale = MizeSplashes.pulseScale(timeMillis, tw) * (hovered ? 1.08f : 1.0f);
        g.pose().pushMatrix();
        g.pose().translate((float) anchorX, (float) anchorY);
        g.pose().rotate((float) Math.toRadians(-16.0));
        g.pose().scale(scale, scale);
        g.text(font, splash, -tw / 2 + 1, -3, 0xAA3F3F00, false);
        g.text(font, splash, -tw / 2, -4, hovered ? 0xFFFFFF88 : 0xFFFFFF00, true);
        g.pose().popMatrix();
    }

    /** Sculpted flagship menu button with gradient primary CTA, pixel icon, hover slide & badge. */
    public static void flagshipButton(GuiGraphicsExtractor g, Font font, int x, int y, int w, int h,
                                      String label, String[] icon, String badge, int accent,
                                      float hovT, boolean primary, int badgeCol) {
        float t = MizeTheme.clamp01(hovT);
        if (primary) {
            int topC = MizeTheme.lerp(0xFFFB923C, 0xFFFDBA74, t);
            int botC = MizeTheme.lerp(0xFFEA580C, accent, t);
            int border = MizeTheme.lerp(0xFFFFB26B, 0xFFFFF7ED, t);
            roundedRect(g, x, y, w, h, botC);
            verticalGradient(g, x + 1, y + 1, w - 2, h - 2, topC, botC, 4);
            g.fill(x + 1, y, x + w - 1, y + 1, border);
            g.fill(x + 1, y + h - 1, x + w - 1, y + h, 0xAA7C2D12);
            g.fill(x, y + 1, x + 1, y + h - 1, border);
            g.fill(x + w - 1, y + 1, x + w, y + h - 1, border);
            g.fill(x + 2, y + 1, x + w - 2, y + 2, 0x66FFFFFF);
            g.fill(x + 2, y + h - 2, x + w - 2, y + h - 1, 0x44000000);
        } else {
            int bg = MizeTheme.lerp(0xD811161F, 0xF21B2434, t);
            int border = MizeTheme.lerp(0x26FFFFFF, MizeTheme.withAlpha(accent, 0.85f), t);
            panel(g, x, y, w, h, bg, border, true);
            if (t > 0.05f) {
                int barH = Math.max(4, Math.round((h - 8) * t));
                int by = y + (h - barH) / 2;
                g.fill(x + 1, by, x + 3, by + barH, accent);
            }
        }

        int textY = y + (h - 8) / 2;
        int labelCol = primary ? 0xFF0A0D12 : MizeTheme.lerp(0xFFD8E1EC, 0xFFFFFFFF, t);
        int iconCol = primary ? 0xFF0A0D12 : MizeTheme.lerp(MizeTheme.TEXT_SECONDARY, accent, t);
        int shift = Math.round(t * 2.0f);

        if (icon != null) {
            drawIcon(g, icon, x + 10 + shift, textY, iconCol);
            g.text(font, label, x + 23 + shift, textY, labelCol, !primary);
        } else {
            drawCenteredText(g, font, label, x + w / 2, textY, labelCol, !primary);
        }

        if (primary) {
            drawIcon(g, ICON_CHEVRON, x + w - 13 + shift, textY + 1, 0xCC0A0D12);
        } else if (badge != null && !badge.isEmpty()) {
            int bc = badgeCol != 0 ? badgeCol : accent;
            int bw = font.width(badge) + 8;
            int bx = x + w - bw - 6;
            int by = y + (h - 13) / 2;
            panel(g, bx, by, bw, 13, MizeTheme.withAlpha(bc, 0.16f), MizeTheme.withAlpha(bc, 0.50f), false);
            g.text(font, badge, bx + 4, by + 3, bc, false);
        }
    }

    /** Twin flagship suite card (AstrenMize / Shifter HUD). */
    public static void suiteCard(GuiGraphicsExtractor g, Font font, int x, int y, int w, int h,
                                 String title, String sub, String[] icon, int accent, float hovT) {
        float t = MizeTheme.clamp01(hovT);
        int bg = MizeTheme.lerp(0xD411161F, 0xF01C2434, t);
        int border = MizeTheme.lerp(MizeTheme.withAlpha(accent, 0.30f), accent, t);
        panel(g, x, y, w, h, bg, border, true);
        g.fill(x + 2, y + 1, x + w - 2, y + 2, MizeTheme.withAlpha(accent, 0.28f + 0.55f * t));
        g.fill(x + 1, y + 2, x + w - 1, y + h - 1, MizeTheme.withAlpha(accent, 0.04f + 0.06f * t));

        drawIcon(g, icon, x + 8, y + 7, MizeTheme.lerp(accent, 0xFFFFFFFF, t * 0.25f));
        g.text(font, title, x + 19, y + 7, MizeTheme.lerp(0xFFE2E8F0, 0xFFFFFFFF, t), true);
        g.text(font, sub, x + 8, y + 20, MizeTheme.lerp(MizeTheme.TEXT_SECONDARY, accent, 0.55f + 0.45f * t), false);
    }

    /** Compact 4-across bottom utility dock button with icon + short label. */
    public static void utilityDockBtn(GuiGraphicsExtractor g, Font font, int x, int y, int w, int h,
                                      String label, String[] icon, int accent, float hovT) {
        float t = MizeTheme.clamp01(hovT);
        int bg = MizeTheme.lerp(0xCC11161F, 0xEC1D2534, t);
        int border = MizeTheme.lerp(0x22FFFFFF, accent, t);
        panel(g, x, y, w, h, bg, border, true);
        int icW = (icon != null && icon.length > 0) ? icon[0].length() : 7;
        drawIcon(g, icon, x + (w - icW) / 2, y + 4, MizeTheme.lerp(MizeTheme.TEXT_SECONDARY, accent, t));
        drawCenteredText(g, font, label, x + w / 2, y + 14, MizeTheme.lerp(MizeTheme.TEXT_MUTED, MizeTheme.TEXT_PRIMARY, t), false);
    }

    /** Legacy sculpted menu button kept for AstrenMizeScreen / AstrenWardrobeScreen compatibility. */
    public static void menuButton(GuiGraphicsExtractor g, Font font, int x, int y, int w, int h,
                                  String label, String badge, int accent, boolean hovered, boolean primary) {
        flagshipButton(g, font, x, y, w, h, label, null, badge, accent, hovered ? 1.0f : 0.0f, primary, accent);
    }

    /** Minimal cape swatch card used inside AstrenWardrobeScreen. */
    public static void capePreviewCard(GuiGraphicsExtractor g, int x, int y, int w, int h, CapePreset cape) {
        panel(g, x, y, w, h, cape.baseColor, cape.accentColor, true);
        if (cape != CapePreset.NONE) {
            g.fill(x + 8, y + 10, x + w - 8, y + 16, cape.accentColor);
            g.fill(x + w / 2 - 6, y + 26, x + w / 2 + 6, y + h - 22, cape.trimColor);
            g.fill(x + w / 2 - 12, y + h / 2 - 4, x + w / 2 + 12, y + h / 2 + 4, cape.accentColor);
        }
    }
}
