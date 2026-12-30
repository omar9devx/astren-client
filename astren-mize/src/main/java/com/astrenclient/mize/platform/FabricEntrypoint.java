package com.astrenclient.mize.platform;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.render.AstrenTitleScreen;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;

/**
 * Fabric client entrypoint for AstrenMize on Minecraft 26.4+ (Fabric API 0.170+).
 * Uses ClientTickEvents.END_CLIENT_TICK so AstrenTitleScreen and Window Branding work
 * reliably even in zero-refmap local javac auto-builds.
 */
public final class FabricEntrypoint implements ClientModInitializer {
    private boolean titleApplied = false;
    private int tickCounter = 0;

    @Override
    public void onInitializeClient() {
        MizeClient.init(FabricLoader.getInstance().getConfigDir());
        ClientTickEvents.END_CLIENT_TICK.register(this::onClientTick);
    }

    private void onClientTick(Minecraft mc) {
        if (mc == null) return;
        MizeClient client = MizeClient.get();

        // 1. Replace vanilla TitleScreen with AstrenClient Asymmetric TitleScreen
        if (client.isEnabled("custom_title_screen") && mc.gui != null) {
            Screen current = mc.gui.screen();
            if (current instanceof TitleScreen) {
                mc.setScreenAndShow(new AstrenTitleScreen());
            }
        }

        // 2. Apply AstrenClient window title once window handle is ready
        if (!titleApplied && client.isEnabled("custom_window_title") && mc.getWindow() != null) {
            try {
                mc.getWindow().setTitle("AstrenClient v1.0 | Powered by AstrenMize");
                titleApplied = true;
            } catch (Throwable ignored) {
                // Keep retrying until window initializes
            }
        }

        // 3. Periodic Auto Memory Guard (every ~100 ticks / 5s)
        tickCounter++;
        if ((tickCounter % 100) == 0) {
            client.checkAutoMemoryGuard();
        }
    }
}
