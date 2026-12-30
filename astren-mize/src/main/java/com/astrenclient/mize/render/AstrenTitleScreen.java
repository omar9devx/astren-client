package com.astrenclient.mize.render;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.core.MizeConfig;
import com.astrenclient.mize.core.MizeLogoSprite;
import com.astrenclient.mize.core.MizePresets;
import com.astrenclient.mize.core.MizeTheme;
import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.multiplayer.JoinMultiplayerScreen;
import net.minecraft.client.gui.screens.options.LanguageSelectScreen;
import net.minecraft.client.gui.screens.options.OptionsScreen;
import net.minecraft.client.gui.screens.packs.PackSelectionScreen;
import net.minecraft.client.gui.screens.worldselection.SelectWorldScreen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.network.chat.Component;

/**
 * AstrenClient v1.0 Pro-Player Flagship Title Screen (Minecraft 26.4+, powered by AstrenMize).
 * Features:
 * - Asymmetric Left Obsidian Command Rail + Official Minecraft 3D Cracked-Stone ASTREN / CLIENT Logo
 * - Living 3-layer parallax Voxel Twilight Panorama (Citadel, Beacon, Waterfall, Mirror Lake, Campfire)
 * - Twin Suite Cards (AstrenMize + AstrenShifter), 4-across Utility Dock
 * - Top-Right Player Identity & Theme Switcher Pills
 * - Bottom-Right Quick Play & Live Engine Telemetry (RAM Trim + 1-Click Preset Switcher)
 */
public final class AstrenTitleScreen extends Screen {
    private double lastMouseX = -1;
    private double lastMouseY = -1;
    private float paraX = 0.0f;
    private float paraY = 0.0f;
    private long lastFrameNanos = 0L;
    private long ramFlashUntilNanos = 0L;
    private int quickPlayMode = 0; // 0 = Singleplayer Worlds, 1 = Last Server / Multiplayer
    private String toastText = "";
    private long toastUntilNanos = 0L;

    // Zero-alloc smooth hover animation states:
    // 0=play, 1=mp, 2=host, 3=mize, 4=shifter, 5=packs, 6=lang, 7=opts, 8=quit
    private final float[] hoverT = new float[9];

    public AstrenTitleScreen() {
        super(Component.literal("AstrenClient v1.0"));
    }

    private void showToast(String msg) {
        this.toastText = msg;
        this.toastUntilNanos = System.nanoTime() + 2_600_000_000L;
    }

    @Override
    public boolean shouldCloseOnEsc() {
        return false;
    }

    @Override
    public void mouseMoved(double mouseX, double mouseY) {
        this.lastMouseX = mouseX;
        this.lastMouseY = mouseY;
        super.mouseMoved(mouseX, mouseY);
    }

    private Minecraft mc() {
        return this.minecraft != null ? this.minecraft : Minecraft.getInstance();
    }

    private String cleanMcVersion(Minecraft mc) {
        try {
            String ver = mc.getLaunchedVersion();
            if (ver != null && !ver.isBlank()) {
                int dash = ver.lastIndexOf('-');
                if (ver.contains("fabric-loader") && dash >= 0 && dash + 1 < ver.length()) {
                    return ver.substring(dash + 1);
                }
                return ver;
            }
        } catch (Throwable ignored) {}
        return "26.4";
    }

    private String truncate(String s, int maxW) {
        if (s == null || this.font.width(s) <= maxW) return s == null ? "" : s;
        String out = s;
        while (out.length() > 1 && this.font.width(out + "...") > maxW) {
            out = out.substring(0, out.length() - 1);
        }
        return out + "...";
    }

    private float stepHover(int idx, boolean hovered, float dt) {
        float goal = hovered ? 1.0f : 0.0f;
        float next = hoverT[idx] + (goal - hoverT[idx]) * Math.min(1.0f, dt * 16.0f);
        hoverT[idx] = Math.abs(goal - next) < 0.005f ? goal : next;
        return hoverT[idx];
    }

