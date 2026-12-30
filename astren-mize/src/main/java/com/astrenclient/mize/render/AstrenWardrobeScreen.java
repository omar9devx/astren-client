package com.astrenclient.mize.render;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.core.CapePreset;
import com.astrenclient.mize.core.MizeTheme;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.network.chat.Component;

/**
 * 100% Free Local Wardrobe & Cape Selector for Minecraft 26.4+ (zero paywall, zero backend server).
 */
public final class AstrenWardrobeScreen extends Screen {
    private final Screen parent;
    private double lastMouseX = -1;
    private double lastMouseY = -1;

    public AstrenWardrobeScreen(Screen parent) {
        super(Component.literal("Astren Free Wardrobe"));
        this.parent = parent;
    }

    @Override
    public void onClose() {
        MizeClient.get().save();
        Minecraft mc = Minecraft.getInstance();
        mc.setScreenAndShow(parent);
    }

    @Override
    public void mouseMoved(double mouseX, double mouseY) {
        this.lastMouseX = mouseX;
        this.lastMouseY = mouseY;
        super.mouseMoved(mouseX, mouseY);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor g) {
        int mouseX = (int) this.lastMouseX;
        int mouseY = (int) this.lastMouseY;

        MizeClient client = MizeClient.get();
        MizeTheme.BackdropTheme theme = client.config().theme();
        MizeDraw.backdrop(g, this.width, this.height, theme, null);

        int modalW = Math.min(460, this.width - 24);
        int modalH = 260;
        int mx = (this.width - modalW) / 2;
        int my = (this.height - modalH) / 2;
        MizeDraw.panel(g, mx, my, modalW, modalH, MizeTheme.BG_PANEL, MizeTheme.BORDER_STRONG, true);

        g.text(this.font, "FREE LOCAL WARDROBE (ZERO PAYWALL)", mx + 14, my + 12, MizeTheme.TEXT_PRIMARY, true);
        boolean closeHov = inBox(mouseX, mouseY, mx + modalW - 56, my + 8, 44, 18);
        MizeDraw.panel(g, mx + modalW - 56, my + 8, 44, 18,
            closeHov ? MizeTheme.ACCENT_CRIMSON : MizeTheme.BG_CARD, MizeTheme.BORDER_SUBTLE, false);
        MizeDraw.drawCenteredText(g, this.font, "Done", mx + modalW - 34, my + 13, MizeTheme.TEXT_PRIMARY, false);

        Minecraft mc = Minecraft.getInstance();
        String user = (mc.getUser() != null && mc.getUser().getName() != null) ? mc.getUser().getName() : "Player";
        MizeDraw.capePreviewCard(g, mx + 42, my + 62, 68, 118, client.config().cape());

        CapePreset[] capes = CapePreset.values();
        int startX = mx + 152;
        int cardW = modalW - 166;
        int cardH = 28;
        for (int i = 0; i < capes.length; i++) {
            CapePreset c = capes[i];
            int cy = my + 38 + i * (cardH + 6);
            boolean active = c.id.equals(client.config().capePreset);
            boolean hov = inBox(mouseX, mouseY, startX, cy, cardW, cardH);
            MizeDraw.panel(g, startX, cy, cardW, cardH,
                active ? MizeTheme.withAlpha(c.accentColor, 0.22f) : (hov ? MizeTheme.BG_CARD_HOVER : MizeTheme.BG_CARD),
                active ? c.accentColor : MizeTheme.BORDER_SUBTLE, true);
            g.fill(startX + 8, cy + 7, startX + 22, cy + 21, c.accentColor);
            g.text(this.font, c.displayName, startX + 30, cy + 10, MizeTheme.TEXT_PRIMARY, false);
            g.text(this.font, active ? "EQUIPPED" : "FREE", startX + cardW - 54, cy + 10,
                active ? MizeTheme.ACCENT_EMERALD : MizeTheme.TEXT_SECONDARY, false);
        }

        super.extractRenderState(g);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        this.lastMouseX = event.x();
        this.lastMouseY = event.y();
        if ((event.button() == InputConstants.MOUSE_BUTTON_LEFT || event.button() == 0) && handleWardrobeClick(event.x(), event.y())) {
            return true;
        }
        return super.mouseClicked(event, doubleClick);
    }

    private boolean handleWardrobeClick(double mouseX, double mouseY) {
        MizeClient client = MizeClient.get();
        int modalW = Math.min(460, this.width - 24);
        int modalH = 260;
        int mx = (this.width - modalW) / 2;
        int my = (this.height - modalH) / 2;

        if (inBox((int) mouseX, (int) mouseY, mx + modalW - 56, my + 8, 44, 18)) {
            onClose();
            return true;
        }
        CapePreset[] capes = CapePreset.values();
        int startX = mx + 152;
        int cardW = modalW - 166;
        int cardH = 28;
        for (int i = 0; i < capes.length; i++) {
            int cy = my + 38 + i * (cardH + 6);
            if (inBox((int) mouseX, (int) mouseY, startX, cy, cardW, cardH)) {
                client.setCape(capes[i]);
                return true;
            }
        }
        return false;
    }

    private static boolean inBox(int mx, int my, int x, int y, int w, int h) {
        return mx >= x && mx <= x + w && my >= y && my <= y + h;
    }
}
