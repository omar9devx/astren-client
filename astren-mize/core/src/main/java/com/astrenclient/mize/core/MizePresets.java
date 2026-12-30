package com.astrenclient.mize.core;

/**
 * Curated one-click optimization profiles for all 22 AstrenMize modules.
 */
public enum MizePresets {
    COMPETITIVE_MAX_FPS("competitive", "Competitive Max FPS"),
    BALANCED_EMBER("balanced", "Balanced Ember"),
    ULTRA_LOW_END("ultra_low_end", "Ultra Low-End"),
    VISUAL_QUALITY("visual_quality", "Visual Quality");

    public final String id;
    public final String label;

    MizePresets(String id, String label) {
        this.id = id;
        this.label = label;
    }

    public static MizePresets byId(String id) {
        if (id == null) return BALANCED_EMBER;
        for (MizePresets p : values()) {
            if (p.id.equalsIgnoreCase(id.trim())) return p;
        }
        return BALANCED_EMBER;
    }

    public void apply(MizeConfig cfg) {
        cfg.activePreset = this.id;
        OptimizationRegistry r = cfg.registry;
        switch (this) {
            case COMPETITIVE_MAX_FPS -> {
                set(r, "unfocused_fps_limiter", true, 15);
                set(r, "menu_fps_cap", true, 60);
                set(r, "smart_frame_pacer", true, 0);
                set(r, "fast_math_lut", true, 0);
                set(r, "hurt_cam_smooth", true, 20);
                set(r, "entity_cull_distance", true, 48);
                set(r, "particle_throttle", true, 250);
                set(r, "block_entity_culling", true, 36);
                set(r, "leaf_shadow_trim", true, 0);
                set(r, "weather_particles_opt", true, 40);
                set(r, "entity_shadow_cull", true, 16);
                set(r, "dynamic_chunk_budget", true, 5);
                set(r, "sky_cloud_fast_pass", true, 0);
                set(r, "item_entity_merge_render", true, 32);
                set(r, "auto_memory_guard", true, 78);
                set(r, "gc_allocation_guard", true, 0);
                set(r, "fast_world_load", true, 0);
                set(r, "texture_mip_budget", true, 0);
                set(r, "chunk_builder_boost", true, 0);
            }
            case ULTRA_LOW_END -> {
                set(r, "unfocused_fps_limiter", true, 10);
                set(r, "menu_fps_cap", true, 30);
                set(r, "smart_frame_pacer", true, 0);
                set(r, "fast_math_lut", true, 0);
                set(r, "hurt_cam_smooth", true, 20);
                set(r, "entity_cull_distance", true, 32);
                set(r, "particle_throttle", true, 120);
                set(r, "block_entity_culling", true, 24);
                set(r, "leaf_shadow_trim", true, 0);
                set(r, "weather_particles_opt", true, 20);
                set(r, "entity_shadow_cull", true, 8);
                set(r, "dynamic_chunk_budget", true, 3);
                set(r, "sky_cloud_fast_pass", true, 0);
                set(r, "item_entity_merge_render", true, 20);
                set(r, "auto_memory_guard", true, 70);
                set(r, "gc_allocation_guard", true, 0);
                set(r, "fast_world_load", true, 0);
                set(r, "texture_mip_budget", true, 0);
                set(r, "chunk_builder_boost", true, 0);
            }
            case VISUAL_QUALITY -> {
                set(r, "unfocused_fps_limiter", true, 30);
                set(r, "menu_fps_cap", true, 120);
                set(r, "smart_frame_pacer", true, 0);
                set(r, "fast_math_lut", true, 0);
                set(r, "hurt_cam_smooth", false, 100);
                set(r, "entity_cull_distance", false, 112);
                set(r, "particle_throttle", false, 1500);
                set(r, "block_entity_culling", false, 80);
                set(r, "leaf_shadow_trim", false, 0);
                set(r, "weather_particles_opt", false, 100);
                set(r, "entity_shadow_cull", false, 64);
                set(r, "dynamic_chunk_budget", true, 12);
                set(r, "sky_cloud_fast_pass", false, 0);
                set(r, "item_entity_merge_render", false, 128);
                set(r, "auto_memory_guard", true, 88);
                set(r, "gc_allocation_guard", true, 0);
                set(r, "fast_world_load", true, 0);
                set(r, "texture_mip_budget", false, 0);
                set(r, "chunk_builder_boost", true, 0);
            }
            case BALANCED_EMBER -> {
                set(r, "unfocused_fps_limiter", true, 15);
                set(r, "menu_fps_cap", true, 60);
                set(r, "smart_frame_pacer", true, 0);
                set(r, "fast_math_lut", true, 0);
                set(r, "hurt_cam_smooth", true, 35);
                set(r, "entity_cull_distance", true, 64);
                set(r, "particle_throttle", true, 400);
                set(r, "block_entity_culling", true, 48);
                set(r, "leaf_shadow_trim", true, 0);
                set(r, "weather_particles_opt", true, 60);
                set(r, "entity_shadow_cull", true, 24);
                set(r, "dynamic_chunk_budget", true, 6);
                set(r, "sky_cloud_fast_pass", true, 0);
                set(r, "item_entity_merge_render", true, 40);
                set(r, "auto_memory_guard", true, 82);
                set(r, "gc_allocation_guard", true, 0);
                set(r, "fast_world_load", true, 0);
                set(r, "texture_mip_budget", true, 0);
                set(r, "chunk_builder_boost", true, 0);
            }
        }
    }

    private static void set(OptimizationRegistry r, String id, boolean enabled, int val) {
        MizeOptimization m = r.get(id);
        if (m != null) {
            m.enabled = enabled;
            if (m.hasSlider()) m.setValueClamped(val);
        }
    }
}
