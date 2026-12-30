package com.astrenclient.mize.render;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.core.*;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

import java.util.List;

/**
 * In-Game AstrenMize Optimization Studio for MC 1.20-1.21 (category tabs, scroll, +/- sliders, live RAM bar).
 */
public final class AstrenMizeScreen extends Screen {
    private static final String[] TAB_LABELS = {"All", "Frame", "Render", "Memory", "UI"};
    private static final MizeOptimization.Category[] TAB_CATS = {
        null,
        MizeOptimization.Category.FRAME,
        MizeOptimization.Category.RENDER,
        MizeOptimization.Category.MEMORY,
        MizeOptimization.Category.UI
    };

    private final Screen parent;
    private int activeTab = 0;
    private int scrollRow = 0;

    public AstrenMizeScreen(Screen parent) {
        super(Component.literal("AstrenMize Optimizer"));
        this.parent = parent;
    }

    @Override
    public void onClose() {
        MizeClient.get().save();
        Minecraft mc = Minecraft.getInstance();
        mc.setScreen(parent);
    }

    private int modalW() {
        return Math.min(560, Math.max(380, this.width - 20));
    }

    private int modalH() {
        return Math.min(356, Math.max(220, this.height - 20));
    }

    private int visibleRows(int mh) {
        return Math.max(1, (mh - 108) / 36);
    }

    private int maxScrollRow(int itemCount, int mh) {
        int totalRows = (itemCount + 1) / 2;
        return Math.max(0, totalRows - visibleRows(mh));
    }

    @Override
    public boolean mouseScrolled(double mouseX, double mouseY, double scrollX, double scrollY) {
        List<MizeOptimization> opts = MizeClient.get().config().registry.byCategory(TAB_CATS[activeTab]);
        int maxR = maxScrollRow(opts.size(), modalH());
        if (scrollY < 0 && scrollRow < maxR) {
            scrollRow++;
            return true;
        }
        if (scrollY > 0 && scrollRow > 0) {
            scrollRow--;
            return true;
        }
        return super.mouseScrolled(mouseX, mouseY, scrollX, scrollY);
    }

