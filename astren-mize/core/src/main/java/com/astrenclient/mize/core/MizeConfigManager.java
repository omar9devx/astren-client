package com.astrenclient.mize.core;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Zero-dependency JSON persistence for config/astren_mize.json.
 */
public final class MizeConfigManager {
    private static final Pattern STR_FIELD = Pattern.compile("\"([a-zA-Z0-9_]+)\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
    private static final Pattern BOOL_FIELD = Pattern.compile("\"([a-zA-Z0-9_]+)\"\\s*:\\s*(true|false)");
    private static final Pattern OPT_BLOCK = Pattern.compile(
        "\"([a-z0-9_]+)\"\\s*:\\s*\\{\\s*\"enabled\"\\s*:\\s*(true|false)\\s*,\\s*\"value\"\\s*:\\s*(-?\\d+)\\s*\\}"
    );
    private static final Pattern OPT_BLOCK_REV = Pattern.compile(
        "\"([a-z0-9_]+)\"\\s*:\\s*\\{\\s*\"value\"\\s*:\\s*(-?\\d+)\\s*,\\s*\"enabled\"\\s*:\\s*(true|false)\\s*\\}"
    );

    private MizeConfigManager() {}

    public static String toJson(MizeConfig cfg) {
        StringBuilder sb = new StringBuilder(2048);
        sb.append("{\n");
        sb.append("  \"schema\": 1,\n");
        sb.append("  \"enabled\": ").append(cfg.enabled).append(",\n");
        sb.append("  \"activePreset\": \"").append(escape(cfg.activePreset)).append("\",\n");
        sb.append("  \"backdropTheme\": \"").append(escape(cfg.backdropTheme)).append("\",\n");
        sb.append("  \"capePreset\": \"").append(escape(cfg.capePreset)).append("\",\n");
        sb.append("  \"customCapeFile\": \"").append(escape(cfg.customCapeFile)).append("\",\n");
        sb.append("  \"lastServerName\": \"").append(escape(cfg.lastServerName)).append("\",\n");
        sb.append("  \"lastServerIp\": \"").append(escape(cfg.lastServerIp)).append("\",\n");
        sb.append("  \"hostWorldE4mcPreferred\": ").append(cfg.hostWorldE4mcPreferred).append(",\n");
        sb.append("  \"menuMusicMuted\": ").append(cfg.menuMusicMuted).append(",\n");
        sb.append("  \"optimizations\": {\n");
        List<MizeOptimization> list = cfg.registry.all();
        for (int i = 0; i < list.size(); i++) {
            MizeOptimization m = list.get(i);
            sb.append("    \"").append(m.id).append("\": {\"enabled\": ")
              .append(m.enabled).append(", \"value\": ").append(m.value).append("}");
            if (i < list.size() - 1) sb.append(",");
            sb.append("\n");
        }
        sb.append("  }\n");
        sb.append("}\n");
        return sb.toString();
    }

    public static MizeConfig fromJson(String json) {
        MizeConfig cfg = new MizeConfig();
        if (json == null || json.isBlank()) return cfg;

        Matcher sm = STR_FIELD.matcher(json);
        while (sm.find()) {
            String k = sm.group(1);
            String v = unescape(sm.group(2));
            switch (k) {
                case "activePreset" -> cfg.activePreset = MizePresets.byId(v).id;
                case "backdropTheme" -> cfg.backdropTheme = MizeTheme.BackdropTheme.byId(v).id;
                case "capePreset" -> cfg.capePreset = CapePreset.byId(v).id;
                case "customCapeFile" -> cfg.customCapeFile = v;
                case "lastServerName" -> cfg.lastServerName = v;
                case "lastServerIp" -> cfg.lastServerIp = v;
                default -> {}
            }
        }
        // Only match top-level booleans before "optimizations" so per-module "enabled" never overwrites cfg.enabled
        int optIdx = json.indexOf("\"optimizations\"");
        String headerSlice = optIdx >= 0 ? json.substring(0, optIdx) : json;
        Matcher bm = BOOL_FIELD.matcher(headerSlice);
        while (bm.find()) {
            String k = bm.group(1);
            boolean v = Boolean.parseBoolean(bm.group(2));
            switch (k) {
                case "enabled" -> cfg.enabled = v;
                case "hostWorldE4mcPreferred" -> cfg.hostWorldE4mcPreferred = v;
                case "menuMusicMuted" -> cfg.menuMusicMuted = v;
                default -> {}
            }
        }

        Matcher om = OPT_BLOCK.matcher(json);
        while (om.find()) {
            applyOpt(cfg, om.group(1), om.group(2), om.group(3));
        }
        Matcher omr = OPT_BLOCK_REV.matcher(json);
        while (omr.find()) {
            applyOpt(cfg, omr.group(1), omr.group(3), omr.group(2));
        }
        return cfg;
    }

    private static void applyOpt(MizeConfig cfg, String id, String enabledStr, String valueStr) {
        MizeOptimization m = cfg.registry.get(id);
        if (m == null) return;
        m.enabled = Boolean.parseBoolean(enabledStr);
        try {
            m.setValueClamped(Integer.parseInt(valueStr));
        } catch (NumberFormatException ignored) {}
    }

    public static MizeConfig load(Path configFile) {
        if (configFile == null || !Files.isRegularFile(configFile)) {
            return new MizeConfig();
        }
        try {
            return fromJson(Files.readString(configFile, StandardCharsets.UTF_8));
        } catch (IOException e) {
            return new MizeConfig();
        }
    }

    public static boolean save(Path configFile, MizeConfig cfg) {
        if (configFile == null || cfg == null) return false;
        try {
            Path parent = configFile.getParent();
            if (parent != null) Files.createDirectories(parent);
            Files.writeString(configFile, toJson(cfg), StandardCharsets.UTF_8);
            return true;
        } catch (IOException e) {
            return false;
        }
    }

    static String escape(String s) {
        if (s == null || s.isEmpty()) return "";
        StringBuilder sb = new StringBuilder(s.length() + 8);
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '\\' -> sb.append("\\\\");
                case '"' -> sb.append("\\\"");
                case '\n' -> sb.append("\\n");
                case '\r' -> {}
                case '\t' -> sb.append("\\t");
                default -> sb.append(c);
            }
        }
        return sb.toString();
    }

    static String unescape(String s) {
        if (s == null || s.isEmpty()) return "";
        StringBuilder sb = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '\\' && i + 1 < s.length()) {
                char next = s.charAt(++i);
                switch (next) {
                    case '\\' -> sb.append('\\');
                    case '"' -> sb.append('"');
                    case 'n' -> sb.append('\n');
                    case 'r' -> sb.append('\r');
                    case 't' -> sb.append('\t');
                    default -> {
                        sb.append('\\');
                        sb.append(next);
                    }
                }
            } else {
                sb.append(c);
            }
        }
        return sb.toString();
    }
}
