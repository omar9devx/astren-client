package com.astrenclient.mize.mixin;

import com.astrenclient.mize.MizeClient;
import net.minecraft.SharedConstants;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Brands the game window title as "AstrenClient v1.0 — Minecraft <version>".
 */
@Mixin(Minecraft.class)
public abstract class WindowTitleMixin {
    @Inject(method = "createTitle", at = @At("RETURN", require = 0), cancellable = true)
    private void astrenMize$brandWindowTitle(CallbackInfoReturnable<String> cir) {
        if (!MizeClient.get().isEnabled("custom_window_title")) return;
        String ver = "1.21";
        try {
            ver = SharedConstants.getCurrentVersion().getName();
        } catch (Throwable ignored) {}
        cir.setReturnValue("AstrenClient v1.0 — Minecraft " + ver);
    }
}