    private static final class Layout {
        int railW, leftX, mw, logoX, logoY;
        int playLabelY, yPlay, yMp, yHost;
        int suiteLabelY, ySuite, suiteGap, suiteW;
        int dockY, dockH, dockGap, dockW;
        int themeW, themeX, accW, accX;
        int splashX, splashY;
        int rightCardX, rightCardW, qpY, qpH, teleY, teleH;
    }

    private Layout computeLayout(String username, MizeTheme.BackdropTheme theme) {
        Layout L = new Layout();
        L.railW = Math.min(254, Math.max(238, (int) (this.width * 0.38f)));
        L.leftX = 18;
        L.mw = L.railW - 36;

        L.logoX = L.leftX - 4;
        L.logoY = 18;

        L.playLabelY = L.logoY + MizeLogoSprite.ASTREN.height + MizeLogoSprite.CLIENT.height + 4;
        L.yPlay = L.playLabelY + 11;
        L.yMp   = L.yPlay + 28 + 5;
        L.yHost = L.yMp + 22 + 5;

        L.suiteLabelY = L.yHost + 22 + 10;
        L.ySuite = L.suiteLabelY + 11;
        L.suiteGap = 6;
        L.suiteW = (L.mw - L.suiteGap) / 2;

        L.dockH = 24;
        L.dockY = Math.max(L.ySuite + 34 + 10, this.height - 46);
        L.dockGap = 4;
        L.dockW = (L.mw - L.dockGap * 3) / 4;

        L.themeW = this.font.width(theme.label) + 24;
        L.themeX = this.width - L.themeW - 14;
        L.accW = Math.max(106, this.font.width(username) + 34);
        L.accX = L.themeX - L.accW - 6;

        L.splashX = L.logoX + MizeLogoSprite.ASTREN.width + 6;
        L.splashY = L.logoY + 32;

        L.rightCardW = 192;
        L.rightCardX = this.width - L.rightCardW - 14;
        L.teleH = 44;
        L.teleY = this.height - L.teleH - 22;
        L.qpH = 38;
        L.qpY = L.teleY - L.qpH - 6;
        return L;
    }

    private String shortPresetLabel(String activePreset) {
        MizePresets p = MizePresets.byId(activePreset);
        return switch (p) {
            case COMPETITIVE_MAX_FPS -> "Max FPS";
            case ULTRA_LOW_END -> "Low-End";
            case VISUAL_QUALITY -> "Quality";
            default -> "Balanced";
        };
    }

