package com.astrenclient.mize;

import com.astrenclient.mize.core.*;

import java.nio.file.Path;

/**
 * Runtime singleton for AstrenMize in-game optimizer & Ember Slate UI overhaul (Minecraft 1.20-1.21).
 */
public final class MizeClient {
    private static volatile MizeClient instance;

    private final Path configFile;
    private MizeConfig config;
    private final ParticleField particles = new ParticleField();
    private final LivePerfTelemetry telemetry = new LivePerfTelemetry();
    private String currentSplash = MizeSplashes.pickRandom();
    private long lastGcNanos = 0L;
    private long lastFreedMb = 0L;

    private MizeClient(Path configDir) {
        this.configFile = configDir.resolve("astren_mize.json");
        this.config = MizeConfigManager.load(this.configFile);
    }

    public static void init(Path configDir) {
        if (instance == null) {
            instance = new MizeClient(configDir);
        }
    }

    public static MizeClient get() {
        if (instance == null) {
            instance = new MizeClient(Path.of("config"));
        }
        return instance;
    }

    public MizeConfig config() {
        return config;
    }

    public ParticleField particles() {
        return particles;
    }

    public LivePerfTelemetry telemetry() {
        return telemetry;
    }

    public String currentSplash() {
        if (currentSplash == null || currentSplash.isEmpty()) {
            currentSplash = MizeSplashes.pickRandom();
        }
        return currentSplash;
    }

    public String nextSplash() {
        currentSplash = MizeSplashes.cycleNext(currentSplash);
        return currentSplash;
    }

    public boolean isEnabled(String id) {
        return config.registry.isEnabled(id);
    }

    public int intValue(String id, int fallback) {
        return config.registry.intValue(id, fallback);
    }

    public void save() {
        MizeConfigManager.save(configFile, config);
    }

    public void applyPreset(MizePresets preset) {
        preset.apply(config);
        save();
    }

    public void cycleTheme() {
        config.backdropTheme = config.theme().next().id;
        save();
    }

    public void setCape(CapePreset cape) {
        config.capePreset = cape.id;
        save();
    }

    public void recordLastServer(String name, String ip) {
        if (ip == null || ip.isBlank()) return;
        config.lastServerName = (name == null || name.isBlank()) ? ip : name;
        config.lastServerIp = ip.trim();
        save();
    }

    public long usedMemoryMb() {
        Runtime rt = Runtime.getRuntime();
        return Math.max(1L, (rt.totalMemory() - rt.freeMemory()) / (1024L * 1024L));
    }

    public long maxMemoryMb() {
        return Math.max(1L, Runtime.getRuntime().maxMemory() / (1024L * 1024L));
    }

    public int memoryPercent() {
        return (int) Math.min(100L, (usedMemoryMb() * 100L) / maxMemoryMb());
    }

    public long lastFreedMb() {
        return lastFreedMb;
    }

    /** Safe rate-limited memory trim (max once per 60s for auto-guard to avoid STW GC stutter). */
    public long triggerMemoryTrim(boolean force) {
        long now = System.nanoTime();
        if (!force && (now - lastGcNanos) < 60_000_000_000L) {
            return 0L;
        }
        lastGcNanos = now;
        long before = usedMemoryMb();
        System.gc();
        long after = usedMemoryMb();
        lastFreedMb = Math.max(0L, before - after);
        return lastFreedMb;
    }

    public void checkAutoMemoryGuard() {
        if (!isEnabled("auto_memory_guard")) return;
        // Only intervene under true heap pressure (>= 92%) so G1GC/ZGC frame pacing stays stutter-free
        int threshold = Math.max(92, intValue("auto_memory_guard", 92));
        if (memoryPercent() >= threshold) {
            triggerMemoryTrim(false);
        }
    }
}
