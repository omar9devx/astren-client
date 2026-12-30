package com.astrenclient.mize.core;

import java.util.Arrays;

/**
 * Zero-allocation, cross-version (MC 1.20.1 -> 26.4+) procedural 3D cracked-stone
 * official Minecraft-style logo sprite generator for "ASTREN" (with Creeper face in 'A')
 * and "CLIENT", pre-baked once into compact horizontal RLE fill spans (x1, y, x2, argb).
 *
 * Uses pure fill rectangles so it renders pixel-identically on every Minecraft version
 * without version-fragile GuiGraphics.blit() pipeline signatures.
 */
public final class MizeLogoSprite {
    private MizeLogoSprite() {}

    public static final class RleSprite {
        public final int width;
        public final int height;
        /** Packed quads: [x1, y, x2, argb, ...] */
        public final int[] spans;

        RleSprite(int width, int height, int[] spans) {
            this.width = width;
            this.height = height;
            this.spans = spans;
        }
    }

    private static String[] glyph(char ch) {
        return switch (ch) {
            case 'A' -> new String[] {
                "0011111100",
                "0111111110",
                "1111111111",
                "1110110111", // Creeper eyes
                "1111001111", // Creeper nose
                "1110000111", // Creeper mouth
                "1110110111", // Creeper legs
                "1111111111",
                "1110000111",
                "1110000111",
                "1110000111"
            };
            case 'S' -> new String[] {
                "0111111111","1111111111","1111111111","1110000000","1111111110",
                "0111111111","0000000111","0000000111","1111111111","1111111111","1111111110"
            };
            case 'T' -> new String[] {
                "1111111111","1111111111","1111111111","0001111000","0001111000",
                "0001111000","0001111000","0001111000","0001111000","0001111000","0001111000"
            };
            case 'R' -> new String[] {
                "1111111110","1111111111","1111111111","1110000111","1110000111",
                "1111111110","1111111100","1110011110","1110001111","1110000111","1110000111"
            };
            case 'E' -> new String[] {
                "1111111111","1111111111","1111111111","1110000000","1111111100",
                "1111111100","1111111100","1110000000","1111111111","1111111111","1111111111"
            };
            case 'N' -> new String[] {
                "1111000111","1111100111","1111110111","1111111111","1110111111",
                "1110011111","1110001111","1110000111","1110000111","1110000111","1110000111"
            };
            case 'C' -> new String[] {
                "0111111111","1111111111","1111111111","1110000000","1110000000",
                "1110000000","1110000000","1110000000","1111111111","1111111111","0111111111"
            };
            case 'L' -> new String[] {
                "1110000000","1110000000","1110000000","1110000000","1110000000",
                "1110000000","1110000000","1110000000","1111111111","1111111111","1111111111"
            };
            case 'I' -> new String[] {
                "111111","111111","111111","011110","011110",
                "011110","011110","011110","111111","111111","111111"
            };
            default -> new String[] {
                "111111","111111","111111","111111","111111",
                "111111","111111","111111","111111","111111","111111"
            };
        };
    }

    private static float hash01(int x, int y) {
        int n = (x * 374761393 + y * 668265263) ^ 0x5bf03635;
        n = (n ^ (n >>> 13)) * 1274126177;
        long u = (n ^ (n >>> 16)) & 0xFFFFFFFFL;
        return u / 4294967295.0f;
    }

    /** Quantize grayscale stone tone to 16 crisp levels so horizontal RLE stays compact & fast. */
    private static int stoneArgb(float v) {
        int q = Math.max(24, Math.min(252, (Math.round(v / 12.0f) * 12)));
        int r = Math.min(255, q + 4);
        int g = q;
        int b = Math.max(0, q - 5);
        return 0xFF000000 | (r << 16) | (g << 8) | b;
    }

