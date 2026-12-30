package com.astrenclient.mize.mixin;

import com.astrenclient.mize.MizeClient;
import net.minecraft.client.particle.Particle;
import net.minecraft.client.particle.ParticleEngine;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

import java.util.Map;
import java.util.Queue;

/**
 * Enforces AstrenMize particle_throttle budget during heavy PvP & explosions.
 */
@Mixin(ParticleEngine.class)
public abstract class ParticleLimitMixin {
    @Shadow
    private Map<?, Queue<Particle>> particles;

    @Inject(method = "add(Lnet/minecraft/client/particle/Particle;, require = 0)V", at = @At("HEAD"), cancellable = true)
    private void astrenMize$throttleParticles(Particle particle, CallbackInfo ci) {
        MizeClient client = MizeClient.get();
        if (!client.isEnabled("particle_throttle") || particles == null) return;
        int limit = client.intValue("particle_throttle", 400);
        int total = 0;
        for (Queue<Particle> q : particles.values()) {
            total += q.size();
            if (total >= limit) {
                ci.cancel();
                return;
            }
        }
    }
}
