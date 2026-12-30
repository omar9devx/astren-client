package com.astrenclient.mize.core;

/**
 * Represents a single AstrenMize in-game optimization or UI overhaul toggle.
 */
public final class MizeOptimization {
    public enum Category {
        FRAME("frame", "Frame & Pacing"),
        RENDER("render", "Render & Entities"),
        MEMORY("memory", "Memory & Startup"),
        UI("ui", "Astren UI");

        public final String id;
        public final String label;

        Category(String id, String label) {
            this.id = id;
            this.label = label;
        }
    }

    public final String id;
    public final String name;
    public final String description;
    public final Category category;
    public boolean enabled;
    public int value;
    public final int minValue;
    public final int maxValue;
    public final String unit;

    public MizeOptimization(String id, String name, String description, Category category,
                            boolean defaultEnabled, int defaultValue, int minValue, int maxValue, String unit) {
        this.id = id;
        this.name = name;
        this.description = description;
        this.category = category;
        this.enabled = defaultEnabled;
        this.minValue = minValue;
        this.maxValue = maxValue;
        this.unit = unit == null ? "" : unit;
        this.value = (maxValue > minValue) ? Math.max(minValue, Math.min(maxValue, defaultValue)) : defaultValue;
    }

    public boolean hasSlider() {
        return maxValue > minValue;
    }

    public int stepSize() {
        int range = maxValue - minValue;
        if (range <= 16) return 1;
        if (range <= 120) return 5;
        if (range <= 400) return 16;
        return 50;
    }

    public void nudge(int direction) {
        if (!hasSlider() || direction == 0) return;
        setValueClamped(this.value + (direction > 0 ? stepSize() : -stepSize()));
    }

    public void setValueClamped(int v) {
        if (!hasSlider()) {
            this.value = v;
            return;
        }
        this.value = Math.max(minValue, Math.min(maxValue, v));
    }
}
