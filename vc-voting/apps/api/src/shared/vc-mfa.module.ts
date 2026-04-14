/**
 * vc-mfa.module.ts
 *
 * NestJS module that provides VcMfaService and VcMfaGuard
 * to the rest of the application.
 *
 * Place at: apps/api/src/shared/vc-mfa.module.ts
 *
 * Then import VcMfaModule in app.module.ts.
 */
import { Module } from '@nestjs/common';
import { HttpModule } from '@nestjs/axios';
import { ConfigModule } from '@nestjs/config';
import { VcMfaService } from './services/vc-mfa.service';
import { VcMfaGuard } from './guards/vc-mfa.guard';

@Module({
  imports: [
    HttpModule,
    ConfigModule,
  ],
  providers: [VcMfaService, VcMfaGuard],
  exports: [VcMfaService, VcMfaGuard],
})
export class VcMfaModule {}
