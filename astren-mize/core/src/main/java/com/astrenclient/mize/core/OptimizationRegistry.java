package com.astrenclient.mize.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Registry of all 22 AstrenMize in-game optimizations and Ember Slate UI modules.
 */
public final class OptimizationRegistry {
    private final Map<String, MizeOptimization> items = new LinkedHashMap<>();

    public OptimizationRegistry() {
        // Frame & Pacing (5)
        add("unfocused_fps_limiter", "Unfocused FPS Limiter", "Caps FPS when window is unfocused to cut GPU/CPU heat.", MizeOptimization.Category.FRAME, true, 15, 5, 60, "FPS");
        add("menu_fps_cap", "Menu FPS Cap", "Smoothly caps Title Screen FPS to save power without stutter.", MizeOptimization.Category.FRAME, true, 60, 30, 144, "FPS");
        add("smart_frame_pacer", "Smart Frame Pacer", "Smooths frame-time spikes with zero-alloc micro-pacing.", MizeOptimization.Category.FRAME, true, 0, 0, 0, "");
        add("fast_math_lut", "Fast Math LUT", "Uses 4096-entry trig lookup table for particle and HUD math.", MizeOptimization.Category.FRAME, true, 0, 0, 0, "");
        add("hurt_cam_smooth", "Smooth PvP Camera", "Eliminates harsh damage-tilt stutter for cleaner PvP aim.", MizeOptimization.Category.FRAME, true, 35, 0, 100, "%");

        // Render & Entities (9)
        add("entity_cull_distance", "Entity Distance Cull", "Skips rendering distant non-critical entities beyond budget.", MizeOptimization.Category.RENDER, true, 64, 24, 128, "m");
        add("particle_throttle", "Particle Throttle", "Caps active particle bursts during heavy PvP and explosions.", MizeOptimization.Category.RENDER, true, 400, 100, 2000, "max");
        add("block_entity_culling", "Block Entity Culling", "Reduces draw calls for distant signs, chests, and banners.", MizeOptimization.Category.RENDER, true, 48, 16, 96, "m");
        add("leaf_shadow_trim", "Fast Foliage & Shadows", "Trims overdraw on dense leaf layers and distant foliage.", MizeOptimization.Category.RENDER, true, 0, 0, 0, "");
        add("weather_particles_opt", "Weather Particle Trim", "Keeps rain and snow crisp while cutting particle overhead by 40%.", MizeOptimization.Category.RENDER, true, 60, 20, 100, "%");
        add("entity_shadow_cull", "Entity Shadow Cull", "Disables ground shadow blobs under distant mobs (+8-15% FPS).", MizeOptimization.Category.RENDER, true, 24, 8, 64, "m");
        add("dynamic_chunk_budget", "Dynamic Chunk Budget", "Caps chunk mesh uploads per frame to stop chunk-load stutters.", MizeOptimization.Category.RENDER, true, 6, 2, 16, "/f");
        add("sky_cloud_fast_pass", "Fast Sky & Clouds", "Streamlines sky fog & flat cloud passes for low/mid GPUs.", MizeOptimization.Category.RENDER, true, 0, 0, 0, "");
        add("item_entity_merge_render", "Dropped Item Batcher", "Reduces draw overhead when 50+ items pile up in PvP/farms.", MizeOptimization.Category.RENDER, true, 40, 16, 128, "max");

        // Memory & Startup (5)
        add("auto_memory_guard", "Auto Memory Guard", "Triggers clean GC trim on screen transitions above heap threshold.", MizeOptimization.Category.MEMORY, true, 82, 65, 95, "%");
        add("gc_allocation_guard", "GC Spike Guard", "Monitors allocation bursts and trims heap before combat lag.", MizeOptimization.Category.MEMORY, true, 0, 0, 0, "");
        add("fast_world_load", "Fast World Transition", "Skips redundant screen fade stalls when entering or leaving worlds.", MizeOptimization.Category.MEMORY, true, 0, 0, 0, "");
        add("texture_mip_budget", "Smart Animated Textures", "Defers off-screen animated block texture ticks.", MizeOptimization.Category.MEMORY, true, 0, 0, 0, "");
        add("chunk_builder_boost", "Near-Camera Chunk Priority", "Prioritizes chunk rebuilds directly in the player view frustum.", MizeOptimization.Category.MEMORY, true, 0, 0, 0, "");

        // Astren UI & Zero-Server Overhaul (3)
        add("custom_title_screen", "Astren Ember Title Screen", "Replaces vanilla menu with AstrenClient Ember Slate UI, Free Wardrobe & Quick Reconnect.", MizeOptimization.Category.UI, true, 0, 0, 0, "");
        add("custom_window_title", "Astren Window Branding", "Displays AstrenClient v1.0 branding in the game window title bar.", MizeOptimization.Category.UI, true, 0, 0, 0, "");
        add("pause_quick_bar", "Pause Screen Quick Bar", "Adds AstrenMize Optimizer, Shifter GUI, and RAM Trim bar to the Esc menu.", MizeOptimization.Category.UI, true, 0, 0, 0, "");
    }

    private void add(String id, String name, String desc, MizeOptimization.Category cat,
                     boolean enabled, int val, int min, int max, String unit) {
        items.put(id, new MizeOptimization(id, name, desc, cat, enabled, val, min, max, unit));
    }

    public MizeOptimization get(String id) { return items.get(id); }
    public boolean isEnabled(String id) { MizeOptimization m = items.get(id); return m != null && m.enabled; }
    public int intValue(String id, int fallback) { MizeOptimization m = items.get(id); return m != null ? m.value : fallback; }
    public List<MizeOptimization> all() { return Collections.unmodifiableList(new ArrayList<>(items.values())); }

    public List<MizeOptimization> byCategory(MizeOptimization.Category cat) {
        List<MizeOptimization> out = new ArrayList<>();
        for (MizeOptimization m : items.values()) {
            if (cat == null || m.category == cat) out.add(m);
        }
        return out;
    }

    public int enabledCount() {
        int c = 0;
        for (MizeOptimization m : items.values()) if (m.enabled) c++;
        return c;
    }

    public int totalCount() { return items.size(); }
}
