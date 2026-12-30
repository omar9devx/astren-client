package com.astrenclient.mize.mixin;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.render.AstrenMizeScreen;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Adds AstrenMize Optimizer & Quick RAM Trim bar to the in-game Pause (Esc) screen.
 */
@Mixin(PauseScreen.class)
public abstract class PauseScreenMixin extends Screen {
    protected PauseScreenMixin(Component title) {
        super(title);
    }

    @Inject(method = "init", at = @At("TAIL", require = 0))
    private void astrenMize$addPauseQuickBar(CallbackInfo ci) {
        if (!MizeClient.get().isEnabled("pause_quick_bar")) return;
        Minecraft mc = Minecraft.getInstance();
        int bx = this.width / 2 - 102;
        int by = 10;
        this.addRenderableWidget(
            Button.builder(Component.literal("AstrenMize Optimizer"), b -> mc.setScreenAndShow(new AstrenMizeScreen(this)))
                .bounds(bx, by, 130, 20)
                .build()
        );
        this.addRenderableWidget(
            Button.builder(Component.literal("Trim RAM"), b -> MizeClient.get().triggerMemoryTrim(true))
                .bounds(bx + 134, by, 70, 20)
                .build()
        );
    }
}
