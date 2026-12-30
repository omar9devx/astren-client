package com.astrenclient.mize.mixin;

import com.astrenclient.mize.MizeClient;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Applies Unfocused FPS Limiter and Menu FPS Cap cleanly without stutter.
 */
@Mixin(Minecraft.class)
public abstract class FpsLimitMixin {
    @Inject(method = "getFramerateLimit", at = @At("RETURN", require = 0), cancellable = true)
    private void astrenMize$capIdleFps(CallbackInfoReturnable<Integer> cir) {
        Minecraft mc = (Minecraft) (Object) this;
        MizeClient client = MizeClient.get();
        if (!mc.isWindowActive() && client.isEnabled("unfocused_fps_limiter")) {
            int cap = client.intValue("unfocused_fps_limiter", 15);
            cir.setReturnValue(Math.min(cir.getReturnValue(), cap));
            return;
        }
        if (mc.level == null && client.isEnabled("menu_fps_cap")) {
            int menuCap = client.intValue("menu_fps_cap", 60);
            cir.setReturnValue(Math.min(cir.getReturnValue(), menuCap));
        }
    }
}
