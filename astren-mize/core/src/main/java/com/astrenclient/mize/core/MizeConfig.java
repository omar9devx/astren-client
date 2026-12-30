package com.astrenclient.mize.core;

/**
 * Persistent configuration state for AstrenMize (100% local, zero backend server required).
 */
public final class MizeConfig {
    public boolean enabled = true;
    public String activePreset = MizePresets.BALANCED_EMBER.id;
    public String backdropTheme = MizeTheme.BackdropTheme.EMBER_NIGHT.id;
    public String capePreset = CapePreset.EMBER_CORE.id;
    public String customCapeFile = "";
    public String lastServerName = "";
    public String lastServerIp = "";
    public boolean hostWorldE4mcPreferred = true;
    public boolean menuMusicMuted = false;
    public final OptimizationRegistry registry = new OptimizationRegistry();

    public MizeTheme.BackdropTheme theme() {
        return MizeTheme.BackdropTheme.byId(backdropTheme);
    }

    public CapePreset cape() {
        return CapePreset.byId(capePreset);
    }

    public boolean hasLastServer() {
        return lastServerIp != null && !lastServerIp.isBlank();
    }
}
