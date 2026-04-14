/**
 * ballot.module.ts — UPDATED
 * Imports VcMfaModule so VcMfaGuard can be injected in BallotController.
 *
 * Replace apps/api/src/modules/ballot/ballot.module.ts with this file.
 */
import { Module } from '@nestjs/common';
import { BallotController } from './ballot.controller';
import { BallotService } from './ballot.service';
import { PrismaModule } from '../../shared/prisma/prisma.module';
import { VcMfaModule } from '../../shared/vc-mfa.module';  // ← NEW

@Module({
  imports: [PrismaModule, VcMfaModule],  // ← VcMfaModule added
  controllers: [BallotController],
  providers: [BallotService],
})
export class BallotModule {}