    public static RleSprite buildWord(String word, int cellPx, int gapCells, int depthPx, int outlinePx) {
        int len = word.length();
        String[][] glyphs = new String[len][];
        int totalCols = 0;
        for (int i = 0; i < len; i++) {
            glyphs[i] = glyph(word.charAt(i));
            totalCols += glyphs[i][0].length() + (i < len - 1 ? gapCells : 0);
        }
        int rows = glyphs[0].length;
        int faceW = totalCols * cellPx;
        int faceH = rows * cellPx;
        int pad = outlinePx + 2;
        int w = faceW + pad * 2;
        int h = faceH + depthPx + pad * 2;

        boolean[] face = new boolean[w * h];
        int colOff = 0;
        for (int gi = 0; gi < len; gi++) {
            String[] gph = glyphs[gi];
            int gw = gph[0].length();
            for (int r = 0; r < rows; r++) {
                String row = gph[r];
                for (int c = 0; c < gw; c++) {
                    if (row.charAt(c) == '1') {
                        int x0 = pad + (colOff + c) * cellPx;
                        int y0 = pad + r * cellPx;
                        for (int dy = 0; dy < cellPx; dy++) {
                            int base = (y0 + dy) * w + x0;
                            for (int dx = 0; dx < cellPx; dx++) face[base + dx] = true;
                        }
                    }
                }
            }
            colOff += gw + gapCells;
        }

        int[] ext = new int[w * h];
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                if (face[y * w + x]) {
                    for (int d = 1; d <= depthPx; d++) {
                        int ny = y + d;
                        if (ny < h && !face[ny * w + x]) ext[ny * w + x] = d;
                    }
                }
            }
        }

        boolean[] solid = new boolean[w * h];
        for (int i = 0; i < w * h; i++) solid[i] = face[i] || ext[i] > 0;

        boolean[] outline = new boolean[w * h];
        int r2 = outlinePx * outlinePx + 1;
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                if (solid[y * w + x]) continue;
                boolean hit = false;
                for (int oy = -outlinePx; oy <= outlinePx && !hit; oy++) {
                    int ny = y + oy;
                    if (ny < 0 || ny >= h) continue;
                    for (int ox = -outlinePx; ox <= outlinePx; ox++) {
                        int nx = x + ox;
                        if (nx < 0 || nx >= w) continue;
                        if (ox * ox + oy * oy <= r2 && solid[ny * w + nx]) {
                            hit = true;
                            break;
                        }
                    }
                }
                if (hit) outline[y * w + x] = true;
            }
        }

        int[] pixels = new int[w * h];
        int blk = Math.max(2, (int) (cellPx * 0.7f));
        int seamModY = Math.max(5, cellPx * 3);
        int seamModX = Math.max(7, cellPx * 4);
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int i = y * w + x;
                if (face[i]) {
                    boolean isTop = y > 0 && !face[(y - 1) * w + x];
                    boolean isTop2 = y > 1 && !face[(y - 2) * w + x];
                    boolean isBot = y + 1 < h && !face[(y + 1) * w + x];
                    boolean isLeft = x > 0 && !face[y * w + (x - 1)];
                    float fy = MizeTheme.clamp01((y - pad) / (float) Math.max(1, faceH));
                    float base = 224.0f - fy * 36.0f;
                    int bx = x / blk, by = y / blk;
                    base += (hash01(bx, by) - 0.5f) * 14.0f;
                    int sy = (y - pad) % seamModY;
                    int sx = (x - pad + (((y - pad) / seamModY) & 1) * cellPx * 2) % seamModX;
                    if ((sy == 0 && hash01(bx, by + 11) > 0.36f) || (sx == 0 && hash01(bx + 7, by) > 0.44f)) {
                        base -= 38.0f;
                    }
                    if (isTop) base = 248.0f;
                    else if (isTop2 || isLeft) base += 12.0f;
                    else if (isBot) base -= 30.0f;
                    pixels[i] = stoneArgb(base);
                } else if (ext[i] > 0) {
                    int d = ext[i];
                    float v = 98.0f - (d / (float) Math.max(1, depthPx)) * 40.0f;
                    if ((x - pad) % Math.max(4, cellPx * 2) == 0) v -= 14.0f;
                    if (d == 1) v -= 18.0f;
                    pixels[i] = stoneArgb(v);
                } else if (outline[i]) {
                    pixels[i] = 0xFF08090C;
                }
            }
        }

        // Pack into horizontal RLE spans [x1, y, x2, argb]
        int[] buf = new int[w * h * 2];
        int count = 0;
        for (int y = 0; y < h; y++) {
            int x = 0;
            int rowOff = y * w;
            while (x < w) {
                int col = pixels[rowOff + x];
                if (col == 0) {
                    x++;
                    continue;
                }
                int x1 = x;
                while (x < w && pixels[rowOff + x] == col) x++;
                if (count + 4 > buf.length) buf = Arrays.copyOf(buf, buf.length * 2);
                buf[count++] = x1;
                buf[count++] = y;
                buf[count++] = x;
                buf[count++] = col;
            }
        }
        return new RleSprite(w, h, Arrays.copyOf(buf, count));
    }

    public static final RleSprite ASTREN = buildWord("ASTREN", 3, 1, 9, 3);
    public static final RleSprite CLIENT = buildWord("CLIENT", 2, 2, 5, 2);
}
