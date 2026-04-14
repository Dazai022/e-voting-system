/**
 * vc-mfa.guard.ts
 *
 * NestJS guard that validates the X-VC-Auth-Token header.
 * Any voting endpoint (commit/reveal) must pass this guard.
 * The token is issued by the Python VC-MFA service after successful
 * visual cryptography authentication.
 *
 * Place this file at:
 *   apps/api/src/shared/guards/vc-mfa.guard.ts
 */
import {
  CanActivate,
  ExecutionContext,
  Injectable,
  UnauthorizedException,
  Logger,
} from '@nestjs/common';
import { VcMfaService } from '../services/vc-mfa.service';

@Injectable()
export class VcMfaGuard implements CanActivate {
  private readonly logger = new Logger(VcMfaGuard.name);

  constructor(private readonly vcMfaService: VcMfaService) {}

  async canActivate(context: ExecutionContext): Promise<boolean> {
    const request = context.switchToHttp().getRequest();
    const vcToken = request.headers['x-vc-auth-token'];

    if (!vcToken) {
      throw new UnauthorizedException(
        'VC-MFA authentication required. Please complete visual cryptography verification.',
      );
    }

    const result = await this.vcMfaService.validateToken(vcToken);

    if (!result.valid) {
      this.logger.warn(`VC-MFA token rejected: ${result.message}`);
      throw new UnauthorizedException(
        `VC-MFA token invalid: ${result.message}`,
      );
    }

    // Attach VC-verified voter info to the request for downstream use
    request.vcVoter = {
      username: result.username,
      ethAddress: result.ethAddress,
    };

    this.logger.log(`VC-MFA verified for voter: ${result.username}`);
    return true;
  }
}
