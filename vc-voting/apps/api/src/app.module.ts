/**
 * app.module.ts — UPDATED to include VcMfaModule
 *
 * Replace apps/api/src/app.module.ts with this file.
 */
import { Module } from '@nestjs/common';
import { ConfigModule } from '@nestjs/config';
import { AuthModule } from './modules/auth/auth.module';
import { ElectionsModule } from './modules/elections/elections.module';
import { BallotModule } from './modules/ballot/ballot.module';
import { AuditModule } from './modules/audit/audit.module';
import { HealthModule } from './health/health.module';
import { PrismaModule } from './shared/prisma/prisma.module';
import { VcMfaModule } from './shared/vc-mfa.module';  // ← NEW

@Module({
  imports: [
    ConfigModule.forRoot({ isGlobal: true }),
    PrismaModule,
    VcMfaModule,       // ← NEW: provides VcMfaService + VcMfaGuard globally
    AuthModule,
    ElectionsModule,
    BallotModule,
    AuditModule,
    HealthModule,
  ],
})
export class AppModule {}