    private void renderStudio(GuiGraphics g, int mouseX, int mouseY) {
        MizeClient client = MizeClient.get();
        MizeConfig cfg = client.config();
        MizeTheme.BackdropTheme theme = cfg.theme();

        MizeDraw.backdrop(g, this.width, this.height, theme, null);

        int mw = modalW();
        int mh = modalH();
        int mx = (this.width - mw) / 2;
        int my = (this.height - mh) / 2;
        MizeDraw.panel(g, mx, my, mw, mh, MizeTheme.BG_PANEL, MizeTheme.BORDER_STRONG, true);

        g.drawString(this.font, "ASTRENMIZE STUDIO", mx + 14, my + 11, MizeTheme.TEXT_PRIMARY, true);
        String countStr = cfg.registry.enabledCount() + "/" + cfg.registry.totalCount() + " ON";
        g.drawString(this.font, countStr, mx + 124, my + 11, theme.accentColor, false);

        int ramPct = client.memoryPercent();
        int ramCol = ramPct >= 85 ? MizeTheme.ACCENT_CRIMSON : (ramPct >= 70 ? MizeTheme.ACCENT_GOLD : MizeTheme.ACCENT_EMERALD);
        int barW = 72;
        int doneX = mx + mw - 54;
        int trimX = doneX - 60;
        int barX = trimX - barW - 8;
        if (barX > mx + 185) {
            MizeDraw.progressBar(g, barX, my + 12, barW, 8, ramPct / 100.0f, ramCol);
            String ramLbl = ramPct + "%";
            g.drawString(this.font, ramLbl, barX - this.font.width(ramLbl) - 4, my + 11, ramCol, false);
        }

        boolean trimHov = inBox(mouseX, mouseY, trimX, my + 7, 54, 18);
        MizeDraw.panel(g, trimX, my + 7, 54, 18,
            trimHov ? MizeTheme.withAlpha(MizeTheme.ACCENT_EMERALD, 0.25f) : MizeTheme.BG_CARD,
            trimHov ? MizeTheme.ACCENT_EMERALD : MizeTheme.BORDER_SUBTLE, false);
        g.drawCenteredString(this.font, "Trim RAM", trimX + 27, my + 12, MizeTheme.ACCENT_EMERALD);

        boolean closeHov = inBox(mouseX, mouseY, doneX, my + 7, 42, 18);
        MizeDraw.panel(g, doneX, my + 7, 42, 18,
            closeHov ? MizeTheme.ACCENT_CRIMSON : MizeTheme.BG_CARD, MizeTheme.BORDER_SUBTLE, false);
        g.drawCenteredString(this.font, "Done", doneX + 21, my + 12, MizeTheme.TEXT_PRIMARY);

        MizePresets[] presets = MizePresets.values();
        int pW = (mw - 28 - (presets.length - 1) * 6) / presets.length;
        int py = my + 30;
        for (int i = 0; i < presets.length; i++) {
            int px = mx + 14 + i * (pW + 6);
            boolean active = presets[i].id.equals(cfg.activePreset);
            boolean hov = inBox(mouseX, mouseY, px, py, pW, 19);
            MizeDraw.panel(g, px, py, pW, 19,
                active ? MizeTheme.withAlpha(theme.accentColor, 0.26f) : (hov ? MizeTheme.BG_CARD_HOVER : MizeTheme.BG_CARD),
                active ? theme.accentColor : MizeTheme.BORDER_SUBTLE, true);
            g.drawCenteredString(this.font, presets[i].label, px + pW / 2, py + 6, MizeTheme.TEXT_PRIMARY);
        }

        int tabY = my + 54;
        int tabGap = 4;
        int tabW = (mw - 28 - (TAB_LABELS.length - 1) * tabGap) / TAB_LABELS.length;
        for (int i = 0; i < TAB_LABELS.length; i++) {
            int tx = mx + 14 + i * (tabW + tabGap);
            boolean active = (i == activeTab);
            boolean hov = inBox(mouseX, mouseY, tx, tabY, tabW, 18);
            MizeDraw.panel(g, tx, tabY, tabW, 18,
                active ? MizeTheme.withAlpha(theme.accentColor, 0.22f) : (hov ? MizeTheme.BG_CARD_HOVER : MizeTheme.BG_VOID),
                active ? theme.accentColor : MizeTheme.BORDER_SUBTLE, false);
            int catCount = cfg.registry.byCategory(TAB_CATS[i]).size();
            g.drawCenteredString(this.font, TAB_LABELS[i] + " (" + catCount + ")", tx + tabW / 2, tabY + 5,
                active ? MizeTheme.TEXT_PRIMARY : MizeTheme.TEXT_SECONDARY);
        }

        List<MizeOptimization> opts = cfg.registry.byCategory(TAB_CATS[activeTab]);
        int maxR = maxScrollRow(opts.size(), mh);
        if (scrollRow > maxR) scrollRow = maxR;

        int cols = 2;
        int visRows = visibleRows(mh);
        int cardGap = 8;
        int scrollbarSpace = maxR > 0 ? 10 : 0;
        int cardW = (mw - 28 - scrollbarSpace - cardGap) / cols;
        int cardH = 31;
        int gridY = my + 79;
        int startIdx = scrollRow * cols;
        int endIdx = Math.min(opts.size(), startIdx + visRows * cols);
        String hoveredDesc = "";

        for (int i = startIdx; i < endIdx; i++) {
            MizeOptimization opt = opts.get(i);
            int local = i - startIdx;
            int col = local % cols;
            int row = local / cols;
            int cx = mx + 14 + col * (cardW + cardGap);
            int cy = gridY + row * (cardH + 5);
            boolean hov = inBox(mouseX, mouseY, cx, cy, cardW, cardH);
            if (hov) {
                hoveredDesc = opt.description;
            }
            MizeDraw.panel(g, cx, cy, cardW, cardH,
                hov ? MizeTheme.BG_CARD_HOVER : MizeTheme.BG_CARD,
                opt.enabled ? MizeTheme.withAlpha(theme.accentColor, 0.58f) : MizeTheme.BORDER_SUBTLE, true);
            if (opt.enabled) {
                g.fill(cx + 1, cy + 4, cx + 3, cy + cardH - 4, theme.accentColor);
            }
            g.drawString(this.font, opt.name, cx + 8, cy + 6, MizeTheme.TEXT_PRIMARY, false);
            String sub = opt.hasSlider() ? (opt.value + " " + opt.unit) : opt.category.label;
            g.drawString(this.font, sub, cx + 8, cy + 18, MizeTheme.TEXT_SECONDARY, false);

            if (opt.hasSlider()) {
                int plusX = cx + cardW - 44;
                int minusX = plusX - 18;
                boolean mHov = inBox(mouseX, mouseY, minusX, cy + 14, 15, 13);
                boolean pHov = inBox(mouseX, mouseY, plusX, cy + 14, 15, 13);
                MizeDraw.panel(g, minusX, cy + 14, 15, 13, mHov ? MizeTheme.BG_ELEVATED : MizeTheme.BG_VOID, MizeTheme.BORDER_SUBTLE, false);
                MizeDraw.panel(g, plusX, cy + 14, 15, 13, pHov ? MizeTheme.BG_ELEVATED : MizeTheme.BG_VOID, MizeTheme.BORDER_SUBTLE, false);
                g.drawCenteredString(this.font, "-", minusX + 7, cy + 17, MizeTheme.TEXT_PRIMARY);
                g.drawCenteredString(this.font, "+", plusX + 7, cy + 17, MizeTheme.TEXT_PRIMARY);
            }

            String state = opt.enabled ? "ON" : "OFF";
            g.drawString(this.font, state, cx + cardW - 24, cy + 11,
                opt.enabled ? MizeTheme.ACCENT_EMERALD : MizeTheme.TEXT_MUTED, false);
        }

        if (maxR > 0) {
            int trackX = mx + mw - 18;
            int trackY = gridY;
            int trackH = visRows * (cardH + 5) - 5;
            MizeDraw.roundedRect(g, trackX, trackY, 4, trackH, 0x550A0D12);
            int totalRows = (opts.size() + 1) / 2;
            int thumbH = Math.max(18, (trackH * visRows) / Math.max(1, totalRows));
            int thumbY = trackY + ((trackH - thumbH) * scrollRow) / Math.max(1, maxR);
            MizeDraw.roundedRect(g, trackX, thumbY, 4, thumbH, theme.accentColor);
        }

        String footer = hoveredDesc.isEmpty()
            ? (maxR > 0 ? "Scroll mouse wheel to see all " + opts.size() + " modules • Click +/- to tune values" : "Click any card to toggle • Click +/- to tune values")
            : hoveredDesc;
        int maxChars = Math.max(24, (mw - 28) / 6);
        if (footer.length() > maxChars) {
            footer = footer.substring(0, maxChars - 3) + "...";
        }
        g.drawString(this.font, footer, mx + 14, my + mh - 18, MizeTheme.TEXT_SECONDARY, false);
    }

