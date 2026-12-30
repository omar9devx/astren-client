package com.astrenclient.mize.platform;

import com.astrenclient.mize.MizeClient;
import java.nio.file.Path;

public final class NeoForgeEntrypoint {
    public NeoForgeEntrypoint() {
        MizeClient.init(Path.of("config"));
    }
}
