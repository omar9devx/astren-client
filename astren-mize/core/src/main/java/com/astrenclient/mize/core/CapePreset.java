package com.astrenclient.mize.core;

/**
 * 100% Free Local Wardrobe & Cape presets (zero paywall, zero coins, zero backend server).
 */
public enum CapePreset {
    EMBER_CORE("ember_core", "Ember Core", 0xFF161B24, 0xFFF97316, 0xFFFB923C),
    CARBON_GOLD("carbon_gold", "Carbon Gold", 0xFF10131A, 0xFFF59E0B, 0xFFFDE68A),
    ARCTIC_FROST("arctic_frost", "Arctic Frost", 0xFF0E1A2B, 0xFF38BDF8, 0xFFBAE6FD),
    CRIMSON_FORGE("crimson_forge", "Crimson Forge", 0xFF1A0F14, 0xFFEF4444, 0xFFFCA5A5),
    EMERALD_PULSE("emerald_pulse", "Emerald Pulse", 0xFF0E1C18, 0xFF10B981, 0xFF6EE7B7),
    NONE("none", "No Cape", 0xFF11161F, 0xFF475569, 0xFF94A3B8);

    public final String id;
    public final String displayName;
    public final int baseColor;
    public final int accentColor;
    public final int trimColor;

    CapePreset(String id, String displayName, int baseColor, int accentColor, int trimColor) {
        this.id = id;
        this.displayName = displayName;
        this.baseColor = baseColor;
        this.accentColor = accentColor;
        this.trimColor = trimColor;
    }

    public static CapePreset byId(String id) {
        if (id == null) return EMBER_CORE;
        for (CapePreset c : values()) {
            if (c.id.equalsIgnoreCase(id.trim())) return c;
        }
        return EMBER_CORE;
    }

    public CapePreset next() {
        CapePreset[] all = values();
        return all[(this.ordinal() + 1) % all.length];
    }
}