    private boolean handleStudioClick(double mouseX, double mouseY) {
        int imx = (int) mouseX;
        int imy = (int) mouseY;
        MizeClient client = MizeClient.get();
        MizeConfig cfg = client.config();
        int mw = modalW();
        int mh = modalH();
        int mx = (this.width - mw) / 2;
        int my = (this.height - mh) / 2;

        int doneX = mx + mw - 54;
        int trimX = doneX - 60;
        if (inBox(imx, imy, doneX, my + 7, 42, 18)) {
            onClose();
            return true;
        }
        if (inBox(imx, imy, trimX, my + 7, 54, 18)) {
            client.triggerMemoryTrim(true);
            return true;
        }

        MizePresets[] presets = MizePresets.values();
        int pW = (mw - 28 - (presets.length - 1) * 6) / presets.length;
        int py = my + 30;
        for (int i = 0; i < presets.length; i++) {
            int px = mx + 14 + i * (pW + 6);
            if (inBox(imx, imy, px, py, pW, 19)) {
                client.applyPreset(presets[i]);
                return true;
            }
        }

        int tabY = my + 54;
        int tabGap = 4;
        int tabW = (mw - 28 - (TAB_LABELS.length - 1) * tabGap) / TAB_LABELS.length;
        for (int i = 0; i < TAB_LABELS.length; i++) {
            int tx = mx + 14 + i * (tabW + tabGap);
            if (inBox(imx, imy, tx, tabY, tabW, 18)) {
                activeTab = i;
                scrollRow = 0;
                return true;
            }
        }

        List<MizeOptimization> opts = cfg.registry.byCategory(TAB_CATS[activeTab]);
        int maxR = maxScrollRow(opts.size(), mh);
        int cols = 2;
        int visRows = visibleRows(mh);
        int cardGap = 8;
        int scrollbarSpace = maxR > 0 ? 10 : 0;
        int cardW = (mw - 28 - scrollbarSpace - cardGap) / cols;
        int cardH = 31;
        int gridY = my + 79;
        int startIdx = scrollRow * cols;
        int endIdx = Math.min(opts.size(), startIdx + visRows * cols);

        for (int i = startIdx; i < endIdx; i++) {
            MizeOptimization opt = opts.get(i);
            int local = i - startIdx;
            int cx = mx + 14 + (local % cols) * (cardW + cardGap);
            int cy = gridY + (local / cols) * (cardH + 5);
            if (inBox(imx, imy, cx, cy, cardW, cardH)) {
                if (opt.hasSlider()) {
                    int plusX = cx + cardW - 44;
                    int minusX = plusX - 18;
                    if (inBox(imx, imy, minusX, cy + 14, 15, 13)) {
                        opt.nudge(-1);
                        client.save();
                        return true;
                    }
                    if (inBox(imx, imy, plusX, cy + 14, 15, 13)) {
                        opt.nudge(1);
                        client.save();
                        return true;
                    }
                }
                opt.enabled = !opt.enabled;
                client.save();
                return true;
            }
        }
        return false;
    }

    private static boolean inBox(int mx, int my, int x, int y, int w, int h) {
        return mx >= x && mx <= x + w && my >= y && my <= y + h;
    }

    @Override
    public void render(GuiGraphics g, int mouseX, int mouseY, float partialTick) {
        renderStudio(g, mouseX, mouseY);
    }

    @Override
    public boolean mouseClicked(double mouseX, double mouseY, int button) {
        if (button == 0 && handleStudioClick(mouseX, mouseY)) return true;
        return super.mouseClicked(mouseX, mouseY, button);
    }
}