    private void tryOpenShifter(Minecraft mc) {
        try {
            Class<?> cls = Class.forName("com.astrenclient.shifter.render.ShifterMenuScreen");
            Screen screen = (Screen) cls.getDeclaredConstructor().newInstance();
            mc.setScreenAndShow(screen);
            return;
        } catch (Throwable ignored) {}
        try {
            Class<?> cls = Class.forName("com.astrenclient.shifter.render.ShifterMenuScreen");
            Screen screen = (Screen) cls.getDeclaredConstructor(Screen.class).newInstance(this);
            mc.setScreenAndShow(screen);
            return;
        } catch (Throwable ignored) {}
        showToast("Press Right Shift in-game for AstrenShifter HUD");
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor g) {
        int mouseX = this.lastMouseX < 0 ? this.width / 2 : (int) this.lastMouseX;
        int mouseY = this.lastMouseY < 0 ? this.height / 2 : (int) this.lastMouseY;

        MizeClient client = MizeClient.get();
        MizeConfig cfg = client.config();
        MizeTheme.BackdropTheme theme = cfg.theme();
        int accent = theme.accentColor;

        long nowNanos = System.nanoTime();
        long nowMs = System.currentTimeMillis();
        float dt = lastFrameNanos == 0L ? 0.016f : Math.min(0.05f, (nowNanos - lastFrameNanos) / 1_000_000_000.0f);
        lastFrameNanos = nowNanos;

        if (theme.particlesEnabled) {
            client.particles().step(dt, theme.particleDirY);
        }

        // Smooth mouse parallax
        float targetPx = ((mouseX / (float) Math.max(1, this.width)) - 0.5f) * 2.0f;
        float targetPy = ((mouseY / (float) Math.max(1, this.height)) - 0.5f) * 2.0f;
        float pStep = Math.min(1.0f, dt * 6.0f);
        paraX += (targetPx - paraX) * pStep;
        paraY += (targetPy - paraY) * pStep;

        Minecraft mc = mc();
        String rawName = (mc.getUser() != null && mc.getUser().getName() != null)
            ? mc.getUser().getName().trim() : "";
        String username = rawName.isEmpty() ? "Player" : rawName;

        Layout L = computeLayout(username, theme);

        // 1. Living Minecraft Voxel Twilight World Panorama
        MizeDraw.backdrop(g, this.width, this.height, theme, client.particles(), paraX, paraY, nowMs);

        // 2. Full-Height Obsidian Command Rail on the Left
        g.fill(0, 0, L.railW, this.height, 0xD2080B11);
        for (int i = 0; i < 6; i++) {
            g.fill(0, i * 14, L.railW, (i + 1) * 14, MizeTheme.withAlpha(accent, 0.045f * (1.0f - i / 6.0f)));
        }
        g.fill(L.railW, 0, L.railW + 1, this.height, 0x2AFFFFFF);
        g.fill(L.railW + 1, 0, L.railW + 10, this.height, 0x3605070B);
        g.fill(L.railW + 10, 0, L.railW + 24, this.height, 0x1805070B);
        g.fill(0, 0, L.railW, 2, accent);

        // 3. Official Minecraft 3D Cracked-Stone Logo + Bouncing Splash
        MizeDraw.heroLogoLeft(g, this.font, L.logoX, L.logoY, accent, nowMs);
        String splash = client.currentSplash();
        boolean splashHov = inBox(mouseX, mouseY, L.splashX - 58, L.splashY - 12, 116, 24);
        MizeDraw.drawSplash(g, this.font, splash, L.splashX, L.splashY, nowMs, splashHov);

        // 4. PLAY Section
        g.text(this.font, "PLAY", L.leftX, L.playLabelY, MizeTheme.TEXT_MUTED, false);
        g.fill(L.leftX + 28, L.playLabelY + 4, L.leftX + L.mw, L.playLabelY + 5, 0x18FFFFFF);

        MizeDraw.flagshipButton(g, this.font, L.leftX, L.yPlay, L.mw, 28,
            "SINGLEPLAYER", MizeDraw.ICON_PLAY, "", accent,
            stepHover(0, inBox(mouseX, mouseY, L.leftX, L.yPlay, L.mw, 28), dt), true, accent);

        String mpBadge = cfg.hasLastServer() ? truncate(cfg.lastServerName, 64) : "SERVERS";
        MizeDraw.flagshipButton(g, this.font, L.leftX, L.yMp, L.mw, 22,
            "Multiplayer", MizeDraw.ICON_GLOBE, mpBadge, accent,
            stepHover(1, inBox(mouseX, mouseY, L.leftX, L.yMp, L.mw, 22), dt), false, MizeTheme.ACCENT_SKY);

        MizeDraw.flagshipButton(g, this.font, L.leftX, L.yHost, L.mw, 22,
            "Host World", MizeDraw.ICON_LAN, "FREE LAN", accent,
            stepHover(2, inBox(mouseX, mouseY, L.leftX, L.yHost, L.mw, 22), dt), false, MizeTheme.ACCENT_EMERALD);

        // 5. ASTREN SUITE Section (Twin Side-by-Side Flagship Cards)
        g.text(this.font, "ASTREN SUITE", L.leftX, L.suiteLabelY, MizeTheme.TEXT_MUTED, false);
        g.fill(L.leftX + 74, L.suiteLabelY + 4, L.leftX + L.mw, L.suiteLabelY + 5, 0x18FFFFFF);

        int mizeX = L.leftX;
        int shftX = L.leftX + L.suiteW + L.suiteGap;
        String mizeSub = cfg.registry.enabledCount() + "/" + cfg.registry.totalCount() + " OPT";

        MizeDraw.suiteCard(g, this.font, mizeX, L.ySuite, L.suiteW, 34,
            "AstrenMize", mizeSub, MizeDraw.ICON_BOLT, accent,
            stepHover(3, inBox(mouseX, mouseY, mizeX, L.ySuite, L.suiteW, 34), dt));
        MizeDraw.suiteCard(g, this.font, shftX, L.ySuite, L.suiteW, 34,
            "Shifter", "R-Shift HUD", MizeDraw.ICON_SLIDERS, MizeTheme.ACCENT_SHIFTER,
            stepHover(4, inBox(mouseX, mouseY, shftX, L.ySuite, L.suiteW, 34), dt));

        // 6. Bottom 4-Across Utility Dock
        g.fill(L.leftX, L.dockY - 6, L.leftX + L.mw, L.dockY - 5, 0x16FFFFFF);
        String[] dockLabels = { "Packs", "Lang", "Opts", "Quit" };
        String[][] dockIcons = { MizeDraw.ICON_PACK, MizeDraw.ICON_LANG, MizeDraw.ICON_GEAR, MizeDraw.ICON_POWER };
        int[] dockColors = { accent, accent, accent, MizeTheme.ACCENT_CRIMSON };
        for (int i = 0; i < 4; i++) {
            int dx = L.leftX + i * (L.dockW + L.dockGap);
            MizeDraw.utilityDockBtn(g, this.font, dx, L.dockY, L.dockW, L.dockH,
                dockLabels[i], dockIcons[i], dockColors[i],
                stepHover(5 + i, inBox(mouseX, mouseY, dx, L.dockY, L.dockW, L.dockH), dt));
        }

        // 7. Top-Right Floating Player Identity Pill & Theme Switcher Pill
        if (this.width >= 480) {
            MizeDraw.panel(g, L.accX, 12, L.accW, 24, 0xD20C1018, 0x28FFFFFF, true);
            MizeDraw.drawPlayerHead(g, L.accX + 4, 16, 2, accent);
            g.fill(L.accX + 18, 28, L.accX + 22, 32, 0xFF0C1018);
            g.fill(L.accX + 19, 29, L.accX + 21, 31, MizeTheme.ACCENT_EMERALD);
            g.text(this.font, truncate(username, L.accW - 32), L.accX + 26, 16, MizeTheme.TEXT_PRIMARY, true);
            g.text(this.font, "READY", L.accX + 26, 26, MizeTheme.ACCENT_EMERALD, false);
        }

        boolean themeHov = inBox(mouseX, mouseY, L.themeX, 12, L.themeW, 24);
        MizeDraw.panel(g, L.themeX, 12, L.themeW, 24,
            themeHov ? 0xEE1B2332 : 0xD20C1018,
            themeHov ? accent : 0x28FFFFFF, true);
        g.fill(L.themeX + 7, 21, L.themeX + 13, 27, accent);
        g.fill(L.themeX + 8, 22, L.themeX + 10, 24, 0x88FFFFFF);
        g.text(this.font, theme.label, L.themeX + 18, 20, themeHov ? MizeTheme.TEXT_PRIMARY : MizeTheme.TEXT_SECONDARY, false);

        // 8. Bottom-Right Pro-Player Dock (only when screen is wide enough to keep vista clean)
        if (this.width >= 470) {
            // Card 1: QUICK PLAY
            boolean isServerMode = (quickPlayMode == 1);
            String qpTitle = isServerMode
                ? (cfg.hasLastServer() ? cfg.lastServerName : "Multiplayer")
                : "Singleplayer";
            String qpSub = isServerMode
                ? (cfg.hasLastServer() ? cfg.lastServerIp : "Open server list")
                : ("Minecraft " + cleanMcVersion(mc) + " Worlds");

            boolean qpHov = inBox(mouseX, mouseY, L.rightCardX, L.qpY, L.rightCardW, L.qpH);
            MizeDraw.panel(g, L.rightCardX, L.qpY, L.rightCardW, L.qpH,
                qpHov ? 0xDC111722 : 0xCC0B0F17,
                qpHov ? MizeTheme.withAlpha(accent, 0.70f) : 0x26FFFFFF, true);
            g.fill(L.rightCardX + 1, L.qpY + 5, L.rightCardX + 3, L.qpY + L.qpH - 5, accent);

            MizeDraw.panel(g, L.rightCardX + 8, L.qpY + 11, 16, 16, 0xFF141B26, 0x22FFFFFF, false);
            if (!isServerMode) {
                MizeDraw.drawGrassBlockIcon(g, L.rightCardX + 11, L.qpY + 14);
            } else {
                g.fill(L.rightCardX + 11, L.qpY + 21, L.rightCardX + 13, L.qpY + 24, MizeTheme.ACCENT_EMERALD);
                g.fill(L.rightCardX + 14, L.qpY + 19, L.rightCardX + 16, L.qpY + 24, MizeTheme.ACCENT_EMERALD);
                g.fill(L.rightCardX + 17, L.qpY + 17, L.rightCardX + 19, L.qpY + 24, MizeTheme.ACCENT_EMERALD);
                g.fill(L.rightCardX + 20, L.qpY + 14, L.rightCardX + 22, L.qpY + 24, MizeTheme.ACCENT_EMERALD);
            }

            g.text(this.font, "QUICK PLAY", L.rightCardX + 29, L.qpY + 5, MizeTheme.TEXT_MUTED, false);
            g.text(this.font, truncate(qpTitle, 96), L.rightCardX + 29, L.qpY + 15, MizeTheme.TEXT_PRIMARY, true);
            g.text(this.font, truncate(qpSub, 108), L.rightCardX + 29, L.qpY + 26, MizeTheme.TEXT_SECONDARY, false);

            int cycleX = L.rightCardX + L.rightCardW - 56, cycleY = L.qpY + 12;
            boolean cycleHov = inBox(mouseX, mouseY, cycleX, cycleY, 15, 15);
            MizeDraw.panel(g, cycleX, cycleY, 15, 15, cycleHov ? MizeTheme.BG_ELEVATED : 0x88141A24, cycleHov ? accent : 0x24FFFFFF, false);
            MizeDraw.drawCenteredText(g, this.font, ">", cycleX + 8, cycleY + 4, cycleHov ? accent : MizeTheme.TEXT_SECONDARY, false);

            int goX = L.rightCardX + L.rightCardW - 38, goY = L.qpY + 12;
            boolean goHov = inBox(mouseX, mouseY, goX, goY, 32, 15);
            MizeDraw.panel(g, goX, goY, 32, 15, goHov ? 0xFFFB923C : accent, goHov ? 0xFFFFEDD5 : accent, false);
            MizeDraw.drawCenteredText(g, this.font, "PLAY", goX + 16, goY + 4, 0xFF0A0D12, false);

            // Card 2: ENGINE TELEMETRY (Live RAM + TRIM + 1-Click Preset Switcher)
            MizeDraw.panel(g, L.rightCardX, L.teleY, L.rightCardW, L.teleH, 0xCC0B0F17, 0x26FFFFFF, true);
            g.fill(L.rightCardX + 1, L.teleY + 5, L.rightCardX + 3, L.teleY + L.teleH - 5, MizeTheme.ACCENT_EMERALD);

            long usedMb = client.usedMemoryMb();
            long maxMb = client.maxMemoryMb();
            int ramPct = client.memoryPercent();
            g.text(this.font, "RAM " + usedMb + "M (" + ramPct + "%)", L.rightCardX + 9, L.teleY + 6, MizeTheme.TEXT_PRIMARY, false);
            int ramCol = nowNanos < ramFlashUntilNanos ? MizeTheme.ACCENT_EMERALD : accent;
            MizeDraw.progressBar(g, L.rightCardX + 9, L.teleY + 17, L.rightCardW - 56, 6, usedMb / (float) Math.max(1L, maxMb), ramCol);

            int trimX = L.rightCardX + L.rightCardW - 41, trimY = L.teleY + 9;
            boolean trimHov = inBox(mouseX, mouseY, trimX, trimY, 34, 14);
            MizeDraw.panel(g, trimX, trimY, 34, 14,
                trimHov ? MizeTheme.ACCENT_EMERALD : MizeTheme.withAlpha(MizeTheme.ACCENT_EMERALD, 0.20f),
                MizeTheme.ACCENT_EMERALD, false);
            MizeDraw.drawCenteredText(g, this.font, "TRIM", trimX + 17, trimY + 3, trimHov ? 0xFF0A0D12 : MizeTheme.TEXT_PRIMARY, false);

            String preLbl = "Profile: " + shortPresetLabel(cfg.activePreset);
            int preW = this.font.width(preLbl) + 10;
            int preX = L.rightCardX + 9, preY = L.teleY + 27;
            boolean preHov = inBox(mouseX, mouseY, preX, preY, preW, 12);
            MizeDraw.panel(g, preX, preY, preW, 12,
                preHov ? MizeTheme.withAlpha(accent, 0.28f) : MizeTheme.withAlpha(accent, 0.14f),
                MizeTheme.withAlpha(accent, preHov ? 0.90f : 0.45f), false);
            g.text(this.font, preLbl, preX + 5, preY + 2, preHov ? 0xFFFFFFFF : accent, false);

            String hintTxt = "R-Shift HUD";
            g.text(this.font, hintTxt, L.rightCardX + L.rightCardW - this.font.width(hintTxt) - 7, L.teleY + 29, MizeTheme.TEXT_MUTED, false);
        }

        // 9. Toast notification
        if (nowNanos < toastUntilNanos && !toastText.isEmpty()) {
            int tw = this.font.width(toastText) + 20;
            int cx = L.railW + (this.width - L.railW) / 2;
            MizeDraw.panel(g, cx - tw / 2, 46, tw, 19, 0xE611161F, accent, true);
            MizeDraw.drawCenteredText(g, this.font, toastText, cx, 52, MizeTheme.TEXT_PRIMARY, false);
        }

        // 10. Clean Footer
        String mcLabel = "Minecraft " + cleanMcVersion(mc);
        g.text(this.font, mcLabel, L.leftX, this.height - 13, MizeTheme.TEXT_MUTED, false);
        String rightLabel = "AstrenClient v1.0 • MIT";
        g.text(this.font, rightLabel, this.width - this.font.width(rightLabel) - 14, this.height - 13, MizeTheme.TEXT_MUTED, true);

        super.extractRenderState(g);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        this.lastMouseX = event.x();
        this.lastMouseY = event.y();
        if (event.button() == InputConstants.MOUSE_BUTTON_LEFT || event.button() == 0) {
            if (handleClick(event.x(), event.y())) {
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    private boolean handleClick(double mouseX, double mouseY) {
        int mx = (int) mouseX;
        int my = (int) mouseY;
        Minecraft mc = mc();
        MizeClient client = MizeClient.get();
        MizeConfig cfg = client.config();
        MizeTheme.BackdropTheme theme = cfg.theme();

        String rawName = (mc.getUser() != null && mc.getUser().getName() != null)
            ? mc.getUser().getName().trim() : "";
        String username = rawName.isEmpty() ? "Player" : rawName;
        Layout L = computeLayout(username, theme);

        // Theme switcher pill
        if (inBox(mx, my, L.themeX, 12, L.themeW, 24)) {
            client.cycleTheme();
            showToast("Theme: " + client.config().theme().label);
            return true;
        }

        // Clickable Yellow Splash Text
        if (inBox(mx, my, L.splashX - 58, L.splashY - 12, 116, 24)) {
            showToast(client.nextSplash());
            return true;
        }

        // Bottom-right Quick Play & Engine Telemetry
        if (this.width >= 470) {
            if (inBox(mx, my, L.rightCardX + L.rightCardW - 56, L.qpY + 12, 15, 15)) {
                quickPlayMode = (quickPlayMode + 1) % 2;
                showToast(quickPlayMode == 0 ? "Quick Play: Singleplayer" : "Quick Play: Multiplayer");
                return true;
            }
            if (inBox(mx, my, L.rightCardX + L.rightCardW - 38, L.qpY + 12, 32, 15)) {
                if (quickPlayMode == 0) mc.setScreenAndShow(new SelectWorldScreen(this));
                else mc.setScreenAndShow(new JoinMultiplayerScreen(this));
                return true;
            }
            if (inBox(mx, my, L.rightCardX + L.rightCardW - 41, L.teleY + 9, 34, 14)) {
                long freed = client.triggerMemoryTrim(true);
                ramFlashUntilNanos = System.nanoTime() + 900_000_000L;
                showToast("RAM trimmed -> " + client.usedMemoryMb() + " MB (freed " + freed + " MB)");
                return true;
            }
            String preLbl = "Profile: " + shortPresetLabel(cfg.activePreset);
            int preW = this.font.width(preLbl) + 10;
            if (inBox(mx, my, L.rightCardX + 9, L.teleY + 27, preW, 12)) {
                MizePresets[] all = MizePresets.values();
                MizePresets cur = MizePresets.byId(cfg.activePreset);
                MizePresets next = all[(cur.ordinal() + 1) % all.length];
                client.applyPreset(next);
                showToast("AstrenMize Profile: " + next.label);
                return true;
            }
        }

        // PLAY section
        if (inBox(mx, my, L.leftX, L.yPlay, L.mw, 28)) {
            mc.setScreenAndShow(new SelectWorldScreen(this));
            return true;
        }
        if (inBox(mx, my, L.leftX, L.yMp, L.mw, 22)) {
            mc.setScreenAndShow(new JoinMultiplayerScreen(this));
            return true;
        }
        if (inBox(mx, my, L.leftX, L.yHost, L.mw, 22)) {
            showToast("Open any world -> Esc -> Open to LAN (e4mc gives a free link)");
            mc.setScreenAndShow(new SelectWorldScreen(this));
            return true;
        }

        // ASTREN SUITE twin cards
        if (inBox(mx, my, L.leftX, L.ySuite, L.suiteW, 34)) {
            mc.setScreenAndShow(new AstrenMizeScreen(this));
            return true;
        }
        if (inBox(mx, my, L.leftX + L.suiteW + L.suiteGap, L.ySuite, L.suiteW, 34)) {
            tryOpenShifter(mc);
            return true;
        }

        // Bottom 4-across Utility Dock
        for (int i = 0; i < 4; i++) {
            int dx = L.leftX + i * (L.dockW + L.dockGap);
            if (inBox(mx, my, dx, L.dockY, L.dockW, L.dockH)) {
                switch (i) {
                    case 0 -> mc.setScreenAndShow(new PackSelectionScreen(
                        mc.getResourcePackRepository(),
                        p -> mc.reloadResourcePacks(),
                        mc.getResourcePackDirectory(),
                        Component.translatable("resourcePack.title")
                    ));
                    case 1 -> mc.setScreenAndShow(new LanguageSelectScreen(this, mc.options, mc.getLanguageManager()));
                    case 2 -> mc.setScreenAndShow(new OptionsScreen(this, mc.options));
                    case 3 -> mc.stop();
                }
                return true;
            }
        }
        return false;
    }

    private static boolean inBox(int mx, int my, int x, int y, int w, int h) {
        return mx >= x && mx <= x + w && my >= y && my <= y + h;
    }
}
