package com.astrenclient.mize.platform;

import com.astrenclient.mize.MizeClient;
import com.astrenclient.mize.render.AstrenTitleScreen;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.TitleScreen;

/**
 * Fabric client entrypoint for AstrenMize on Minecraft 1.20-1.21.
 * Hooks ClientTickEvents.END_CLIENT_TICK so AstrenTitleScreen & window title branding
 * run reliably even in zero-refmap local javac auto-builds.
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

        if (client.isEnabled("custom_title_screen") && mc.screen instanceof TitleScreen) {
            mc.setScreen(new AstrenTitleScreen());
        }

        if (!titleApplied && client.isEnabled("custom_window_title") && mc.getWindow() != null) {
            try {
                mc.getWindow().setTitle("AstrenClient v1.0 | Powered by AstrenMize");
                titleApplied = true;
            } catch (Throwable ignored) {
                // Retry next tick
            }
        }

        tickCounter++;
        if ((tickCounter % 100) == 0) {
            client.checkAutoMemoryGuard();
        }
    }
}
