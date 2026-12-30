package com.astrenclient.mize.mixin;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.render.AstrenTitleScreen;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.TitleScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Replaces vanilla TitleScreen with AstrenTitleScreen when custom_title_screen is enabled.
 */
@Mixin(TitleScreen.class)
public abstract class TitleScreenMixin {
    @Inject(method = "init", at = @At("HEAD", require = 0), cancellable = true)
    private void astrenMize$replaceTitleScreen(CallbackInfo ci) {
        if (!MizeClient.get().isEnabled("custom_title_screen")) return;
        MizeClient.get().checkAutoMemoryGuard();
        Minecraft mc = Minecraft.getInstance();
        if (mc != null) {
            mc.setScreenAndShow(new AstrenTitleScreen());
            ci.cancel();
        }
    }
}
