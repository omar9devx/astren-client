package com.astrenclient.mize.platform;

import com.astrenclient.mize.MizeClient;
import java.nio.file.Path;

public final class ForgeEntrypoint {
    public ForgeEntrypoint() {
        MizeClient.init(Path.of("config"));
    }
}
