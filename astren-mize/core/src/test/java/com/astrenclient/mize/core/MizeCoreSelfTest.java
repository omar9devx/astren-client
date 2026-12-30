package com.astrenclient.mize.core;

import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Pure Java 17 self-test runner for AstrenMize Core (no external dependencies).
 */
public final class MizeCoreSelfTest {
    private static int passed = 0;

    private static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError("FAILED: " + msg);
        passed++;
    }

    public static void main(String[] args) throws Exception {
        // 1. Registry completeness (22 modules)
        OptimizationRegistry reg = new OptimizationRegistry();
        check(reg.totalCount() == 22, "Expected 22 AstrenMize optimizations, got " + reg.totalCount());
        check(reg.enabledCount() == 22, "All 22 default optimizations should start enabled");
        check(reg.isEnabled("custom_title_screen"), "Custom Ember Title Screen enabled by default");
        check(reg.isEnabled("entity_shadow_cull"), "Entity Shadow Cull enabled by default");
        check(reg.isEnabled("dynamic_chunk_budget"), "Dynamic Chunk Budget enabled by default");
        check(reg.isEnabled("gc_allocation_guard"), "GC Spike Guard enabled by default");
        check(reg.byCategory(MizeOptimization.Category.FRAME).size() == 5, "5 frame optimizations");
        check(reg.byCategory(MizeOptimization.Category.RENDER).size() == 9, "9 render optimizations");
        check(reg.byCategory(MizeOptimization.Category.MEMORY).size() == 5, "5 memory optimizations");
        check(reg.byCategory(MizeOptimization.Category.UI).size() == 3, "3 UI overhaul modules");

        // 2. Presets
        MizeConfig cfg = new MizeConfig();
        MizePresets.ULTRA_LOW_END.apply(cfg);
        check("ultra_low_end".equals(cfg.activePreset), "Preset updated to ultra_low_end");
        check(cfg.registry.intValue("entity_cull_distance", 0) == 32, "Ultra low-end entity cull = 32m");
        check(cfg.registry.intValue("entity_shadow_cull", 0) == 8, "Ultra low-end shadow cull = 8m");
        check(cfg.registry.intValue("dynamic_chunk_budget", 0) == 3, "Ultra low-end chunk budget = 3");

        MizePresets.VISUAL_QUALITY.apply(cfg);
        check(!cfg.registry.isEnabled("leaf_shadow_trim"), "Visual quality keeps full foliage");
        check(!cfg.registry.isEnabled("entity_shadow_cull"), "Visual quality keeps entity shadows");
        check(cfg.registry.isEnabled("gc_allocation_guard"), "Visual quality keeps GC guard");

        MizePresets.COMPETITIVE_MAX_FPS.apply(cfg);
        check(cfg.registry.intValue("entity_cull_distance", 0) == 48, "Competitive entity cull = 48m");

        // 3. Themes & Color Math
        MizeTheme.BackdropTheme t = MizeTheme.BackdropTheme.EMBER_NIGHT;
        check(t.next() == MizeTheme.BackdropTheme.ARCTIC_FROST, "Theme cycle EMBER -> ARCTIC");
        check(t.next().next() == MizeTheme.BackdropTheme.CARBON_STEALTH, "Theme cycle ARCTIC -> CARBON");
        check(t.next().next().next() == MizeTheme.BackdropTheme.VANILLA_CLEAN, "Theme cycle CARBON -> VANILLA");
        check(t.next().next().next().next() == MizeTheme.BackdropTheme.EMBER_NIGHT, "Theme cycle wraps");
        int mid = MizeTheme.lerp(0xFF000000, 0xFFFFFFFF, 0.5f);
        check(((mid >>> 16) & 0xFF) >= 127 && ((mid >>> 16) & 0xFF) <= 128, "Color lerp midpoint");

        // 4. FastMathLut accuracy
        float maxErr = 0.0f;
        for (int i = -360; i <= 360; i += 7) {
            float rad = (float) Math.toRadians(i);
            float eSin = Math.abs(FastMathLut.sin(rad) - (float) Math.sin(rad));
            float eCos = Math.abs(FastMathLut.cos(rad) - (float) Math.cos(rad));
            if (eSin > maxErr) maxErr = eSin;
            if (eCos > maxErr) maxErr = eCos;
        }
        check(maxErr < 0.0025f, "FastMathLut max error < 0.0025, got " + maxErr);

        // 5. LivePerfTelemetry (Avg FPS, 1% Low FPS, Perf Grade)
        LivePerfTelemetry tel = new LivePerfTelemetry();
        for (int i = 0; i < 63; i++) tel.recordFrameNanos(6_000_000L);
        tel.recordFrameNanos(8_000_000L);
        check(tel.avgFps() >= 160, "Avg FPS >= 160, got " + tel.avgFps());
        check(tel.onePercentLowFps() == 125, "1% Low FPS == 125, got " + tel.onePercentLowFps());
        check("S+".equals(tel.perfGrade()), "Perf grade S+, got " + tel.perfGrade());
        check(tel.avgFrameMs() > 5.5f && tel.avgFrameMs() < 6.5f, "Avg frame ms ~6.0ms");

        // 6. ParticleField zero-alloc stepping
        ParticleField pf = new ParticleField();
        for (int f = 0; f < 120; f++) pf.step(0.016f, -1.0f);
        check(pf.x(0) >= -0.05f && pf.x(0) <= 1.05f, "Particle X in bounds");
        check(pf.y(0) >= -0.05f && pf.y(0) <= 1.05f, "Particle Y in bounds");
        check(ParticleField.COUNT == 48, "48 zero-alloc particles");

        // 7. Free Local Capes
        check(CapePreset.values().length == 6, "6 free local cape presets");
        check(CapePreset.byId("ember_core") == CapePreset.EMBER_CORE, "Cape lookup ember_core");
        check(CapePreset.EMBER_CORE.next() == CapePreset.CARBON_GOLD, "Cape cycle works");

        // 8. Funny Minecraft-style Yellow Bouncing Splashes
        check(MizeSplashes.count() >= 50, "Expected >= 50 splashes, got " + MizeSplashes.count());
        check("Yaaay!".equals(MizeSplashes.pickByIndex(0)), "First splash is Yaaay!");
        String next = MizeSplashes.cycleNext("Yaaay!");
        check(next != null && !next.isEmpty() && !"Yaaay!".equals(next), "cycleNext advances splash");
        float s0 = MizeSplashes.pulseScale(0L, 80);
        float s250 = MizeSplashes.pulseScale(250L, 80);
        check(s0 >= 0.72f && s0 <= 1.38f, "pulseScale within clamped bounds: " + s0);
        check(Math.abs(s0 - s250) > 0.01f, "pulseScale animates over time");

        // 8b. JSON escape/unescape single-pass & reversed OPT_BLOCK & MizeOptimization.nudge
        check("a\\nb".equals(MizeConfigManager.unescape("a\\\\nb")), "Single-pass unescape preserves literal \\n");
        MizeOptimization entityOpt = cfg.registry.get("entity_cull_distance");
        int prevVal = entityOpt.value;
        entityOpt.nudge(1);
        check(entityOpt.value > prevVal, "MizeOptimization.nudge(+1) increases value");
        entityOpt.nudge(-1);
        check(entityOpt.value == prevVal, "MizeOptimization.nudge(-1) restores value");
        MizeConfig revParsed = MizeConfigManager.fromJson("{\"enabled\": false, \"optimizations\": {\"entity_cull_distance\": {\"value\": 72, \"enabled\": true}}}");
        check(!revParsed.enabled, "Top-level enabled=false preserved");
        check(revParsed.registry.intValue("entity_cull_distance", 0) == 72, "Reversed OPT_BLOCK parsed value=72");

        // 8c. Official 3D Cracked-Stone Logo RLE Sprites & Vista Theme Fields
        check(MizeLogoSprite.ASTREN.width > 180 && MizeLogoSprite.ASTREN.height > 40, "ASTREN logo dimensions valid");
        check(MizeLogoSprite.CLIENT.width > 100 && MizeLogoSprite.CLIENT.height > 25, "CLIENT logo dimensions valid");
        check(MizeLogoSprite.ASTREN.spans.length > 400 && (MizeLogoSprite.ASTREN.spans.length % 4) == 0, "ASTREN RLE spans packed");
        check(MizeLogoSprite.CLIENT.spans.length > 200 && (MizeLogoSprite.CLIENT.spans.length % 4) == 0, "CLIENT RLE spans packed");
        check(MizeTheme.BackdropTheme.EMBER_NIGHT.ridge1Color != 0 && MizeTheme.BackdropTheme.EMBER_NIGHT.sunColor != 0, "Vista theme palette populated");

        // 9. JSON round-trip persistence
        cfg.backdropTheme = MizeTheme.BackdropTheme.ARCTIC_FROST.id;
        cfg.capePreset = CapePreset.CARBON_GOLD.id;
        cfg.lastServerName = "Hypixel";
        cfg.lastServerIp = "mc.hypixel.net";
        cfg.menuMusicMuted = true;
        Path tmp = Files.createTempFile("astren_mize_test_", ".json");
        try {
            check(MizeConfigManager.save(tmp, cfg), "Save config JSON");
            MizeConfig loaded = MizeConfigManager.load(tmp);
            check("arctic_frost".equals(loaded.backdropTheme), "Round-trip backdropTheme");
            check("carbon_gold".equals(loaded.capePreset), "Round-trip capePreset");
            check("Hypixel".equals(loaded.lastServerName), "Round-trip lastServerName");
            check("mc.hypixel.net".equals(loaded.lastServerIp), "Round-trip lastServerIp");
            check(loaded.hasLastServer(), "hasLastServer true");
            check(loaded.menuMusicMuted, "Round-trip menuMusicMuted");
            check(loaded.registry.intValue("entity_cull_distance", 0) == 48, "Round-trip optimization value");
            check(loaded.registry.intValue("entity_shadow_cull", 0) == 16, "Round-trip entity_shadow_cull");
        } finally {
            Files.deleteIfExists(tmp);
        }

        System.out.println("AstrenMize CoreSelfTest: ALL " + passed + " CHECKS PASSED");
    }
}
